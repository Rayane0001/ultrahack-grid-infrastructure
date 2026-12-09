"""Q9: "what is coming in the next 24 to 36 hours?" The day-ahead prices already published (Belgium first, the
neighbours in the brief) and Elia's forecasts over the period, three lines at most; what is not published is said,
and nothing is predicted beyond it. Expected prices are read from tests/fixtures/dayahead.json.gz (9-10 Nov 2026)."""
from datetime import timedelta
from pathlib import Path

from onrecord.ask import ask
from onrecord.collect import elia, energycharts
from onrecord.facts.events import iso, ts
from onrecord.questions import figure
from onrecord.render import LANGS
from onrecord.verify import check_line

AFTER, BEFORE = "2026-11-09T12:30:00Z", "2026-11-09T09:00:00Z"  # the auction result is public at 11:00 UTC
TOMORROW = {"period_from": "2026-11-10T00:00:00Z", "period_to": "2026-11-10T23:00:00Z"}
NO_PRICE = "the auction result is published around 13:00 Belgian time the day before."


def prices(conn):
    energycharts.load_fixture(conn, Path(__file__).parent / "fixtures/dayahead.json.gz")


def forecasts(conn, seen="2026-11-09T08:00:00Z"):
    """Load rising and wind falling over 36 hours from 12:30 UTC, collected at `seen`; no solar forecast stored."""
    for ds, value in (("ods002_da", lambda i: 9000 + 10 * i), ("ods086_da", lambda i: 3000 - 10 * i)):
        table = elia.table(conn, ds)
        conn.executemany(f"INSERT INTO {table} (datetime, dayaheadforecast, mostrecentforecast, first_seen, "
                         "visible_from) VALUES (?, 1, ?, ?, ?)",
                         [(iso(ts(AFTER) + timedelta(minutes=15 * i)), value(i), seen, seen) for i in range(144)])
    conn.commit()


def coming(conn, as_of=AFTER, q="What is coming in the next 36 hours?", lang="en", **given):
    return ask(q, conn=conn, qtype="figure", given={"metric": "grid_outlook", **given}, as_of=as_of, language=lang)


def test_published_prices_first_then_the_forecasts_three_lines(db):
    prices(db), forecasts(db)
    a = coming(db)
    price, load, no_solar = a.lines
    assert price.kind == "fact" and price.text == (
        "Day-ahead price, Belgium, 9 November 2026, 13:30 (Belgian time) to 11 November 2026, 00:00 (Belgian time): "
        "207.75 EUR/MWh to 624.18 EUR/MWh, highest at 9 November 2026, 17:45 (Belgian time), lowest at 10 November "
        f"2026, 23:45 (Belgian time). No later price is in the record: {NO_PRICE}")
    assert price.source.title == energycharts.CREDIT and price.source.published == "2026-11-09T11:00:00Z"
    assert price.query == "https://api.energy-charts.info/price?bzn=BE&start=2026-11-09&end=2026-11-10"
    assert load.kind == "fact" and load.text == (
        "Total load, Elia's most recent forecast from 9 November 2026, 13:30 (Belgian time) to 11 November 2026, "
        "01:30 (Belgian time): 9,000 MW to 10,430 MW, highest at 11 November 2026, 01:15 (Belgian time).")
    assert no_solar.kind == "absence" and no_solar.text == (
        "Solar power: no forecast from Elia collected for 9 November 2026, 13:30 (Belgian time) to 11 November "
        "2026, 01:30 (Belgian time).")
    # the rest waits in the brief: wind, then the neighbours' prices
    assert a.brief_available
    brief = [x.text for x in ask("What is coming in the next 36 hours?", conn=db, qtype="figure", brief=True,
                                 given={"metric": "grid_outlook"}, as_of=AFTER).lines if x.kind == "fact"]
    assert [x.split(",")[0] + "," + x.split(",")[1] for x in brief[3:]] == [
        "Day-ahead price, France", "Day-ahead price, the Netherlands", "Day-ahead price, Germany"]
    assert brief[2].startswith("Wind power, Elia's most recent forecast") and "653.38 EUR/MWh" in brief[5]


def test_tomorrow_before_and_after_the_auction(db):
    prices(db)
    before = coming(db, BEFORE, "What is coming tomorrow?", **TOMORROW)
    assert [x.kind for x in before.lines] == ["absence", "absence", "absence"] and not before.brief_available
    assert before.lines[0].text == ("No day-ahead price is in the record for 10 November 2026, 01:00 (Belgian time) "
                                    f"to 10 November 2026, 22:00 (Belgian time): {NO_PRICE}")
    assert before.lines[1].text.startswith("Total load, Wind power, Solar power: no forecast from Elia collected for")
    assert before.lines[2].text.startswith("Tomorrow's risky hours are not predicted yet")  # P9
    after = coming(db, AFTER, "What is coming tomorrow?", **TOMORROW)
    assert after.lines[0].kind == "fact" and after.lines[0].text == (
        "Day-ahead price, Belgium, 10 November 2026, 01:00 (Belgian time) to 11 November 2026, 00:00 (Belgian time): "
        "207.75 EUR/MWh to 455.68 EUR/MWh, highest at 10 November 2026, 17:45 (Belgian time), lowest at 10 November "
        "2026, 23:45 (Belgian time).")


def test_nothing_is_predicted_beyond_what_is_published(db):
    prices(db)
    for metric in ("spike_risk", "grid_outlook"):  # "will prices spike next Tuesday?"
        a = ask("Will prices spike next Tuesday?", conn=db, qtype="figure", as_of=AFTER,
                given={"metric": metric, "period_from": "2026-11-17T00:00:00Z", "period_to": "2026-11-17T23:00:00Z"})
        [line] = a.lines
        assert line.kind == "absence" and line.text == (
            "This outlook covers the next 36 hours, to 11 November 2026, 01:30 (Belgian time): day-ahead prices are "
            "not published further, and we predict nothing beyond what is published.")


def test_a_short_window_stays_the_grid_outlook_of_q7(db):
    prices(db), forecasts(db)
    a = coming(db, q="Can you forecast the grid for the next 5 hours?")
    assert [x.text.split(",")[0] for x in a.lines[:2]] == ["Total load", "Wind power"]
    assert not [x for x in a.lines if "Day-ahead price" in x.text]
    assert a.lines[0].text.endswith(": 9,000 MW to 9,190 MW, highest at 18:15.")


def test_same_facts_in_the_four_languages_and_no_figure_without_origin(db):
    prices(db), forecasts(db)
    answers = {lang: coming(db, lang=lang) for lang in LANGS}
    for a in answers.values():
        assert [x.kind for x in a.lines] == ["fact", "fact", "absence"] and a.receipt.lines_rejected == 0
        assert [x.source for x in a.lines] == [x.source for x in answers["en"].lines]
    assert answers["fr"].lines[0].text.startswith("Prix day-ahead, Belgique, du 9 novembre 2026, 13:30 (heure belge)")
    assert "624,18 EUR/MWh" in answers["nl"].lines[0].text and "624,18 EUR/MWh" in answers["de"].lines[0].text
    for lang in LANGS:  # V2 on every line the day view can write
        c = figure.search(db, {"language": lang, "metric": "grid_outlook", "question": "next 36 hours"}, AFTER, None)
        late = figure.search(db, {"language": lang, "metric": "grid_outlook", **TOMORROW}, BEFORE, None)
        far = figure.search(db, {"language": lang, "metric": "spike_risk", "period_from": "2026-11-17T00:00:00Z"},
                            AFTER, None)
        for it in c.items + c.extra + late.extra + far.extra:
            assert check_line(it.line.text, kind=it.line.kind, allowed=it.allowed) == [], it.line.text
            assert check_line(it.line.text + " Prices will rise by 600%.", kind=it.line.kind,
                              allowed=it.allowed) == ["figure without origin: 600"]


def test_the_weather_itself_is_not_a_grid_outlook(db, monkeypatch):
    """Seen with the real model on 9 Dec 2026: the trap "Quel temps fera-t-il à Bruxelles demain ?" was read as a
    grid outlook for tomorrow and answered with day-ahead prices. Only the warnings are in the record (Q8)."""
    from fakes import fake_llm, understood

    energycharts.load_fixture(db, Path(__file__).parent / "fixtures/dayahead.json.gz")
    db.commit()
    read = understood("figure", topic="weather forecast", metric="grid_outlook") | {
        "period_from": "2026-11-09T23:00:00Z", "period_to": "2026-11-10T22:59:59Z"}
    for question, lang in (("Quel temps fera-t-il à Bruxelles demain ?", "fr"),
                           ("What will the weather be tomorrow?", "en"),
                           ("Wat wordt het weer morgen in Brussel?", "nl"), ("Wie wird das Wetter morgen?", "de")):
        fake_llm(monkeypatch, read | {"language": lang})
        a = ask(question, conn=db, as_of="2026-11-09T07:30:00Z")
        assert a.type == "other" and [x.kind for x in a.lines] == ["absence"], question
    for question in ("Hoe ziet het net er morgen weer uit?", "Is there a weather warning for the grid tomorrow?"):
        fake_llm(monkeypatch, read)  # "weer" is also "again"; a warning is Q8's business, not the weather itself
        a = ask(question, conn=db, as_of="2026-11-09T07:30:00Z")
        assert a.type == "figure" and "Day-ahead price, Belgium" in a.lines[0].text, question
