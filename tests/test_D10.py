"""D10: event cards are precomputed at collection; answering Q2 on a past date needs no call to Elia."""
import httpx
import pytest

from onrecord import db as dbm
from onrecord.facts import events


@pytest.fixture
def built(elia_db, monkeypatch):
    monkeypatch.setattr(httpx.Client, "send", lambda *a, **k: pytest.fail("network call"))
    events.build(elia_db)
    return elia_db


def card(conn, day, direction, as_of="2026-12-01T00:00:00Z"):
    rows = dbm.visible(conn, as_of, "json_extract(payload, '$.template') = 'event' AND json_extract(payload, '$.day')"
                       " = ? AND json_extract(payload, '$.direction') = ?", (day, direction))
    return rows[0]["payload"] if rows else None


def test_tihange_3(built):
    c = card(built, "2026-11-09", "shortfall")
    assert [(u["unit"], u["lost_mw"]) for u in c["units"]] == [("TIHANGE 3", 1030)]
    assert (c["at"], round(c["imbalance"]), c["price"], c["price_at"]) == (
        "2026-11-09T19:15:00Z", -1440, 1234.34, "2026-11-09T18:30:00Z")
    assert {k: round(v) for k, v in c["drivers"].items()} == {"outages": -1030, "wind": 93, "solar": 0, "load": -52}
    assert round(c["unexplained"]) == -451 and c["main_driver"] == "outages" and c["deeper_since"] == "2024-06-29"
    assert [p["day"] for p in c["precedents"]] == ["2024-06-29", "2024-08-24", "2025-01-05", "2025-06-14",
                                                   "2024-07-15"]
    assert min(round(-p["imbalance"]) for p in c["precedents"]) >= 0.8 * 1440


def test_negative_price_and_uncovered_day(built):
    neg = card(built, "2026-04-06", "surplus")
    assert neg["price"] == -15000 and neg["level"] == "bottom1" and neg["main_driver"] == "solar"
    aug = card(built, "2026-08-15", "shortfall")
    assert not aug["covered"] and aug["precedents"] == [] and aug["level"] == "top1"


def test_visible_only_once_public_and_idempotent(built):
    assert card(built, "2026-11-09", "shortfall", "2026-11-09T19:44:59Z") is None
    n = built.execute("SELECT count(*), max(first_seen) FROM fact").fetchone()
    events.build(built)
    assert tuple(built.execute("SELECT count(*), max(first_seen) FROM fact").fetchone()) == tuple(n)
