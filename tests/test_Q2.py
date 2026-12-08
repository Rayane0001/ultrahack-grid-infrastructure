"""Q2: a price event, its drivers in MW, precedents with same/different cause, through `ask`, offline."""
import random
import shutil
from pathlib import Path

import httpx
import pytest
from fakes import fake_llm

from onrecord import db as dbm
from onrecord.ask import ask
from onrecord.collect import energycharts
from onrecord.facts import events
from onrecord.render import eur, mw

AS_OF = "2026-12-01T00:00:00Z"


@pytest.fixture(scope="module")
def built(elia_db_path, tmp_path_factory):
    conn = dbm.connect(shutil.copy(elia_db_path, tmp_path_factory.mktemp("q2") / "q2.db"))
    energycharts.load_fixture(conn, Path(__file__).parent / "fixtures/dayahead.json.gz")
    events.build(conn)
    yield conn
    conn.close()


@pytest.fixture
def q2db(built, monkeypatch):
    monkeypatch.setattr(httpx.Client, "send", lambda *a, **k: pytest.fail("network call"))
    return built


def q2(db, monkeypatch, start, end, lang="en", choose=None):
    fake_llm(monkeypatch, {"type": "Q2", "party": None, "topic": "price spike", "period_from": start,
                           "period_to": end, "language": lang, "follow_up": False}, choose=choose)
    return ask("Prices spiked. What happened, and has this happened before?", conn=db, as_of=AS_OF)


def test_tihange_3_through_ask(q2db, monkeypatch):
    a = q2(q2db, monkeypatch, "2026-11-09T16:00:00Z", "2026-11-09T22:00:00Z")
    outage, event, prec = (line.text for line in a.lines[:3])
    assert outage == ("TIHANGE 3 stopped at 9 November 2026, 18:54 (Belgian time): 1,030 MW lost. "
                      "Notice published at 18:56.")
    assert event.startswith("The shortfall reached 1,440 MW at 20:15 and the price 1,234.34 EUR/MWh at 19:30: the "
                            "deepest shortfall since 29 June 2024. Forced outages -1,030 MW; wind +93 MW, load -52 MW,"
                            " solar 0 MW against forecast; 451 MW not explained. Main driver: forced outages.")
    assert prec.startswith("Earlier days beyond 1,152 MW (shortfall): 29 June 2024: 1,681 MW, 625.00 EUR/MWh")
    assert prec.count("different cause") == 5
    assert a.lines[3].kind == "reading" and "BE 426.70 EUR/MWh" in a.lines[3].text
    assert max(v["price"] for v in a.chart["data"]["values"]) == 1234.34
    drivers = a.chart["vconcat"][2]["data"]["values"]  # F8: the bars carry the event line's own figures
    assert [(d["driver"], d["mw"]) for d in drivers] == [("forced outages", -1030), ("wind", 93), ("solar", 0),
                                                          ("load", -52), ("not explained", -451)]
    assert "TIHANGE 3 -1,030 MW" in str(a.chart["vconcat"][0])  # the trip drawn where it happened
    assert a.receipt.lines_rejected == 0


def test_negative_price_and_not_covered(q2db, monkeypatch):
    a = q2(q2db, monkeypatch, "2026-04-06T08:00:00Z", "2026-04-06T16:00:00Z", "fr")
    assert "-15\u202f000,00 EUR/MWh" in a.lines[0].text and "Facteur principal : solaire" in a.lines[0].text
    b = q2(q2db, monkeypatch, "2026-08-15T06:00:00Z", "2026-08-15T14:00:00Z")
    assert b.lines[0].text.startswith("The price reached 3,121.62 EUR/MWh") and "we do not analyse" in b.lines[0].text


def test_figures_identical_to_queries(q2db, monkeypatch):
    cards = [f["payload"] for f in dbm.visible(q2db, AS_OF, "json_extract(payload, '$.template') = 'event' AND "
                                               "json_extract(payload, '$.covered')")]
    for c in random.Random(7).sample(cards, 10):
        a = q2(q2db, monkeypatch, c["price_at"], c["price_at"], choose=[c["fact_id"]])
        text = next(line.text for line in a.lines if line.fact_ids == [c["fact_id"]])
        si = q2db.execute("SELECT systemimbalance FROM elia_ods134 WHERE datetime = ?", (c["at"],)).fetchone()[0]
        p = q2db.execute("SELECT imbalanceprice FROM elia_ods134 WHERE datetime = ?", (c["price_at"],)).fetchone()[0]
        assert mw(abs(si), "en") in text and eur(p, "en") in text


def test_nothing_in_period_says_where_it_looked(q2db, monkeypatch):
    a = q2(q2db, monkeypatch, "2026-11-20T00:00:00Z", "2026-11-20T03:00:00Z")
    assert [line.kind for line in a.lines] == ["absence"] and "ods134, ods202" in a.lines[0].text
