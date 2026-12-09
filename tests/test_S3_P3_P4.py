"""S3 mail: authenticated senders only, within limits, the new text of the message is the question; P3 digest = Q1
sent unprompted, silence when nothing is new; P4 a new CREG step reaches the next digest; P1/P2 alerts pushed once."""
from datetime import UTC, datetime
from email.message import EmailMessage

import pytest
from fakes import AS_OF

from onrecord import db as dbm
from onrecord.answer import Answer, Receipt, Searched
from onrecord.surfaces import digest, mail

PASS = "mx.example.com; dkim=pass header.i=@example.org; spf=pass smtp.mailfrom=example.org"


def message(body, subject="Question", auth=PASS, sender="analyst@example.org"):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Message-ID"] = sender, "bot@example.com", subject, "<m1@example.org>"
    if auth:
        m["Authentication-Results"] = auth
    m.set_content(body)
    return m


@pytest.fixture
def outbox(monkeypatch):
    for k, v in {"MAIL_ADDRESS": "bot@example.com", "MAIL_PASSWORD": "x", "MAIL_SMTP_HOST": "smtp.example.com",
                 "MAIL_IMAP_HOST": "imap.example.com"}.items():
        monkeypatch.setenv(k, v)
    sent = []
    monkeypatch.setattr(mail, "send", lambda to, subject, text, html=None, reply_to_id=None, png=None:
                        sent.append({"to": to, "subject": subject, "text": text, "reply_to": reply_to_id}))
    return sent


def answer(question, **kw):
    return Answer("other", "en", AS_OF, [], Searched([], "2024-05-22", "2026-11-12", 0), Receipt(),
                  notice=f"asked: {question}")


def test_question_is_the_new_text():
    m = message("Who opposes the T&C BRP?\n\nOn Mon, 7 Dec 2026, On Record wrote:\n> Do you want the full brief?")
    assert mail.question(m) == "Who opposes the T&C BRP?"
    assert mail.question(message("", subject="Re: yes")) == "yes"


def test_reply_only_to_authenticated_senders_within_limits(db, outbox, monkeypatch):
    assert mail.handle(db, message("hello", auth="mx.example.com; dkim=fail; spf=softfail"), answer) == \
        "rejected: not authenticated"
    assert mail.handle(db, message("hello", auth=None), answer) == "rejected: not authenticated"
    assert mail.handle(db, message("Security alert", sender="no-reply@accounts.google.com"), answer) == \
        "ignored: automated message"
    robot = message("Out of office")
    robot["Auto-Submitted"] = "auto-replied"
    assert mail.handle(db, robot, answer) == "ignored: automated message"
    own = message("creg: no success since 7 Dec", sender="bot@example.com")  # TEAM_EMAIL may be the bot's own box
    assert mail.handle(db, own, answer) == "ignored: no sender or our own message"
    assert outbox == []
    assert mail.handle(db, message("Who opposes the T&C BRP?"), answer) == "answered"
    assert outbox[0]["to"] == "analyst@example.org" and outbox[0]["subject"] == "Re: Question"
    assert "asked: Who opposes the T&C BRP?" in outbox[0]["text"] and outbox[0]["reply_to"] == "<m1@example.org>"
    monkeypatch.setattr(mail, "PER_SENDER", 1)
    assert mail.handle(db, message("again"), answer) == "rejected: over the limit"


def _subscriber(db, cadence="daily"):
    db.execute("INSERT INTO user (id, channel, cadence, language) VALUES ('mail:analyst@example.org', 'mail', ?, 'en')",
               (cadence,))
    db.commit()


def _rule_change(db):
    _subscriber(db)
    db.execute("INSERT INTO dossier (id, title, authority) VALUES ('creg_B9999', 'Balancing rules (2026)', 'CREG')")
    dbm.add_fact(db, kind="step", key="s", dossier_id="creg_B9999", tags=["reserves"], source_title="CREG decision "
                 "(B)9999", url="https://www.creg.be/x", published="2026-12-07T10:00:00Z", first_seen="2026-12-07",
                 visible_from="2026-12-07T10:00:00Z", payload={"step": "decision", "date": "2026-12-07"})
    db.commit()


def test_digest_with_new_rule_change_then_silence(db, outbox, monkeypatch):
    def send(when):  # the journal is stamped with the instant the digest runs at, as in production
        monkeypatch.setattr(dbm, "now", lambda: when.strftime("%Y-%m-%dT%H:%M:%SZ"))
        return digest.send_digests(db, when)

    _rule_change(db)
    morning = datetime(2026, 12, 8, 7, 30, tzinfo=UTC)
    assert send(morning) == 1
    assert "Balancing rules (2026): regulator's decision, 7 December 2026." in outbox[0]["text"]
    assert outbox[0]["subject"] == "On Record digest, 8 December 2026"
    assert send(morning.replace(hour=9)) == 0  # already sent today
    assert send(datetime(2026, 12, 9, 7, 30, tzinfo=UTC)) == 0  # nothing new: silence
    assert "kept silent" in db.execute("SELECT text FROM journal WHERE kind = 'digest' ORDER BY id DESC").fetchone()[0]


def test_alert_pushed_once(db, outbox):
    _subscriber(db)
    db.execute("INSERT INTO alert (id, kind, at, notice_at, payload) VALUES ('outage_x', 'outage', "
               "'2026-11-09T18:00:00Z', '2026-11-09T17:56:16Z', '{\"unit\": \"TIHANGE 3\", \"lost_mw\": 1030, "
               "\"start\": \"2026-11-09T17:54:00Z\"}')")
    db.commit()
    assert digest.push_alerts(db) == 1 and digest.push_alerts(db) == 0
    assert outbox[0]["text"].startswith("Alert: TIHANGE 3, forced outage of 1,030 MW, notice published 9 November "
                                        "2026, 18:56 (Belgian time).")
    assert "in 11% of cases, against 4% at any time (87 notices since 22 May 2024)" in outbox[0]["text"]


def test_digest_command(db, monkeypatch):
    from fakes import fake_llm

    from onrecord.ask import ask

    fake_llm(monkeypatch)
    a = ask("digest weekly", conn=db, user="mail:analyst@example.org", channel="mail")
    assert a.notice.startswith("Digest: every Monday morning.")
    assert db.execute("SELECT cadence FROM user").fetchone()[0] == "weekly"


def test_digest_now(db, monkeypatch):  # the 07:00 digest as the reply: items marked seen, run journaled
    from fakes import fake_llm

    from onrecord.ask import ask

    fake_llm(monkeypatch)
    _rule_change(db)
    user = dict(conn=db, user="mail:analyst@example.org", channel="mail")
    a = ask("digest now", **user, as_of="2026-12-08T07:30:00Z")
    assert "Balancing rules (2026): regulator's decision, 7 December 2026." in [x.text for x in a.lines]
    line = ask("Samenvatting nu", **user, as_of="2026-12-08T08:00:00Z").lines[0]  # then the next step
    assert line.text.startswith("Nothing new since your last update (8 December 2026, 08:30")
    assert [r[0] for r in db.execute("SELECT text FROM journal WHERE kind = 'digest' ORDER BY id")] == [
        "digest sent on mail", "digest kept silent: nothing new on mail"]
