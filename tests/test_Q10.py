"""Q10: the hourly report, "what changed in the last hour?": Q1 over the time since the previous report, per profile
and language, with the report's own list of what it showed, so an item is new once. A report to read, never pushed."""
from pathlib import Path

from onrecord import db as dbm
from onrecord import tags
from onrecord.ask import ask
from onrecord.collect import meteoalarm
from onrecord.surfaces import report

FIX = Path(__file__).parent / "fixtures/meteoalarm"
CHECKED = "checked: registers, CREG and ACER files, Elia Open Data, press, weather warnings."


def add(db, key, payload, text, dataset, at):
    kind = "measure" if payload["template"] == "outage" else "change"
    dbm.add_fact(db, kind=kind, key=key, payload=payload, source_title="test", url=f"https://x/{key}", published=at,
                 visible_from=at, tags=tags.tag(text, dataset), search=text)
    db.commit()


def outage(db, key, unit, at):
    add(db, key, {"template": "outage", "unit": unit, "lost_mw": 400, "start": at, "notice": at}, "forced outage",
        "ods202", at)


def texts(db, profile="storage"):
    return [x.text for x in report.latest(db, profile).lines]


def test_two_reports_in_a_row_never_share_an_item(db):
    outage(db, "o1", "DOEL 4", "2026-11-10T07:30:00Z")
    add(db, "u1", {"template": "change", "change": "new_unit", "name": "Harelbeke BESS", "mw": 60, "fuel": "Storage",
                   "day": "2026-11-10"}, "new unit", "ods179", "2026-11-10T07:40:00Z")
    assert report.latest(db, "storage") is None  # no report yet
    assert report.hourly(db, "2026-11-10T08:00:00Z") == 5  # 4 profiles and no profile
    first = texts(db)
    assert len(first) == 2 and "Harelbeke BESS" in first[0] and "DOEL 4" in first[1]
    assert not [x for x in texts(db, "clients") if "DOEL 4" in x]
    assert report.hourly(db, "2026-11-10T08:20:00Z") == 0  # one report an hour
    outage(db, "o2", "TIHANGE 1", "2026-11-10T08:20:00Z")
    report.hourly(db, "2026-11-10T09:00:00Z")
    second = texts(db)
    assert len(second) == 1 and "TIHANGE 1" in second[0] and not set(first) & set(second)
    # an empty hour says so, with the time of the previous report and what was checked
    report.hourly(db, "2026-11-10T10:00:00Z")
    assert texts(db) == [f"Nothing new since 10 November 2026, 10:00 (Belgian time); {CHECKED}"]
    # reports stay out of the real questions of the scoreboard, and only the last two days are kept
    assert db.execute("SELECT count(*) FROM answer_log WHERE origin = 'live'").fetchone()[0] == 0
    report.hourly(db, "2026-11-13T10:00:00Z")
    oldest = db.execute("SELECT min(json_extract(answer, '$.as_of')) FROM answer_log").fetchone()[0]
    assert oldest == "2026-11-13T10:00:00Z"
    hour = {"period_from": "2026-11-10T09:00:00Z", "period_to": "2026-11-10T10:00:00Z"}  # the ask box, in Dutch
    nl = ask("Wat is er het laatste uur veranderd?", conn=db, qtype="Q1", given=hour, as_of="2026-11-10T10:00:00Z",
             language="nl", profile="storage").lines
    assert nl[0].text.startswith("Niets nieuws sinds 10 november 2026, 10:00 (Belgische tijd);")


def test_a_new_warning_is_reported_once(db):
    for c, at in (("de", "2026-12-09T16:58:00Z"), ("de", "2026-12-09T17:58:00Z")):  # the same feed read an hour apart
        meteoalarm.load_fixture(db, f"meteoalarm_{c}", FIX / f"{c}.xml.gz", at)
        report.hourly(db, at[:14] + "59:00Z")
        lines = texts(db, "reserves")
        if at.startswith("2026-12-09T16"):
            assert lines[0].startswith("Germany: red weather warning in force in 3 areas.") and len(lines) == 2
            assert report.latest(db, "reserves").notice == meteoalarm.DISCLAIMER
            assert texts(db, "clients")[0].startswith("Nothing new since")  # client relations follows Belgium
        else:
            assert lines == [f"Nothing new since 9 December 2026, 17:59 (Belgian time); {CHECKED}"]


def test_asked_in_the_ask_box_the_last_hour_keeps_the_last_update(db):
    outage(db, "o1", "DOEL 4", "2026-11-10T07:30:00Z")
    outage(db, "o2", "TIHANGE 1", "2026-11-10T09:40:00Z")
    db.execute("INSERT INTO user (id, channel, profile, last_update) VALUES ('web:a', 'web', 'storage', "
               "'2026-11-09T08:00:00Z')")
    db.commit()
    hour = {"period_from": "2026-11-10T09:00:00Z", "period_to": "2026-11-10T10:00:00Z"}
    a = ask("What changed in the last hour?", conn=db, user="web:a", qtype="Q1", given=hour,
            as_of="2026-11-10T10:00:00Z")
    assert len(a.lines) == 1 and "TIHANGE 1" in a.lines[0].text  # only the hour asked
    assert db.execute("SELECT last_update FROM user WHERE id = 'web:a'").fetchone()[0] == "2026-11-09T08:00:00Z"
    week = ask("What is new for me?", conn=db, user="web:a", qtype="Q1", as_of="2026-11-10T10:05:00Z")
    assert [x.kind for x in week.lines] == ["fact", "absence", "absence"]  # no next step, no press: said
    assert "DOEL 4" in week.lines[0].text  # the older item is still new; the other was shown


def test_the_hours_written_in_the_question_are_read_by_code(db, monkeypatch):
    """Seen with the real model on 9 Dec 2026: "What changed in the last hour?" came back as a grid forecast over
    15:05 to 16:05 UTC (an hour too early), which routing then sent to the price events of that hour."""
    from fakes import fake_handler, fake_llm, understood

    from onrecord.questions import when

    outage(db, "o1", "DOEL 4", "2026-11-10T07:30:00Z")
    outage(db, "o2", "TIHANGE 1", "2026-11-10T09:40:00Z")
    read = understood("figure", topic="grid status", metric="grid_outlook") | {
        "period_from": "2026-11-10T08:00:00Z", "period_to": "2026-11-10T09:00:00Z"}
    for question, lang, hours in (("What changed in the last hour?", "en", 1),
                                  ("Quoi de neuf depuis une heure ?", "fr", 1),
                                  ("Wat is er de laatste 3 uur veranderd?", "nl", 3),
                                  ("Was hat sich in der letzten Stunde geändert?", "de", 1)):
        fake_llm(monkeypatch, read | {"language": lang})
        a = ask(question, conn=db, profile="storage", as_of="2026-11-10T10:00:00Z")
        units = [u for u in ("DOEL 4", "TIHANGE 1") if any(u in x.text for x in a.lines)]
        assert a.type == "Q1" and units == (["TIHANGE 1"] if hours == 1 else ["DOEL 4", "TIHANGE 1"]), question
    # a price question keeps its type, only its hours are read by code; hours ahead are not hours back
    asked = []
    fake_handler(monkeypatch, db, n=2, seen=asked)
    fake_llm(monkeypatch, read | {"type": "Q2", "metric": None})
    assert ask("Why did the price spike in the last hour?", conn=db, as_of="2026-11-10T10:00:00Z").type == "Q2"
    assert asked[-1]["period_from"] == "2026-11-10T09:00:00Z" and asked[-1]["period_to"] == "2026-11-10T10:00:00Z"
    assert when.hours_back("What is coming in the next 3 hours?", "2026-11-10T10:00:00Z") is None
    assert when.hours_back("What happened in the past 48 hours?", "2026-11-10T10:00:00Z")[0] == "2026-11-09T10:00:00Z"
