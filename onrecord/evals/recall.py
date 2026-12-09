"""M8, nothing important missed: the events of November 2026 that a person listed from public sources (not from the
record), against what the replayed 07:00 digests of every profile would have shown."""
import sqlite3
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from onrecord import db as dbm
from onrecord.questions import q1
from onrecord.tags import profiles

EVENTS = Path(__file__).with_name("november.yaml")
DAYS = (date(2026, 11, 2), date(2026, 12, 1))  # digests sent from 2 Nov to 1 Dec cover the days of November


def shown(conn) -> list[str]:
    """Every line the digests would have held: one a day at 07:00 Belgian time, per profile and unfiltered, each over
    the 7 days before (a subscriber's first digest; a daily one covers the day before, a subset of it)."""
    out, d = [], DAYS[0]
    while d <= DAYS[1]:
        as_of = datetime.combine(d, time(7), ZoneInfo("Europe/Brussels")).astimezone(ZoneInfo("UTC"))
        for p in [None, *profiles()]:
            c = q1.search(conn, {"language": "en", "user": None}, as_of.strftime("%Y-%m-%dT%H:%M:%SZ"), p)
            out += [i.line.text for i in c.items]
        d += timedelta(days=1)
    return out


def measure(conn, events: list[dict]) -> dict:
    """An event is found when one of its `match` words is in a line shown (case ignored). The replay runs on a copy in
    memory: Q1 journals its silences, and 155 replayed digests are not the journal of the day."""
    copy = sqlite3.connect(":memory:")
    conn.backup(copy)
    copy.row_factory = sqlite3.Row
    lines = [x.lower() for x in shown(copy)]
    missed = [e for e in events if not any(m.lower() in x for m in e["match"] for x in lines)]
    return {"found": len(events) - len(missed), "events": len(events),
            "missed": [f"{e['date']}: {e['what']}" for e in missed]}


def main() -> None:
    events = yaml.safe_load(EVENTS.read_text(encoding="utf-8")) if EVENTS.exists() else None
    if not events:
        raise SystemExit(f"M8 needs the list of November 2026 events in {EVENTS}, written by a person")
    conn = dbm.connect()
    m = measure(conn, events)
    dbm.log(conn, "eval", f"M8 recall: {m['found']} of {m['events']} November events in the digests", **m)
    print(f"M8: {m['found']} of {m['events']} found" + "".join(f"\n  missed {x}" for x in m["missed"]))
