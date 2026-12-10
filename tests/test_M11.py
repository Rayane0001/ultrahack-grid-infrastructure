"""M11: recall against complete lists (top-1% price days, forced outages of 300 MW or more, decisions), each in the
replayed 07:00 digest of a profile it touches; misses listed, an empty period says so."""
import sqlite3

import pytest

from onrecord import db as dbm
from onrecord.evals import complete, scoreboard
from onrecord.facts import events

END = "2026-11-16T00:00:00Z"  # ten days around the Tihange 3 trip of 9 Nov 2026


@pytest.fixture
def built(elia_db):
    events.build(elia_db)
    return elia_db


def test_every_item_of_the_lists_is_found_or_named(built):
    m = complete.measure(built, END, days=10)
    assert (m["items"], m["found"], m["missed"]) == (10, 10, [])
    day = dbm.fact_id("measure", "event", "2026-11-06", "shortfall")  # not the Tihange 3 day: the most extreme
    built.execute("UPDATE fact SET tags = '[]' WHERE id = ?", (day,))  # price of a week is in every digest of it
    dbm.add_fact(built, kind="step", key="d", dossier_id="creg_B9999", source_title="CREG", url="https://creg/d",
                 published="2026-11-10T12:00:00Z", visible_from="2026-11-10T12:00:00Z", tags=[],
                 payload={"step": "decision", "date": "2026-11-10"})
    built.commit()
    m = complete.measure(built, END, days=10)
    assert (m["items"], m["found"]) == (10, 9) and m["missed"] == [
        "2026-11-06: imbalance price 402 EUR/MWh (shortfall) (not in the 2026-11-07 digest of imbalance, reserves, "
        "storage)"]
    assert m["no_profile"] == ["2026-11-10: decision creg_B9999"]  # listed apart, not counted


def test_an_empty_period_gives_none_and_says_so(built):
    m = complete.measure(built, "2023-01-31T00:00:00Z", days=30)
    assert (m["items"], m["found"], m["missed"]) == (0, 0, [])
    dbm.log(built, "eval", "M11 recall: 0 of 0", **m)
    d = scoreboard.data(built)["complete"]
    assert (d["items"], d["found"]) == (0, 0)


def test_no_threshold_fails_loudly(elia_db):
    with pytest.raises(sqlite3.OperationalError, match="no such table: event_threshold"):  # events not built
        complete.measure(elia_db, END)


def test_the_scoreboard_shows_found_misses_and_what_no_profile_follows(db, monkeypatch):
    from fastapi.testclient import TestClient

    from onrecord.surfaces import web

    monkeypatch.setenv("QR_SECRET", "s")
    client = TestClient(web.app)
    client.get("/?k=s")
    assert "complete lists not measured yet on this server (M11)" in client.get("/scoreboard").text
    dbm.log(db, "eval", "M11 recall: 9 of 10", **{"from": "2026-11-06T00:00:00Z", "to": END, "items": 10, "found": 9,
                                                  "missed": ["2026-11-09: x"], "no_profile": ["2026-11-10: y"],
                                                  "pending": 0})
    page = " ".join(client.get("/scoreboard").text.split())
    assert ("90% (9 of 10) of every top-1% price day, forced outage of 300 MW or more and CREG or ACER decision from "
            "2026-11-06 to 2026-11-16 reached the replayed 07:00 digest of a profile it touches") in page
    assert "Missed: 2026-11-09: x." in page and "Touch no profile, so in no digest: 2026-11-10: y." in page
