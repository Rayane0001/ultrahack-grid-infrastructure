"""Replay (S7) with honest visibility (E1): 9 Nov 2026, notice at 17:56 UTC, alert, peak at 1,234 EUR/MWh."""
import json

import pytest
from fastapi.testclient import TestClient

from onrecord import db as dbm
from onrecord import replay
from onrecord.surfaces import web

DAY = "2026-11-09"


@pytest.fixture
def nov9(db):
    dbm.add_fact(db, kind="measure", key="t3", source_title="Elia Open Data ods202", url="https://x/ods202",
                 published="2026-11-09T17:56:16Z", visible_from="2026-11-09T17:56:16Z", search="forced outage",
                 payload={"template": "outage", "unit": "TIHANGE 3", "lost_mw": 1030.0, "start": "2026-11-09T17:54:00Z",
                          "notice": "2026-11-09T17:56:16Z"})
    db.execute("CREATE TABLE elia_ods134 (datetime TEXT, imbalanceprice REAL, systemimbalance REAL, visible_from TEXT)")
    db.executemany("INSERT INTO elia_ods134 VALUES (?,?,?,?)", [
        ("2026-11-09T18:15:00Z", 663.305, -1420.509, "2026-11-09T18:45:00Z"),
        ("2026-11-09T18:30:00Z", 1234.34, -1342.474, "2026-11-09T19:00:00Z")])
    db.commit()
    return db


def test_day_is_played_with_only_what_was_public(nov9):
    frames = {f["at"]: f for f in replay.frames(nov9, DAY)}
    assert len(frames) == 96 and min(frames) == "2026-11-08T23:15:00Z"  # Belgian day, in UTC
    assert not frames["2026-11-09T17:45:00Z"]["items"]
    notice = frames["2026-11-09T18:00:00Z"]["items"]
    assert len(notice) == 1 and notice[0]["alert"] and "TIHANGE 3" in notice[0]["text"] and notice[0]["time"] == "18:56"
    assert not frames["2026-11-09T18:45:00Z"]["prices"] or frames["2026-11-09T18:45:00Z"]["prices"][0]["price"] < 1000
    peak = frames["2026-11-09T19:00:00Z"]["prices"]
    assert [p["text"] for p in peak] == ["1,234.34 EUR/MWh, -1,342 MW"]
    assert sum(len(f["prices"]) for f in frames.values()) == 2  # each quarter once, at its own instant


def test_reading_the_future_fails_loudly(nov9, monkeypatch):
    late = dict(dbm.visible(nov9, "2026-11-10T00:00:00Z")[0])
    monkeypatch.setattr(dbm, "visible", lambda *a, **k: [late])
    with pytest.raises(AssertionError, match="published after"):
        replay.frame(nov9, "2026-11-09T17:00:00Z", "2026-11-09T17:15:00Z")


def test_replay_page_and_stream(nov9, monkeypatch):
    monkeypatch.setenv("QR_SECRET", "s")
    client = TestClient(web.app)
    client.get("/?k=s")
    page = client.get("/replay")
    assert page.status_code == 200 and "measured: 00:00 (left) to 24:00 (right)" in page.text  # the line has a scale
    assert client.get("/replay/stream", params={"day": "2020-01-01"}).status_code == 422
    assert client.get("/replay/stream", params={"day": "nonsense"}).status_code == 422
    body = client.get("/replay/stream", params={"day": DAY, "pause": 0}).text
    frames = [json.loads(x.split("data: ", 1)[1]) for x in body.split("\n\n") if x.startswith("event: frame")]
    assert len(frames) == 96 and body.rstrip().endswith("event: end\ndata: {}")
