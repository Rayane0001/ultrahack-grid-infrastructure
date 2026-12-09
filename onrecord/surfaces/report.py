"""Hourly report (Q10): Q1 over the time since the previous report, once an hour, for each profile and for none, in
each language. Stored like any answer (the same object, its own origin, so it is not counted as a real question) and
read by the /outlook page; never pushed. Each report keeps its own list of what it showed: an item is new once."""
import json
from datetime import timedelta

from onrecord import db as dbm
from onrecord.answer import Answer
from onrecord.facts.events import iso, ts
from onrecord.render import LANGS
from onrecord.tags import profiles

QUESTION, KEEP = "What changed in the last hour?", timedelta(days=2)


def latest(conn, profile: str | None, lang: str) -> Answer | None:
    row = conn.execute("SELECT answer FROM answer_log WHERE origin = 'report' AND profile IS ? AND "
                       "json_extract(answer, '$.language') = ? ORDER BY id DESC LIMIT 1", (profile, lang)).fetchone()
    return row and Answer.from_dict(json.loads(row[0]))


def hourly(conn, as_of: str | None = None) -> int:
    """The reports of this hour that do not exist yet; returns how many were written."""
    from onrecord.ask import ask

    as_of, n = as_of or dbm.now(), 0
    hour_ago, day_ago = iso(ts(as_of) - timedelta(hours=1)), iso(ts(as_of) - timedelta(days=1))
    for profile in (*profiles(), None):
        for lang in LANGS:
            prev = latest(conn, profile, lang)
            if prev and prev.as_of[:13] == as_of[:13]:
                continue
            start = prev.as_of if prev and prev.as_of > day_ago else hour_ago  # after a long stop: the last hour
            a = ask(QUESTION, conn=conn, user=f"report:{profile or 'all'}:{lang}", channel="report", profile=profile,
                    language=lang, as_of=as_of, qtype="Q1", given={"period_from": start, "period_to": as_of})
            conn.execute("UPDATE answer_log SET origin = 'report' WHERE id = ?", (a.id,))
            n += 1
    conn.execute("DELETE FROM answer_log WHERE origin = 'report' AND json_extract(answer, '$.as_of') < ?",
                 (iso(ts(as_of) - KEEP),))
    conn.commit()
    return n
