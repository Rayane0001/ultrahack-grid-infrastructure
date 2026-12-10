"""Q7 figures over a past period: written by code from the stored rows, each with the Elia query that returns it."""
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import unquote_plus

import pytest

from onrecord.ask import ask
from tests.fakes import fake_llm, understood

NOV = {"period_from": "2026-10-31T23:00:00Z", "period_to": "2026-11-30T23:00:00Z"}
AS_OF = "2026-12-07T12:00:00Z"


def asked(conn, monkeypatch, q, qtype="figure", **u):
    fake_llm(monkeypatch, {**understood(qtype, **{k: v for k, v in u.items() if k not in NOV}),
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


def test_count_above_a_price_per_year_named(elia_db, monkeypatch):
    """Jury pass, 10 Dec 2026: "above 1,000 EUR/MWh in 2026 vs 2025" got the period's average; now a count per year,
    in Belgian years, with the query grouped the same way."""
    n = [elia_db.execute("SELECT count(*) FROM elia_ods134 WHERE imbalanceprice > 1000 AND datetime >= ? AND "
                         "datetime < ?", b).fetchone()[0] for b in (("2024-12-31T23:00:00Z", "2025-12-31T23:00:00Z"),
                                                                    ("2025-12-31T23:00:00Z", AS_OF))]
    [line] = asked(elia_db, monkeypatch, "How often was the imbalance price above 1,000 EUR/MWh in 2026 vs 2025?",
                   metric="price_stats", period_from="2025-01-01T00:00:00Z").lines
    assert line.text.startswith(f"Imbalance price above 1,000.00 EUR/MWh: 1 January 2025 to 31 December 2025: {n[0]} "
                                "of the 35,040 quarter-hours; 1 January 2026 to ")
    assert f": {n[1]} of the " in line.text and "imbalanceprice > 1000 and" in unquote_plus(line.query)
    assert "group_by=year(datetime)&" in unquote_plus(line.query)  # the reply holds each year's count


def test_dayahead_two_zones_compared(elia_db, monkeypatch):
    """"BE vs FR day-ahead last week" was "not covered" (the model said other): hourly averages per zone, and the gap,
    by code from the stored energy-charts prices."""
    t0 = datetime(2026, 11, 1, 23, tzinfo=UTC)  # 2 and 3 November, Belgian days, in quarter-hours
    rows = [(z, (t0 + timedelta(minutes=15 * i)).strftime("%Y-%m-%dT%H:%M:%SZ"), base + i // 4 % 24 + i % 4 / 4,
             "2026-11-01T00:00:00Z", "2026-11-01T00:00:00Z") for z, base in (("BE", 100.0), ("FR", 90.0))
            for i in range(4 * 48)]
    elia_db.execute("CREATE TABLE IF NOT EXISTS dayahead (zone TEXT, datetime TEXT, price REAL, first_seen TEXT, "
                    "visible_from TEXT, PRIMARY KEY (zone, datetime))")
    elia_db.executemany("INSERT INTO dayahead VALUES (?,?,?,?,?)", rows)
    elia_db.commit()
    a = asked(elia_db, monkeypatch, "BE vs FR day-ahead prices over those two days", qtype="other",
              period_from="2026-11-01T23:00:00Z", period_to="2026-11-03T23:00:00Z")
    be, fr, gap = a.lines
    assert a.type == "figure"
    assert be.text.startswith("Day-ahead price, Belgium, per hour: 2 November 2026 to 3 November 2026 (48 hours)")
    assert "average 111.88 EUR/MWh, highest 123.38 EUR/MWh on 2 November 2026, 23:00 (Belgian time)" in be.text
    assert "average 101.88" in fr.text
    assert gap.text == "Over these hours, Belgium averaged 10.00 EUR/MWh higher than France."
    assert "bzn=BE" in be.query and a.receipt.lines_rejected == 0


def test_a_negative_price_that_did_not_happen_is_said_first(elia_db, monkeypatch):
    """Live, 10 Dec 2026: "why were prices negative last weekend?" got two positive spikes. The first line now says
    there was none, with the lowest price; the second how often prices are negative per year."""
    lo, hi = "2026-11-27T23:00:00Z", "2026-11-29T23:00:00Z"
    low = elia_db.execute("SELECT min(imbalanceprice), sum(imbalanceprice < 0) FROM elia_ods134 WHERE datetime >= ? "
                          "AND datetime < ?", (lo, hi)).fetchone()
    assert low[1] == 0  # the fixture's weekend of 28-29 November 2026 had no negative price
    fake_llm(monkeypatch, {**understood("Q2", topic="negative prices", metric="price_stats"), "period_from": lo,
                           "period_to": hi})  # x-w5-premise-nl: the model left a metric on its event reading
    a = ask("Why were prices negative last weekend?", conn=elia_db, as_of="2026-12-01T20:00:00Z")
    first, years = a.lines
    assert first.text.startswith(f"No negative price from 28 November 2026 to 29 November 2026: the lowest imbalance "
                                 f"price was {low[0]:,.2f} EUR/MWh on ")
    assert years.text.startswith("Imbalance price below 0.00 EUR/MWh: 22 May 2024 to 31 December 2024: ")
    assert a.receipt.lines_rejected == 0


def test_how_often_negative_without_a_period_counts_per_year(elia_db, monkeypatch):
    [line] = asked(elia_db, monkeypatch, "How often are imbalance prices negative?", metric="price_stats").lines
    assert line.text.count(" of the ") == 3 and "1 January 2025 to 31 December 2025" in line.text


def test_compared_to_last_year_counts_both(elia_db, monkeypatch):
    """"…compared to last year" was dropped: the same period a year before is counted beside it."""
    [line] = asked(elia_db, monkeypatch, "How many quarter-hours below -100 EUR/MWh in November compared to last year?",
                   metric="price_stats", **NOV).lines
    assert line.text.startswith("Imbalance price below -100.00 EUR/MWh: 1 November 2025 to 30 November 2025: ")
    assert "; 1 November 2026 to 30 November 2026: " in line.text


def test_a_second_part_not_answered_is_named(elia_db, monkeypatch):
    """Jury pass, 10 Dec 2026: "… and why?" under a count was dropped in silence."""
    a = asked(elia_db, monkeypatch, "How often was the imbalance price above 1,000 EUR/MWh in 2026 and why?",
              metric="price_stats", period_from="2025-12-31T23:00:00Z")
    assert a.notice.endswith('Not answered here: "why". Ask it on its own and I will look for it.')


def test_this_week_against_last_week(elia_db, monkeypatch):
    """"Compare imbalance prices this week with last week" gave last week alone: both weeks, Monday to Monday."""
    fake_llm(monkeypatch, {**understood("figure", metric="price_stats"), "period_from": "2026-11-22T23:00:00Z",
                           "period_to": "2026-11-29T23:00:00Z"})
    lines = ask("Compare imbalance prices this week with last week", conn=elia_db, as_of="2026-12-01T20:00:00Z").lines
    assert [x.text[:60] for x in lines] == ["Imbalance price from 23 November 2026 to 29 November 2026 (6",
                                            "Imbalance price from 30 November 2026 to 1 December 2026 (17"]


def test_negative_hours_are_day_ahead_hours(elia_db, monkeypatch):
    """"How many negative hours in 2026?": hours are the day-ahead market's; the imbalance price is per quarter-hour."""
    from pathlib import Path

    from onrecord.collect import energycharts
    from onrecord.questions.route import route

    energycharts.load_fixture(elia_db, Path(__file__).parent / "fixtures/dayahead.json.gz")
    a = asked(elia_db, monkeypatch, "How many negative hours were there in 2026?", qtype="other",
              period_from="2025-12-31T23:00:00Z")
    assert a.type == "figure" and a.lines[0].text.startswith("Day-ahead price, Belgium, per hour: ")
    u = {**understood("other"), "period_from": "2025-12-31T23:00:00Z"}
    assert route(elia_db, u, AS_OF, "How many hours was Tihange 3 down in 2026?")["type"] == "other"


def test_a_follow_up_keeps_the_price_counted(elia_db, monkeypatch):
    """"And in 2025?" after "above 1,000 EUR/MWh in 2026" gave 2025's average: the same count, for 2025."""
    fake_llm(monkeypatch, {**understood("figure", metric="price_stats"), "period_from": "2025-12-31T23:00:00Z"},
             {**understood("figure", follow_up=True), "period_from": "2024-12-31T23:00:00Z",
              "period_to": "2025-12-31T23:00:00Z"})
    ask("How often was the imbalance price above 1,000 EUR/MWh in 2026?", conn=elia_db, user="web:c", as_of=AS_OF)
    [line] = ask("And in 2025?", conn=elia_db, user="web:c", as_of=AS_OF).lines
    assert line.text.startswith("Imbalance price above 1,000.00 EUR/MWh: 1 January 2025 to 31 December 2025: ")


def test_a_follow_up_on_negative_prices_stays_on_negative_prices(elia_db, monkeypatch):
    lo, hi = "2026-11-20T23:00:00Z", "2026-11-22T23:00:00Z"
    first = {**understood("Q2"), "period_from": "2026-11-27T23:00:00Z", "period_to": "2026-11-29T23:00:00Z"}
    fake_llm(monkeypatch, first, {**understood("Q2", follow_up=True), "period_from": lo, "period_to": hi})
    ask("Why were prices negative last weekend?", conn=elia_db, user="web:n", as_of="2026-12-01T20:00:00Z")
    a = ask("And the weekend before?", conn=elia_db, user="web:n", as_of="2026-12-01T20:00:00Z")
    neg = elia_db.execute("SELECT count(*) FROM elia_ods134 WHERE imbalanceprice < 0 AND datetime >= ? AND "
                          "datetime < ?", (lo, hi)).fetchone()[0]
    assert a.lines[0].text.startswith("Imbalance price below 0.00 EUR/MWh: " if neg else "No negative price from 21 ")


def test_two_zones_last_week_is_one_week_and_a_spike_ahead_is_not_a_forecast(db):
    from onrecord.questions import counts
    from onrecord.questions.route import route

    assert counts.periods("BE vs FR day-ahead last week", "a", "b", AS_OF) == [("a", "b")]  # x-w5-da-be-fr
    u = {**understood("Q2"), "period_from": "2026-11-08T23:00:00Z"}  # x-trap-future: not public yet, said so
    assert route(db, u, "2026-11-08T12:00:00Z", "Why did prices spike on 9 November 2026?")["type"] == "Q2"


def test_a_rare_count_names_each_quarter_hour(elia_db, monkeypatch):
    """"How often above 10,000 EUR/MWh?" without a period: per year since the record starts, each one named."""
    top = elia_db.execute("SELECT datetime, imbalanceprice FROM elia_ods134 ORDER BY imbalanceprice DESC LIMIT 1"
                          ).fetchone()
    [line] = asked(elia_db, monkeypatch, f"How often was the imbalance price above {top[1] - 1:.0f} EUR?",
                   metric="price_stats").lines
    assert line.text.startswith("Imbalance price above ") and "22 May 2024 to 31 December 2024: " in line.text
    assert line.text.count(" of the ") == 3 and f": {top[1]:,.2f} EUR/MWh)" in line.text


def test_a_count_says_how_many_values_elia_has_not_validated(elia_db, monkeypatch):
    n = elia_db.execute("SELECT count(*) FROM elia_ods134 WHERE imbalanceprice > 0 AND qualitystatus != 'Validated' "
                        "AND datetime >= '2026-11-30T23:00:00Z'").fetchone()[0]
    [line] = asked(elia_db, monkeypatch, "How often was the imbalance price above 0 EUR on 1 December 2026?",
                   metric="price_stats", period_from="2026-11-30T23:00:00Z", period_to="2026-12-01T23:00:00Z").lines
    assert n > 3 and line.text.endswith(f"({n} of them not validated by Elia or marked as possibly wrong).")


def test_the_highest_price_and_why_is_its_event_explained(db):
    from onrecord.questions.route import route

    u = {**understood("figure", metric="price_stats"), "period_from": "2026-11-29T23:00:00Z",
         "period_to": "2026-12-06T23:00:00Z"}
    assert route(db, u, AS_OF, "What was the highest imbalance price last week and why?")["type"] == "Q2"
    assert route(db, u, AS_OF, "How often was it above 1,000 EUR/MWh last week and why?")["type"] == "figure"


def test_a_forced_outage_asked_for_hours_of_a_day_is_the_outages_running_then(elia_db, monkeypatch):
    """Tester 2, 10 Dec 2026: "not covered" while ods202 holds Tihange 3. The model's reading (other) is rerouted by
    the question's words; the hours are read by code; an outage begun before the window is in it."""
    q = "Was there a forced outage on 9 November 2026 between 19:00 and 20:30?"
    assert asked(elia_db, monkeypatch, q, qtype="Q6").type == "figure"  # as read in Teams on the VM, 10 Dec 2026
    [line] = asked(elia_db, monkeypatch, q, qtype="other").lines
    assert line.text.startswith("Forced outages running from 9 November 2026, 19:00 to 20:30 (Belgian time)")
    assert "Largest: TIHANGE 3 (1,030 MW lost, since 9 November 2026, 18:54)" in line.text
    assert "startdatetime < date'2026-11-09T19:30:00Z' and enddatetime > date'2026-11-09T18:00:00Z'" in unquote_plus(
        line.query)
    n = int(re.search(r"each: (\d+)\.", line.text)[1])
    assert n == sum(r[0] != "Dismissed" for r in elia_db.execute(
        "SELECT outagestatus, max(version) FROM elia_ods202 WHERE type = 'Forced' AND visible_from <= ? GROUP BY mrid "
        "HAVING startdatetime < '2026-11-09T19:30:00Z' AND enddatetime > '2026-11-09T18:00:00Z'", (AS_OF,)))


@pytest.mark.parametrize("q, want", [
    ("entre 19h et 20h30", ("2026-11-09T18:00:00Z", "2026-11-09T19:30:00Z")),
    ("tussen 19 uur en 20:30", ("2026-11-09T18:00:00Z", "2026-11-09T19:30:00Z")),
    ("7pm to 8:30pm", ("2026-11-09T18:00:00Z", "2026-11-09T19:30:00Z")),
    ("von 23:00 bis 01:00", ("2026-11-09T22:00:00Z", "2026-11-10T00:00:00Z")),
    ("from 9 to 11 November", None), ("on 09.11 and 10.11", None)])
def test_hours_written_in_a_question(q, want):
    from onrecord.questions.when import window

    assert window(q, "2026-11-08T23:00:00Z") == want


def test_alpha_marginal_prices_and_activated_volumes_are_answered_from_the_record(elia_db, monkeypatch):
    """Tester 2, 10 Dec 2026: "the record lacks SI, MIP and alpha"; activated volumes (ods132) had no answer."""
    day = ("2026-11-08T23:00:00Z", "2026-11-09T23:00:00Z")
    elia_db.execute("UPDATE elia_ods134 SET alpha = 0, marginalincrementalprice = 100, marginaldecrementalprice = 20 "
                    "WHERE datetime >= ? AND datetime < ?", day)
    elia_db.execute("UPDATE elia_ods134 SET alpha = 12.5, marginalincrementalprice = 1200 WHERE datetime IN "
                    "('2026-11-09T18:15:00Z', '2026-11-09T18:30:00Z')")
    elia_db.commit()
    nov9 = {"period_from": day[0], "period_to": day[1]}
    [line] = asked(elia_db, monkeypatch, "How many quarter-hours had a non-zero alpha on 9 November 2026?",
                   qtype="other", **nov9).lines
    assert "(96 quarter-hours): not zero in 2 of them; highest 12.50 EUR/MWh on 9 November 2026, 19:15" in line.text
    assert "alpha != 0 and datetime >= date'2026-11-08T23:00:00Z'" in unquote_plus(line.query)
    [line] = asked(elia_db, monkeypatch, "What was the MIP on 9 November 2026 between 19:00 and 20:30?",
                   qtype="Q6", **nov9).lines  # Q6: as read in Teams on the VM, 10 Dec 2026
    assert "(6 quarter-hours): upward (MIP) average 466.67 EUR/MWh, highest 1,200.00 EUR/MWh" in line.text
    want = elia_db.execute("SELECT avg(afrrbeup), max(mfrrbesaup + mfrrbedaup) FROM elia_ods132 WHERE datetime >= ? "
                           "AND datetime < ?", day).fetchone()
    [line] = asked(elia_db, monkeypatch, "How much aFRR and mFRR was activated on 9 November 2026?", qtype="Q1",
                   **nov9).lines
    assert f"upward aFRR {want[0]:,.0f} MW" in line.text and f"(highest {want[1]:,.0f} MW on 9 November" in line.text
    assert "ods132" in line.query and line.source.title == "Activated aFRR and mFRR volumes per quarter-hour"


@pytest.mark.parametrize("q", ["Who supports the new FRR activation strategy?", "Why was alpha so high on 9 November?",
                               "What do the T&C say about mFRR activation volumes?"])
def test_a_rule_a_view_or_a_why_is_not_a_balancing_figure(q):
    from onrecord.questions import balancing

    assert balancing.asked(q) == []
