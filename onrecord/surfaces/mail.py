"""Email surface (S3): a dedicated mailbox. You write, it replies with the same answer object; digests and alerts go
out the same way, and a reply to a digest is a question. Only senders passing DKIM or SPF at our provider get an
answer, within a daily limit per sender; IMAP and SMTP from the standard library."""
import email
import email.policy
import imaplib
import re
import smtplib
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr

from onrecord import config
from onrecord import db as dbm
from onrecord.answer import Answer
from onrecord.render.text import html_lines, note, plain

PER_SENDER, PER_DAY = 20, 300  # answers per sender per day, all senders per day
QUOTED = re.compile(r"^(On .+ wrote:|Le .+ a écrit\s?:|Op .+ schreef.*:|Am .+ schrieb.*:|-----Original Message-----|"
                    r"From: .+)$", re.M)


def send(to: str, subject: str, text: str, html: str | None = None, reply_to_id: str | None = None,
         png: bytes | None = None) -> str:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = config.get("MAIL_ADDRESS"), to, subject
    msg["Message-ID"] = make_msgid(domain=config.get("MAIL_ADDRESS").split("@")[1])
    if reply_to_id:
        msg["In-Reply-To"] = msg["References"] = reply_to_id
    msg.set_content(text)
    if html:
        msg.add_alternative(f"<html><body>{html}</body></html>", subtype="html")
    if png:
        msg.add_attachment(png, maintype="image", subtype="png", filename="chart.png")
    with smtplib.SMTP_SSL(config.get("MAIL_SMTP_HOST"), 465, timeout=60) as s:
        s.login(config.get("MAIL_ADDRESS"), config.get("MAIL_PASSWORD"))
        s.send_message(msg)
    return msg["Message-ID"]


def automated(msg, sender: str) -> bool:
    """Robots and lists never get an answer (no mail loops, no replies to security notices)."""
    return (msg.get("Auto-Submitted", "no").lower() != "no" or msg.get("Precedence", "").lower() in ("bulk", "list",
            "junk") or bool(msg.get("List-Unsubscribe") or msg.get("List-Id"))
            or bool(re.match(r"(no-?reply|do-?not-?reply|mailer-daemon|postmaster|bounce)", sender)))


def authenticated(msg) -> bool:
    """Our provider's verdict, first Authentication-Results header (the one it added): DKIM or SPF passed."""
    results = msg.get_all("Authentication-Results") or []
    return bool(results) and bool(re.search(r"\b(dkim|spf)=pass\b", results[0]))


def question(msg) -> str:
    """The new text of the message: plain part, quoted reply and signature cut, else the subject."""
    part = msg.get_body(preferencelist=("plain",)) if msg.is_multipart() else msg
    body = part.get_content() if part else ""
    body = QUOTED.split(body)[0]
    lines = [x for x in body.splitlines() if not x.startswith(">")]
    body = "\n".join(lines).split("\n-- \n")[0]
    text = " ".join(body.split()) or re.sub(r"^(re|fw|fwd|aw|tr)\s*:\s*", "", msg.get("Subject", ""), flags=re.I)
    return text[:500]


def allowed(conn, sender: str) -> bool:
    day = dbm.now()[:10]
    conn.execute("CREATE TABLE IF NOT EXISTS mail_in (message_id TEXT PRIMARY KEY, sender TEXT NOT NULL, at TEXT)")
    mine = conn.execute("SELECT count(*) FROM mail_in WHERE sender = ? AND at >= ?", (sender, day)).fetchone()[0]
    total = conn.execute("SELECT count(*) FROM mail_in WHERE at >= ?", (day,)).fetchone()[0]
    return mine < PER_SENDER and total < PER_DAY


def reply_answer(to: str, subject: str, a: Answer, reply_to_id: str | None = None) -> str:
    from onrecord.render.chart import png

    text, html = plain(a), html_lines(a)
    sources = note(a)[1]
    return send(to, subject, text, f"{html}<hr>{sources}", reply_to_id, png(a.chart) if a.chart else None)


def handle(conn, msg, answer=None) -> str | None:
    """One incoming message: checks, then the answer by reply. Returns what happened, for the journal."""
    from onrecord.ask import ask

    sender = parseaddr(msg.get("From", ""))[1].lower()
    mid = msg.get("Message-ID") or make_msgid()
    if not sender or sender == config.get("MAIL_ADDRESS").lower():
        return "ignored: no sender or our own message"
    if automated(msg, sender):
        return "ignored: automated message"
    if not authenticated(msg):
        dbm.log(conn, "rejected", "mail from a sender failing SPF and DKIM: not answered")
        return "rejected: not authenticated"
    if not allowed(conn, sender):
        dbm.log(conn, "rejected", "mail over the daily limit: not answered")
        return "rejected: over the limit"
    conn.execute("INSERT OR IGNORE INTO mail_in VALUES (?,?,?)", (mid, sender, dbm.now()))
    conn.commit()
    subject = "Re: " + re.sub(r"^(re\s*:\s*)+", "", msg.get("Subject") or "On Record", flags=re.I)
    try:
        a = (answer or ask)(question(msg), conn=conn, user=f"mail:{sender}", channel="mail")
    except Exception as e:
        dbm.log(conn, "error", f"mail answer failed: {e!r}"[:300])
        send(sender, subject, "The answer failed; the error is in the journal. Please try again later.",
             reply_to_id=mid)
        return "failed"
    reply_answer(sender, subject, a, mid)
    return "answered"


def poll(conn) -> int:
    """Answer every unread message in the inbox (each is marked read when fetched)."""
    box = imaplib.IMAP4_SSL(config.get("MAIL_IMAP_HOST"), timeout=60)
    try:
        box.login(config.get("MAIL_ADDRESS"), config.get("MAIL_PASSWORD"))
        box.select("INBOX")
        _, ids = box.search(None, "UNSEEN")
        n = 0
        for i in ids[0].split():
            _, data = box.fetch(i, "(RFC822)")
            msg = email.message_from_bytes(data[0][1], policy=email.policy.default)
            outcome = handle(conn, msg)
            dbm.log(conn, "said", f"mail: {outcome}", at=datetime.now(UTC).isoformat())
            n += 1
        return n
    finally:
        box.logout()
