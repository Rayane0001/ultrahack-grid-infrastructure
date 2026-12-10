"""D10: event cards are precomputed at collection; answering Q2 on a past date needs no call to Elia."""
import json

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
    notice = built.execute("SELECT query FROM fact WHERE id = ?", (c["units"][0]["fact_id"],)).fetchone()[0]
    # tester, 10 Dec: the link asked for version 1, which Elia's API no longer serves once a notice is updated
    assert notice.endswith("&order_by=version+desc") and "version%3D" not in notice and "mrid" in notice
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


def payloads(conn, ids, as_of="2026-12-01T00:00:00Z"):
    return [f["payload"] for f in dbm.visible(conn, as_of, "id IN (SELECT value FROM json_each(?))",
                                              (json.dumps(ids),))]


def test_every_episode_and_its_price_history(built):  # live 10 Dec: "Tuesday evening" got 11:00, not 19:30
    c = card(built, "2026-11-09", "shortfall")
    assert c["span"] == ["2026-11-09T11:45:00Z", "2026-11-09T20:00:00Z"]
    assert [(e["template"], e["price"], e["price_at"], e["span"]) for e in payloads(built, c["episodes"])] == [
        ("episode", 581.256, "2026-11-09T07:15:00Z", ["2026-11-09T06:00:00Z", "2026-11-09T08:30:00Z"])]
    assert built.execute("SELECT count(*) FROM event WHERE day = '2026-11-09'").fetchone()[0] == 1  # one per day
    # each price against every earlier one: "has this happened before?" answered even with no shortfall precedent
    (h,) = payloads(built, [card(built, "2026-08-15", "shortfall")["history_fact_id"]])
    assert (h["record"], h["prev"], round(h["ratio"], 2)) == (True, {"price": 2547.847, "at": "2025-06-30T18:00:00Z"},
                                                               1.23)
    (h,) = payloads(built, [card(built, "2026-11-09", "shortfall")["history_fact_id"]])
    n = built.execute("SELECT count(*) FROM elia_ods134 WHERE imbalanceprice >= 1234.34 AND datetime < "
                      "'2026-11-08T23:00:00Z' AND qualitystatus != 'DataIssue'").fetchone()[0]
    assert (h["count"], h["days"], h["record"], h["flagged"]) == (n, ["2026-08-15", "2026-06-23", "2026-05-01"],
                                                                  False, True)


def test_a_flagged_price_is_never_a_record(elia_db):  # 14,400 EUR/MWh on 7 Dec 2026 is DataIssue
    elia_db.execute("UPDATE elia_ods134 SET imbalanceprice = 14400, qualitystatus = 'DataIssue' WHERE datetime = "
                    "'2026-11-20T16:00:00Z'")
    elia_db.execute("INSERT INTO event (id, day, direction, at, imbalance, drivers, visible_from) VALUES "
                    "('e_2026-11-21_surplus', '2026-11-21', 'surplus', '2026-11-21T12:00:00Z', 0, '{}', '')")
    events.build(elia_db)  # a card from earlier thresholds is rebuilt too (bulk, 10 Dec: KeyError 'episodes')
    old = card(elia_db, "2026-11-21", "surplus")
    assert old["episodes"] == [] and payloads(elia_db, [old["history_fact_id"]])
    (h,) = payloads(elia_db, [card(elia_db, "2026-11-20", "shortfall")["history_fact_id"]])
    assert (h["record"], h["flagged"], h["prev"]["price"]) == (True, True, 3121.618)  # said "would be", not counted
    later = [card(elia_db, d, "shortfall") for d in ("2026-11-24", "2026-11-25", "2026-11-26")]
    assert all(p["prev"]["price"] == 3121.618 for p in payloads(elia_db, [c["history_fact_id"] for c in later if c]))
