"""Outlook views (Q8 to Q10) as /outlook reads them (S8); never pushed. Each is the answer of the ask box, stored
with its own origin so that it is not counted as a real question.

- now, ahead: asked on request, without a model; one answer a minute per profile, the previous copy deleted.
- hour (Q10): written by the worker once an hour for each profile and for none, in English (the page's language): Q1
  over the time since the previous report. Each report keeps its own list of what it showed: an item is new once.
"""
import json
from datetime import timedelta

from onrecord import db as dbm
from onrecord.answer import Answer
from onrecord.facts.events import iso, ts
from onrecord.tags import profiles

VIEWS = {  # name: (question, type, what the model would have read in it)
    "now": ("What is critical right now?", "figure", {"metric": "critical_now"}),
    "ahead": ("What is coming in the next 36 hours?", "figure", {"metric": "grid_outlook"}),
    "hour": ("What changed in the last hour?", "Q1", {}),
}
KEEP, FRESH, LANG = timedelta(days=2), timedelta(minutes=1), "en"


def latest(conn, profile: str | None, view: str = "hour") -> Answer | None:
    row = conn.execute("SELECT id, answer FROM answer_log WHERE origin = ? AND profile IS ? ORDER BY id DESC LIMIT 1",
                       (f"report:{view}", profile)).fetchone()
    return row and Answer.from_dict({**json.loads(row[1]), "id": row[0]})


def write(conn, view: str, profile: str | None, as_of: str, given: dict | None = None, **who) -> Answer:
    from onrecord.ask import ask

    question, qtype, read = VIEWS[view]
    a = ask(question, conn=conn, profile=profile, language=LANG, as_of=as_of, qtype=qtype,
            given={**read, **(given or {})}, **who)
    if who.get("channel") == "report":
        conn.execute("UPDATE answer_log SET origin = ? WHERE id = ?", (f"report:{view}", a.id))
    return a


def hourly(conn, as_of: str | None = None) -> int:
    """The reports of this hour that do not exist yet; returns how many were written."""
    as_of, n = as_of or dbm.now(), 0
    hour_ago, day_ago = iso(ts(as_of) - timedelta(hours=1)), iso(ts(as_of) - timedelta(days=1))
    for profile in (*profiles(), None):
        prev = latest(conn, profile)
        if prev and prev.as_of[:13] == as_of[:13]:
            continue
        start = prev.as_of if prev and prev.as_of > day_ago else hour_ago  # after a long stop: the last hour
        write(conn, "hour", profile, as_of, {"period_from": start, "period_to": as_of}, channel="report",
              user=f"report:{profile or 'all'}")
        n += 1
    conn.execute("DELETE FROM answer_log WHERE origin = 'report:hour' AND json_extract(answer, '$.as_of') < ?",
                 (iso(ts(as_of) - KEEP),))
    conn.commit()
    return n


def view(conn, name: str, profile: str | None) -> Answer | None:
    """What /outlook shows: the worker's report of the last hour (None before the first one); now and the coming
    hours as asked within the last minute, else asked again."""
    a, as_of = latest(conn, profile, name), dbm.now()
    if name == "hour" or (a and a.as_of > iso(ts(as_of) - FRESH)):
        return a
    a = write(conn, name, profile, as_of, channel="report")
    conn.execute("DELETE FROM answer_log WHERE origin = ? AND profile IS ? AND id < ?",
                 (f"report:{name}", profile, a.id))
    conn.commit()
    return a


def full(conn, name: str, profile: str | None) -> Answer:
    """'More': the view as a full brief, a visitor's question like any other. The last hour is the hour that ends
    with the report on the page."""
    shown = latest(conn, profile) if name == "hour" else None
    as_of = shown.as_of if shown else dbm.now()
    hour = {"period_from": iso(ts(as_of) - timedelta(hours=1)), "period_to": as_of} if name == "hour" else None
    return write(conn, name, profile, as_of, hour, channel="web", brief=True)
