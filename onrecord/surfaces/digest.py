"""Digests (P3) and pushed alerts (P1, P2) to subscribers on their own channel. A digest is Q1 sent unprompted: rule
changes (new CREG or ACER steps) reach the profiles they are tagged for through it (P4). Nothing new: nothing sent,
the silence is journaled (U5)."""
import json
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from onrecord import db as dbm
from onrecord.render import day, mw, num, t, when

HOUR = 7  # Belgian time
OUTLOOK = "What is coming in the next 36 hours?"  # P7: the day view of Q9, under what is new
EVERY = {"daily": timedelta(hours=20), "weekly": timedelta(days=6)}  # margins so a late cycle still sends


def deliver(conn, user: dict, subject: str, answer=None, text: str | None = None) -> None:
    """One message to one user on their channel: the same answer object everywhere."""
    if user["channel"] == "mail":
        from onrecord.surfaces import mail

        to = user["id"].removeprefix("mail:")
        mail.reply_answer(to, subject, answer) if answer else mail.send(to, subject, text)
    elif user["channel"] == "teams":
        from onrecord.surfaces import teams

        teams.push(conn, user, answer=answer, text=text)
    else:
        raise ValueError(f"no push channel for {user['channel']}")


def due(conn, now: datetime) -> list[dict]:
    local = now.astimezone(ZoneInfo("Europe/Brussels"))
    if local.hour < HOUR:
        return []
    out = []
    for u in conn.execute("SELECT * FROM user WHERE cadence IN ('daily', 'weekly')").fetchall():
        if u["cadence"] == "weekly" and local.weekday() != 0:
            continue
        last = conn.execute("SELECT max(at) FROM journal WHERE kind = 'digest' AND json_extract(data, '$.user') = ?",
                            (u["id"],)).fetchone()[0]
        if not last or now - datetime.fromisoformat(last.replace("Z", "+00:00")) >= EVERY[u["cadence"]]:
            out.append(dict(u))
    return out


def run(conn, u: dict, as_of: str, send=None):
    """One user's digest, journaled: send(answer) when there is news (the 07:00 run); `digest now` replies with it."""
    from onrecord.ask import ask

    a = ask("What happened that matters for my product?", conn=conn, user=u["id"], channel=u["channel"],
            qtype="Q1", brief=True, as_of=as_of, given={"digest": True})
    news = [x for x in a.lines if x.kind != "absence"]
    if news:  # P7: the day's outlook (Q9) under what is new
        ahead = ask(OUTLOOK, conn=conn, channel="digest", qtype="figure", given={"metric": "grid_outlook"},
                    language=a.language, as_of=as_of)
        a.lines += [x for x in ahead.lines if x.kind != "absence"]
    if news and send:
        send(a)
    dbm.log(conn, "digest", f"digest {'sent' if news else 'kept silent: nothing new'} on {u['channel']}",
            user=u["id"], lines=len(news))
    return a


def send_digests(conn, now: datetime | None = None) -> int:
    now, sent = now or datetime.now(UTC), 0
    for u in due(conn, now):
        a = run(conn, u, now.strftime("%Y-%m-%dT%H:%M:%SZ"), lambda a, u=u: deliver(
            conn, u, t(a.language, "digest_subject", day=day(now.isoformat(), a.language))[0], answer=a))
        sent += any(x.kind != "absence" for x in a.lines)
    return sent


def alert_text(a: dict, lang: str) -> str:
    from onrecord.facts.alerts import OUTAGE_RATE

    p = a["payload"]
    if a["kind"] == "outage":
        r = OUTAGE_RATE
        return t(lang, "alert_outage", unit=p["unit"], mw=mw(p["lost_mw"], lang), notice=when(a["notice_at"], lang),
                 after=num(r["after"], lang), any=num(r["any"], lang), n=num(r["notices"], lang),
                 start=day(r["since"], lang))[0]
    text = t(lang, "alert_spike", quarter=when(p["quarter"], lang), precision=num(100 * p["precision"], lang),
             n=num(p["test_alerts"], lang), test_from=day(p["test_from"], lang), test_to=day(p["test_to"], lang))[0]
    if "baseline" not in p:  # alerts sent before 9 Dec 2026 did not carry it: shown as they were sent
        return text
    return text + " " + t(lang, "alert_spike_baseline", baseline=num(100 * p["baseline"], lang))[0]


def push_alerts(conn) -> int:
    """New alerts to subscribers whose profile watches outages (P2) or prices (P1); each alert pushed once."""
    from onrecord.ask import ask
    from onrecord.tags import profiles

    sent = 0
    for a in conn.execute("SELECT * FROM alert WHERE json_extract(payload, '$.pushed') IS NULL").fetchall():
        a = {**dict(a), "payload": json.loads(a["payload"])}
        rule = "outage_mw" if a["kind"] == "outage" else "price_percentile"
        for u in conn.execute("SELECT * FROM user WHERE cadence IS NOT NULL AND channel IN ('mail', 'teams')"
                              ).fetchall():
            prof = profiles().get(u["profile"] or "")
            if prof is None or rule in prof["rare"]:  # no profile: unfiltered, as everywhere else (U7)
                lang = u["language"] or "en"
                text = alert_text(a, lang)
                if a["kind"] == "spike":  # the Q7 outlook with its chart, the alert on top; "are you sure?" works on it
                    answer = ask(text, conn=conn, user=u["id"], channel=u["channel"], qtype="figure",
                                 given={"metric": "grid_outlook", "alert": text})
                    deliver(conn, dict(u), t(lang, "alert_subject")[0], answer=answer)
                else:
                    deliver(conn, dict(u), t(lang, "alert_subject")[0], text=text)
                sent += 1
        conn.execute("UPDATE alert SET payload = json_set(payload, '$.pushed', ?) WHERE id = ?", (dbm.now(), a["id"]))
        conn.commit()
    return sent
