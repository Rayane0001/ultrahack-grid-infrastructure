"""Q2: a price event, its drivers in MW, precedents with same/different cause, through `ask`, offline."""
import json
import random
import re
import shutil
from pathlib import Path
from urllib.parse import unquote_plus

import httpx
import pytest
from fakes import fake_llm, understood

from onrecord import db as dbm
from onrecord.ask import ask
from onrecord.collect import energycharts
from onrecord.facts import events
from onrecord.questions.when import named_day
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
    fake_llm(monkeypatch, {**understood("Q2", topic="price spike", language=lang), "period_from": start,
                           "period_to": end}, choose=choose)
    return ask("Prices spiked. What happened, and has this happened before?", conn=db, as_of=AS_OF)


def test_tihange_3_through_ask(q2db, monkeypatch):
    a = q2(q2db, monkeypatch, "2026-11-09T16:00:00Z", "2026-11-09T22:00:00Z")
    outage, event, prec = (line.text for line in a.lines[:3])
    assert outage == ("TIHANGE 3 stopped at 9 November 2026, 18:54 (Belgian time): 1,030 MW lost. "
                      "Notice published at 18:56.")
    assert event.startswith("The shortfall reached 1,440 MW at 20:15 and the price 1,234.34 EUR/MWh at 19:30 "
                            "(Belgian time), the deepest shortfall since 29 June 2024; main driver: forced outages. "
                            "Against forecast: forced outages -1,030 MW, wind +93 MW, load -52 MW, solar 0 MW; 451 MW "
                            "not explained.")
    # the price of the shortfall's own quarter-hour (400), not the highest within hours of it (625: tester, 10 Dec)
    assert prec.startswith("Earlier days beyond 1,152 MW (shortfall): 29 June 2024: 1,681 MW, 400.00 EUR/MWh")
    assert all(p["price_at"] == p["at"] for p in json.loads(q2db.execute(
        "SELECT payload FROM fact WHERE id = ?", (a.lines[2].fact_ids[0],)).fetchone()[0])["precedents"])
    days = json.loads(q2db.execute("SELECT payload FROM fact WHERE id = ?", (a.lines[2].fact_ids[0],)).fetchone()[0])
    asked = unquote_plus(a.lines[2].query)  # each day's price quarter-hour is in the query: its price is in the reply
    assert all(f"datetime=date'{p['price_at']}'" in asked and f"datetime=date'{p['at']}'" in asked
               for p in days["precedents"])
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
    assert "-15\u202f000,00 EUR/MWh" in a.lines[0].text and "facteur principal : solaire" in a.lines[0].text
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
    assert [line.kind for line in a.lines] == ["absence", "fact", "fact"]  # no rare event, then the period's prices
    assert a.lines[0].text == "No rare imbalance price or shortfall on 20 November 2026."
    assert "Imbalance price from 20 November 2026" in a.lines[1].text and a.lines[1].query  # where it looked
    gap = q2(q2db, monkeypatch, "2024-01-20T00:00:00Z", "2024-01-20T03:00:00Z")  # before the record: where we looked,
    assert "Imbalance prices and system imbalance per quarter-hour" in gap.lines[0].text  # titles, not ids


def test_a_whole_day_is_that_day_only(q2db, monkeypatch):  # found by `eval --bulk`: 29 Dec 22:15 shown for 30 Dec
    a = q2(q2db, monkeypatch, "2024-12-29T23:00:00Z", "2024-12-30T22:59:59Z")  # how the model ends a day
    events = [f for x in a.lines for f in q2db.execute("SELECT payload FROM fact WHERE id = ? AND json_extract("
                                                        "payload, '$.template') = 'event'", (x.fact_ids[0],))]
    assert events and all("2024-12-29T23:00:00Z" <= json.loads(f[0])["price_at"] < "2024-12-30T23:00:00Z"
                          for f in events)


def test_every_event_of_the_day_names_its_units(q2db, monkeypatch):  # found by `eval --bulk`: 2nd event unnamed
    fake_llm(monkeypatch, understood() | {"period_from": "2024-10-11T22:00:00Z", "period_to": "2024-10-12T22:00:00Z"})
    a = ask("What happened on 12 October 2024?", conn=q2db, as_of=AS_OF, brief=True)
    text = " ".join(x.text for x in a.lines)
    assert "SAINT-GHISLAIN STEG stopped" in text and "Zandvliet Power stopped" in text  # first event, then second


def test_query_links_use_date_literals(q2db):  # found by `eval --bulk --online`: Elia's API refused 'datetime="..."'
    links = [r[0] for r in q2db.execute("SELECT query FROM fact WHERE query LIKE '%ods134%' OR query LIKE '%ods179%'")]
    assert links and not [u for u in links if re.search(r"date(time)?(%3D|%3E%3D|%3C%3D)%22", u)]
    f = dict(q2db.execute("SELECT * FROM fact WHERE query LIKE '%ods134%'").fetchone())
    again = dict(kind=f["kind"], source_title=f["source_title"], url=f["url"], published=f["published"],
                 visible_from=f["visible_from"], payload={}, key=("event", "x"), query="new")
    fid = dbm.add_fact(q2db, **again)  # a rebuild repairs a stored link and keeps when we first saw the fact (D1)
    q2db.execute("UPDATE fact SET query = 'old', first_seen = '2024-01-01T00:00:00Z' WHERE id = ?", (fid,))
    dbm.add_fact(q2db, **again)
    assert tuple(q2db.execute("SELECT query, first_seen FROM fact WHERE id = ?", (fid,)).fetchone()) == (
        "new", "2024-01-01T00:00:00Z")


@pytest.mark.parametrize("q, lo, hi", [
    ("Prices spiked on Monday evening.", "2026-12-06T23:00:00Z", "2026-12-07T23:00:00Z"),
    ("les prix ont flambé lundi soir", "2026-12-06T23:00:00Z", "2026-12-07T23:00:00Z"),
    ("maandagavond schoot de prijs omhoog", "2026-12-06T23:00:00Z", "2026-12-07T23:00:00Z"),
    ("Montagabend", "2026-12-06T23:00:00Z", "2026-12-07T23:00:00Z"),
    ("on Tuesday", "2026-12-07T23:00:00Z", "2026-12-08T23:00:00Z"),
    ("yesterday evening", "2026-12-07T23:00:00Z", "2026-12-08T23:00:00Z"),
    ("wat gebeurde er gisteren?", "2026-12-07T23:00:00Z", "2026-12-08T23:00:00Z"),
    ("avant-hier", "2026-12-06T23:00:00Z", "2026-12-07T23:00:00Z"),
    ("today", "2026-12-08T23:00:00Z", "2026-12-09T23:00:00Z")])
def test_named_day_asked_at_ten_past_midnight(q, lo, hi):  # Wed 9 Dec 2026, 00:10 Belgian time
    assert named_day(q, "2026-12-08T23:10:00Z") == (lo, hi)


def test_named_day_on_the_25_hour_day():  # Sun 25 Oct 2026, clocks go back
    assert named_day("on Sunday", "2026-10-26T09:00:00Z") == ("2026-10-24T22:00:00Z", "2026-10-25T23:00:00Z")


@pytest.mark.parametrize("q", ["what happened this week?", "Was ist hier passiert?", "Tuesday in 2025",
                               "in November", "between 3 November and 5 November"])
def test_named_day_leaves_the_rest_to_the_model(q):
    assert named_day(q, "2026-11-12T12:00:00Z") is None


@pytest.mark.parametrize("q", ["Monday 9 November in the evening", "le 9 novembre au soir", "lundi 09/11",
                               "Nov 9th", "op 9 november 2026", "am 9. November"])
def test_written_date_is_that_belgian_day(q):  # the model read "le 9 novembre au soir" as 10 November
    assert named_day(q, "2026-11-12T12:00:00Z") == ("2026-11-08T23:00:00Z", "2026-11-09T23:00:00Z")


def test_written_date_without_year_is_never_in_the_future():
    assert named_day("9 December", "2026-11-12T12:00:00Z") == ("2025-12-08T23:00:00Z", "2025-12-09T23:00:00Z")


def test_no_such_day_is_left_to_the_search():
    assert named_day("30 February 2026", "2026-12-07T12:00:00Z") is None


@pytest.mark.parametrize("q, lo, hi", [  # asked Sunday 20 Oct 2024 and Wednesday 5 Jun 2024
    ("the trip last weekend", "2024-10-11T22:00:00Z", "2024-10-13T22:00:00Z"),
    ("this weekend", "2024-10-18T22:00:00Z", "2024-10-20T22:00:00Z"),
    ("last week", "2024-10-06T22:00:00Z", "2024-10-13T22:00:00Z")])
def test_weekends_and_weeks(q, lo, hi):
    assert named_day(q, "2024-10-20T12:00:00Z") == (lo, hi)


def test_early_this_week_runs_from_monday_to_now():
    assert named_day("the 2000 euro thing early this week", "2024-06-05T12:00:00Z") == ("2024-06-02T22:00:00Z",
                                                                                         "2024-06-05T12:00:00Z")


def test_hier_is_yesterday_only_in_french():
    assert named_day("Wat is hier gebeurd?", "2026-11-12T12:00:00Z", "nl") is None
    assert named_day("Que s'est-il passé hier ?", "2026-11-12T12:00:00Z", "fr") == ("2026-11-10T23:00:00Z",
                                                                                    "2026-11-11T23:00:00Z")


def test_weekday_wins_over_the_models_period(q2db, monkeypatch):  # 9 Nov 2026 was a Monday; the model said Tuesday
    fake_llm(monkeypatch, understood() | {"period_from": "2026-11-09T23:00:00Z", "period_to": "2026-11-10T23:00:00Z"})
    a = ask("Prices spiked on Monday evening. What happened?", conn=q2db, as_of="2026-11-11T08:00:00Z")
    assert any("1,030 MW" in x.text for x in a.lines)


def test_a_day_not_validated_yet_is_read_from_the_near_real_time_feed(db, monkeypatch):  # "yesterday", 9 Dec: Elia
    for ds in ("ods134", "ods162"):  # validates a day late, and "no rare price" was claimed on no data
        db.execute(f"CREATE TABLE elia_{ds} (datetime TEXT, imbalanceprice REAL, systemimbalance REAL, "
                   "visible_from TEXT)")
    db.executemany("INSERT INTO elia_ods162 VALUES (?, ?, 0, ?)", [
        ("2026-12-08T10:00:00Z", 1000.0, "2026-12-08T10:05:00Z"),
        ("2026-12-08T11:00:00Z", 200.0, "2026-12-08T11:05:00Z")])
    db.commit()
    day = {"period_from": "2026-12-07T23:00:00Z", "period_to": "2026-12-08T23:00:00Z"}
    fake_llm(monkeypatch, {**understood("Q2"), **day})
    a = ask("What happened on the balancing market yesterday?", conn=db, as_of="2026-12-09T21:40:00Z")
    assert a.lines[0].text.startswith("Elia has not yet published its validated prices on 8 December 2026")
    assert "1,000.00 EUR/MWh" in a.lines[1].text and "ods162" in a.lines[1].query


def test_why_prices_were_high_starts_with_the_highest(q2db):  # not a -1,000 EUR/MWh one, larger in absolute value
    from onrecord.questions import q2 as q2m

    period = {"language": "en", "period_from": "2024-05-22T00:00:00Z", "period_to": AS_OF, "user": None}
    def first(question):
        c = q2m.search(q2db, {**period, "question": question}, AS_OF, None)
        return next(i.facts[0]["payload"]["price"] for i in c.items if i.facts[0]["payload"].get("template") == "event")
    prices = [f["payload"]["price"] for f in dbm.visible(q2db, AS_OF, f"{q2m.EVENT} AND json_extract(payload, "
                                                         "'$.level') IN ('top1', 'bottom1')")]
    assert first("Why were prices so high?") == max(prices) and first("Why were prices negative?") == min(prices)


def test_a_direction_asked_wins_over_the_price_level():  # q2-de-feb, 8 Feb 2025: the top-1% spike led "why negative?"
    from onrecord.questions import q2 as q2m

    day = [{"payload": {"level": "top1", "price": 478.278}}, {"payload": {"level": None, "price": -450.0}}]
    lead = sorted(day, key=q2m.rank({"question": "Warum war der Ausgleichsenergiepreis negativ?"}))[0]
    assert lead["payload"]["price"] == -450.0


NOV9 = {"period_from": "2026-11-08T23:00:00Z", "period_to": "2026-11-09T23:00:00Z"}


@pytest.mark.parametrize("q, lead", [  # live 10 Dec: "Tuesday evening" showed 11:00, not 1,000 EUR/MWh at 19:30
    ("Prices spiked on Monday 9 November in the morning. What happened?", "581.26 EUR/MWh at 08:15 (Belgian time)"),
    ("Was ist am 9. November morgens passiert?", "581,26 EUR/MWh um 08:15 (belgische Zeit)"),
    ("What happened on 9 November at 19:30?", "1,234.34 EUR/MWh at 19:30 (Belgian time)"),
    ("What happened on 9 November?", "1,234.34 EUR/MWh at 19:30 (Belgian time)")])
def test_the_part_of_the_day_named_picks_the_episode(q2db, monkeypatch, q, lead):
    fake_llm(monkeypatch, understood(language="de" if "Was" in q else "en") | NOV9)
    a = ask(q, conn=q2db, as_of=AS_OF, brief=True)
    events = [x.text for x in a.lines if "reached" in x.text or "erreichte" in x.text]
    assert lead in events[0] and len(events) == 1  # the other episode is named, not told twice
    others = next(x.text for x in a.lines if x.text.startswith(("Other extreme prices", "Weitere extreme")))
    assert ("581" in others) != ("581" in lead) and ("234" in others) != ("234" in lead)
    assert ("234" in others) == ("possibly wrong" in others or "möglicherweise falsch" in others)  # its DataIssue
    assert len({x.text for x in a.lines}) == len(a.lines)  # the full brief never repeats a line


def test_a_part_of_the_day_without_an_episode_says_so(q2db, monkeypatch):
    fake_llm(monkeypatch, understood() | NOV9)
    a = ask("What happened on 9 November in the afternoon?", conn=q2db, as_of=AS_OF)
    assert a.lines[0].kind == "absence" and a.lines[0].text.startswith(
        "No extreme imbalance price in the afternoon (12:00–18:00, Belgian time) that day")
    assert "1,234.34 EUR/MWh at 19:30" in " ".join(x.text for x in a.lines)


def test_has_this_happened_before_is_answered_on_price(q2db, monkeypatch):  # a bid-driven spike has no shortfall
    a = q2(q2db, monkeypatch, "2026-08-14T22:00:00Z", "2026-08-15T22:00:00Z")  # precedent
    assert "we do not analyse" in a.lines[0].text
    assert a.lines[1].text == ("3,121.62 EUR/MWh is the highest imbalance price in the record since 22 May 2024, 1.2 "
                               "times the previous one; the previous record was 2,547.85 EUR/MWh on 30 June 2025, "
                               "20:00 (Belgian time).")
    assert "order_by=imbalanceprice%20desc&limit=1" in a.lines[1].query
    fake_llm(monkeypatch, understood() | NOV9)
    b = ask("What happened on 9 November? Has this happened before?", conn=q2db, as_of=AS_OF, brief=True)
    prices = next(x for x in b.lines if x.text.startswith("Before that day"))  # in the brief: after the precedents
    n = q2db.execute("SELECT count(*) FROM elia_ods134 WHERE imbalanceprice >= 1234.34 AND datetime < "
                     "'2026-11-08T23:00:00Z' AND qualitystatus != 'DataIssue'").fetchone()[0]
    assert prices.text.startswith(f"Before that day, since 22 May 2024: {n} quarter-hours at 1,234.34 EUR/MWh or above;"
                                  " last days: 15 August 2026, 23 June 2026, 1 May 2026.")


def test_elia_flags_in_plain_words(q2db, monkeypatch):
    a = q2(q2db, monkeypatch, "2026-11-09T16:00:00Z", "2026-11-09T22:00:00Z", "fr")
    assert a.lines[1].text.endswith("(1\u202f234,34 EUR/MWh : Elia signale cette valeur comme peut-être erronée; "
                                    "1\u202f440 MW : Elia n'a pas encore validé cette valeur)")
    assert "DataIssue" not in " ".join(x.text for x in a.lines)


def test_a_week_shows_its_days_before_a_price_history(q2db, monkeypatch):  # live 10 Dec: "last week" lost a day
    a = q2(q2db, monkeypatch, "2026-11-15T23:00:00Z", "2026-11-22T23:00:00Z")
    assert sum("reached" in x.text for x in a.lines) == 3 and not any("Before that day" in x.text for x in a.lines)
