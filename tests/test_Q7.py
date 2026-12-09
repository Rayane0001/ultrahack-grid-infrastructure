"""Q7 figures over a past period: written by code from the stored rows, each with the Elia query that returns it."""
import re
from urllib.parse import unquote_plus

import pytest

from onrecord.ask import ask
from tests.fakes import fake_llm, understood

NOV = {"period_from": "2026-10-31T23:00:00Z", "period_to": "2026-11-30T23:00:00Z"}
AS_OF = "2026-12-07T12:00:00Z"


def asked(conn, monkeypatch, q, **u):
    fake_llm(monkeypatch, {**understood("figure", **{k: v for k, v in u.items() if k not in NOV}),
                           **{k: v for k, v in u.items() if k in NOV}})
    return ask(q, conn=conn, as_of=AS_OF)


@pytest.mark.parametrize("period", [NOV, {"period_from": "2026-11-01T00:00:00Z", "period_to": "2026-11-30T23:59:59Z"}])
def test_price_statistics_of_a_past_month_stay_figures(elia_db, monkeypatch, period):  # not a past "forecast" (Q2)
    """The month is the Belgian one, also when the model reads it in UTC (seen 9 Dec 2026: 246.13 for 246.22)."""
    expect = elia_db.execute("SELECT count(*), avg(imbalanceprice), sum(imbalanceprice < 0) FROM elia_ods134 WHERE "
                             "datetime >= ? AND datetime < ?", (NOV["period_from"], NOV["period_to"])).fetchone()
    a = asked(elia_db, monkeypatch, "Average imbalance price in November 2026?", metric="price_stats", **period)
    stats, neg = a.lines
    assert a.type == "figure" and expect[0] == 2880
    assert stats.text.startswith(f"Imbalance price from 1 November 2026 to 30 November 2026 (2,880 quarter-hours): "
                                 f"average {expect[1]:,.2f} EUR/MWh, highest")
    assert neg.text.startswith(f"{expect[2]:,} of the 2,880 quarter-hours")
    assert "imbalanceprice < 0 and datetime >= date'2026-10-31T23:00:00Z'" in unquote_plus(neg.query)
    assert a.receipt.lines_rejected == 0


def test_outage_ranking_counts_what_was_public_then(elia_db, monkeypatch):
    rows = elia_db.execute("SELECT productionunitname, count(DISTINCT mrid) FROM elia_ods202 WHERE type = 'Forced' AND "
                           "startdatetime >= '2025-12-31T23:00:00Z' GROUP BY 1 ORDER BY 2 DESC").fetchall()
    later = elia_db.execute("SELECT mrid FROM elia_ods202 WHERE productionunitname = ? AND type = 'Forced' AND "
                            "startdatetime >= '2025-12-31T23:00:00Z' LIMIT 1", (rows[0][0],)).fetchone()[0]
    elia_db.execute("UPDATE elia_ods202 SET visible_from = '2026-12-08T00:00:00Z' WHERE mrid = ?", (later,))
    elia_db.commit()
    [line] = asked(elia_db, monkeypatch, "Which plant had the most forced outages this year?",
                   metric="outage_ranking", period_from="2025-12-31T23:00:00Z").lines
    assert f"Most per unit: {rows[0][0]} ({rows[0][1] - 1})" in line.text  # the notice seen after as_of is not counted
    assert "Per owner: Engie Electrabel (" in line.text and "ods202" in line.query


def test_installed_storage_and_what_is_new(elia_db, monkeypatch):
    [line] = asked(elia_db, monkeypatch, "How many MW of batteries are installed?", metric="installed_mw",
                   fuel="Energy Storage").lines
    assert line.text.startswith("Energy Storage on Elia's unit register of 2 December 2026: 20 units, 914 MW in all, "
                                "the largest ")
    assert "fueltypepublication=\"Energy Storage\" and date = date'2026-12-01T23:00:00Z'" in unquote_plus(line.query)
    assert re.search(r"were not on the register of \d+ \w+ \d{4}: [^-].* \(\d+ MW\)", line.text)  # h-q1-de-estor
    [none] = asked(elia_db, monkeypatch, "How many MW are installed?", metric="installed_mw").lines
    assert none.kind == "absence"
