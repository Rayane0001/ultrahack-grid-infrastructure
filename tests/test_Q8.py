"""Q8: "is anything critical right now?" Weather warnings in force (D13), forced outages of 300 MW or more still
running (P2's rate), the spike risk (P1); what is not in force is said with what was read and when. Three lines at
most, the rest in the brief. Expected values are read from the recorded feeds (9 Dec 2026, 16:58 UTC) and from
ods202 (Tihange 3, 9 Nov 2026)."""
import gzip
from pathlib import Path

from onrecord import collect
from onrecord.ask import ask
from onrecord.collect import meteoalarm
from onrecord.questions import outlook
from onrecord.render import LANGS
from onrecord.verify import check_line

FIX = Path(__file__).parent / "fixtures/meteoalarm"
READ, NOW = "2026-12-09T16:58:00Z", "2026-12-09T17:00:00Z"
COUNTRIES = ("be", "nl", "fr", "de", "lu")
ALL = "Belgium, the Netherlands, France, Germany, Luxembourg"
RED = "Red Snow-ice Warning issued for Germany - Kreis Berchtesgadener Land"
MODEL = {"cutoff": 0.5, "threshold": 286.0, "precision": 0.84, "baseline": 0.71, "alerts": 1631,
         "test_from": "2026-01-01", "test_to": "2026-12-06", "ranks": [i / 100 for i in range(101)]}


def feeds(conn, now=READ):
    for c in COUNTRIES:
        meteoalarm.load_fixture(conn, f"meteoalarm_{c}", FIX / f"{c}.xml.gz", now)


def scores(conn, *rows):
    conn.execute("CREATE TABLE IF NOT EXISTS spike_score (at TEXT PRIMARY KEY, risk REAL NOT NULL, scored_at TEXT)")
    conn.executemany("INSERT INTO spike_score VALUES (?,?,?)", rows)
    conn.commit()


def critical(conn, as_of=NOW, lang="en", **kw):
    return ask("Is anything critical right now?", conn=conn, qtype="figure", given={"metric": "critical_now"},
               as_of=as_of, language=lang, **kw)


def test_warning_in_force_with_the_services_own_title(db):
    feeds(db)
    a = critical(db)
    red, no_outage, no_spike = a.lines  # three lines: the highest warning, then what is not in force
    assert red.kind == "fact" and red.text == (
        f'Germany: red weather warning in force in 3 areas. Most recent: "{RED}", issued 9 December 2026, 00:07 '
        "(Belgian time), valid until 11 December 2026, 18:00 (Belgian time). Feed read at 17:58. No history yet: "
        "warnings collected since 9 December 2026.")
    src = red.source  # their terms: the national service named, the time of issue, a link to meteoalarm.org
    assert src.title == "Deutscher Wetterdienst (DWD), via EUMETNET – MeteoAlarm"
    assert src.published == "2026-12-08T23:07:00Z" and src.stale_since is None
    assert src.url == "https://meteoalarm.org?geocode=EMMA_ID:DE183" and red.query.endswith("legacy-atom-germany")
    assert red.why == ("aFRR/mFRR reserves (BSP) profile: weather warning at orange or higher in BE, NL, FR, DE, LU "
                       "(Wind, Thunderstorm, Snow-ice, Low-temperature, High-temperature)")
    assert a.notice == meteoalarm.DISCLAIMER and "www.meteoalarm.org" in a.notice
    assert no_outage.kind == no_spike.kind == "absence"
    assert no_outage.text == ("Forced outages: Elia's notices (ods202) have not been collected here, so nothing is "
                              "shown.")
    assert no_spike.text.startswith("No spike risk scored yet")
    # the other warnings at the profile's level wait in the brief; lower levels and other types are logged as silent
    assert a.brief_available
    brief = [x.text for x in critical(db, brief=True).lines if x.kind == "fact"]
    assert len(brief) == 2 and brief[1].startswith("Germany: orange weather warning in force in 25 areas. Most "
                                                   'recent: "Orange Snow-ice Warning issued for Germany - Kreis ')
    silent = db.execute("SELECT text FROM journal WHERE kind = 'silent' ORDER BY id DESC").fetchone()[0]
    assert silent == ("critical now: kept silent 379 warnings in force below the rule of profile none (unfiltered): "
                      "level or type not followed")


def test_a_profile_changes_what_is_shown(db):
    feeds(db, "2026-12-09T08:00:00Z")  # as if read that morning: two yellow warnings were running in Belgium
    [line] = critical(db, as_of="2026-12-09T08:05:00Z", profile="clients").lines  # follows Belgium, orange or higher
    assert line.kind == "absence" and line.text == (
        "No weather warning at orange or higher in force for Belgium (feeds read at 09:00; 2 warnings in force at "
        "a lower level or of another type are not shown). See www.meteoalarm.org.")
    assert line.source.url == "https://www.meteoalarm.org/" and line.source.published == "2026-12-09T08:00:00Z"
    silent = [r[0] for r in db.execute("SELECT text FROM journal WHERE kind = 'silent'")]
    assert "critical now: outages, spike risk not shown: profile clients has no rule for them" in silent


def test_a_feed_read_more_than_ten_minutes_ago_shows_no_warning(db):
    feeds(db)
    a = critical(db, as_of="2026-12-09T17:20:00Z")
    assert not [x for x in a.lines if x.kind == "fact"] and a.notice is None
    assert a.lines[0].text == (f"Weather warnings for {ALL} are not up to date: feeds last read 9 December 2026, "
                               "17:58 (Belgian time). Nothing is shown as current; see www.meteoalarm.org.")
    never = critical(db, as_of="2026-12-09T08:00:00Z")  # before the first reading
    assert never.lines[0].text == (f"Weather warnings for {ALL} were never read here. Nothing is shown; see "
                                   "www.meteoalarm.org.")


def test_a_quiet_instant_says_what_was_checked_and_when(db):
    empty = meteoalarm.parse(gzip.decompress((FIX / "lu.xml.gz").read_bytes()))
    for c in COUNTRIES:
        meteoalarm.store(db, f"meteoalarm_{c}", collect.sources()[f"meteoalarm_{c}"], empty, READ)
    a = critical(db)
    assert [x.kind for x in a.lines] == ["absence"] * 3 and not a.brief_available
    assert a.lines[0].text == (f"No weather warning at orange or higher in force for {ALL} (feeds read at 17:58; 0 "
                               "warnings in force at a lower level or of another type are not shown). See "
                               "www.meteoalarm.org.")
    assert a.lines[0].source.published == READ


def test_running_outage_with_its_measured_rate(elia_db):
    a = critical(elia_db, as_of="2026-11-09T19:00:00Z")
    [out] = [x for x in a.lines if x.kind == "fact"]
    assert out.text == (
        "TIHANGE 3: forced outage running since 9 November 2026, 18:54 (Belgian time), 1,030 MW unavailable, planned "
        "end 9 November 2026, 23:59 (Belgian time); notice of 9 November 2026, 18:56 (Belgian time). In the 90 "
        "minutes after such a notice a top-1% imbalance price followed in 11% of cases, against 4% at any time "
        "(87 notices since 22 May 2024).")
    assert out.why == "aFRR/mFRR reserves (BSP) profile: forced outage of 300 MW or more"
    assert "623d5e81-6030-4615-8bd9-7c9a3aa03b41" in out.query and out.source.published == "2026-11-09T17:56:16Z"
    # a later version of the notice moves the planned end; once over, the outage is no longer "now"
    later = critical(elia_db, as_of="2026-11-09T21:30:00Z")
    assert "planned end 10 November 2026, 16:00 (Belgian time); notice of 9 November 2026, 18:56" in later.lines[0].text
    after = [x.text for x in critical(elia_db, as_of="2026-11-11T12:00:00Z").lines]
    assert not [x for x in after if "TIHANGE 3" in x]
    # a profile without an outage rule does not get it
    assert not [x for x in critical(elia_db, as_of="2026-11-09T19:00:00Z", profile="clients").lines if x.kind == "fact"]


def test_an_alert_level_spike_risk_comes_first_as_a_prediction(db, monkeypatch):
    from onrecord.facts import alerts

    feeds(db)
    monkeypatch.setattr(alerts, "model", lambda: MODEL)
    scores(db, ("2026-12-09T16:45:00Z", 0.205, "2026-12-09T16:47:00Z"))
    low = critical(db)
    assert [x.kind for x in low.lines] == ["fact", "absence", "absence"]
    assert low.lines[-1].text == ("No spike alert: the latest risk score, for the quarter-hour of 9 December 2026, "
                                  "17:45 (Belgian time), is at level 20 on a scale from zero (the calmest "
                                  "quarter-hours of the test) to one hundred (the riskiest); our model alerts from "
                                  "level 95.")
    assert low.lines[-1].source.url.endswith("/scoreboard")
    scores(db, ("2026-12-09T17:00:00Z", 0.97, "2026-12-09T16:59:00Z"))
    high = critical(db)
    assert [x.kind for x in high.lines] == ["prediction", "fact", "absence"]
    spike = high.lines[0]
    assert spike.text.startswith("Price spike risk for the 90 minutes from 9 December 2026, 18:00 (Belgian time): ")
    assert "84% of its alerts were followed by an imbalance price above 286.00 EUR/MWh, against 71%" in spike.text
    assert spike.text.endswith("Score computed 9 December 2026, 17:59 (Belgian time); no day-ahead forecast of Elia "
                               "was stored for that quarter-hour for: Total load, Wind power, Solar power.")
    assert spike.why == "aFRR/mFRR reserves (BSP) profile: follows extreme imbalance prices"
    assert high.notice == meteoalarm.DISCLAIMER
    past = critical(db, as_of="2026-12-09T18:30:00Z")  # the score's 90 minutes are over: it says nothing about now
    assert not [x for x in past.lines if x.kind == "prediction"]
    assert past.lines[-1].text == ("Spike risk: the latest score is for the quarter-hour of 9 December 2026, 18:00 "
                                   "(Belgian time), too old to say anything about now; nothing more recent was "
                                   "scored here.")


def test_same_facts_in_the_four_languages(db):
    feeds(db)
    answers = {lang: critical(db, lang=lang) for lang in LANGS}
    for a in answers.values():
        assert [x.kind for x in a.lines] == ["fact", "absence", "absence"] and a.receipt.lines_rejected == 0
        assert RED in a.lines[0].text and a.lines[0].source == answers["en"].lines[0].source  # the title, unchanged
        assert a.notice == meteoalarm.DISCLAIMER
    assert answers["fr"].lines[0].text.startswith("Allemagne : avertissement météo rouge en vigueur dans 3 zones.")
    assert answers["nl"].lines[0].text.startswith("Duitsland: weerwaarschuwing code rood van kracht in 3 gebieden.")
    assert answers["de"].lines[0].text.startswith("Deutschland: Wetterwarnung Stufe Rot in Kraft in 3 Gebieten.")


def test_every_line_kind_loses_a_figure_code_did_not_write(db, elia_db, monkeypatch):  # V2 on the new lines
    from onrecord.facts import alerts

    monkeypatch.setattr(alerts, "model", lambda: MODEL)
    feeds(db)
    scores(db, ("2026-12-09T17:00:00Z", 0.97, "2026-12-09T16:59:00Z"))
    seen = set()
    for conn, at in ((db, NOW), (db, "2026-12-09T17:20:00Z"), (elia_db, "2026-11-09T19:00:00Z")):
        for lang in LANGS:
            c = outlook.critical(conn, {"language": lang}, at, None)
            for it in c.items + c.extra:
                seen.add(it.line.kind)
                assert check_line(it.line.text, kind=it.line.kind, allowed=it.allowed) == [], it.line.text
                assert check_line(it.line.text + " Prices will rise by 600%.", kind=it.line.kind,
                                  allowed=it.allowed) == ["figure without origin: 600"]
    assert seen == {"fact", "prediction", "absence"}


def test_now_is_not_a_period_already_over(db, monkeypatch):  # the model may give "right now" as the period's end
    from tests.fakes import fake_llm, understood

    feeds(db)
    fake_llm(monkeypatch, {**understood("figure", metric="critical_now"), "period_from": NOW, "period_to": NOW})
    a = ask("Any storm warning right now?", conn=db, as_of=NOW)
    assert a.type == "figure" and RED in a.lines[0].text
