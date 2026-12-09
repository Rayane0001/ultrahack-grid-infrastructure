"""D16: GDELT press history back 13 weeks, week by week, resumable; stored as history, never new; one story once."""
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import httpx
from test_V6_D6 import fake_extract

from onrecord.collect import gdelt, sources
from onrecord.facts import news, parties
from onrecord.questions import q1

CENTRICA = "p_centrica"  # a BSP: its storage news is rare for the storage profile
NOW = datetime(2026, 11, 18, 9, tzinfo=UTC)  # a Wednesday: the week of 9 November is the last whole one
# GDELT's artlist format (not a recording: on 9 Dec GDELT answered 429 to this laptop and to the VM), newest first
RECORDED = {"articles": [
    {"url": f"https://{d}/zelzate", "title": t, "seendate": s, "domain": d, "language": lang}
    for d, t, s, lang in [("www.grenzecho.net", "Centrica eröffnet Batteriespeicher in Zelzate", "20261111T090000Z",
                           "German"),
                          ("www.lalibre.be", "Centrica ouvre un parc de batteries à Zelzate", "20261110T063000Z",
                           "French"),
                          ("www.vrt.be", "Centrica opent batterijpark in Zelzate", "20261109T194000Z", "Dutch")]]}


def gdelt_mock(asked):
    """Three articles for the week of 9 November, none for every other week."""
    def reply(r):
        p = {k: v[0] for k, v in parse_qs(urlparse(str(r.url)).query).items()}
        asked.append((p["query"], p["startdatetime"]))
        return httpx.Response(200, json=RECORDED if p["startdatetime"] == "20261109000000" else {})
    return httpx.Client(transport=httpx.MockTransport(reply))


def backfill(db, monkeypatch, asked, **cfg):
    monkeypatch.setattr(gdelt, "SPACING", 0)
    return gdelt.history(db, "gdelt_history", {**sources()["gdelt_history"], **cfg}, now=NOW,
                         client=gdelt_mock(asked))


def test_windows_resume_and_are_never_asked_twice(db, monkeypatch):
    parties.build(db)
    fake_extract(monkeypatch, {})  # every headline irrelevant: only the asking is judged here
    asked, cfg = [], {"weeks": 2, "per_run": 7}
    total = 2 * len(gdelt.queries(sources()["gdelt_history"]))
    while len(asked) < total:
        before = len(asked)
        backfill(db, monkeypatch, asked, **cfg)
        assert 0 < len(asked) - before <= 7  # a run is bounded: the worker is never held for long
    backfill(db, monkeypatch, asked, **cfg)
    assert len(asked) == len(set(asked)) == total  # resumed where it stopped, each window once
    assert {s for _, s in asked} == {"20261102000000", "20261109000000"}  # whole weeks, Monday 00:00 UTC


def test_backfilled_press_is_one_story_and_never_new(db, monkeypatch):
    parties.build(db)
    titles = [a["title"] for a in RECORDED["articles"]]
    lead = titles[-1]  # GDELT lists the newest first: the earliest publication leads
    fake_extract(monkeypatch, {t: ([CENTRICA], "new asset", None if t == lead else lead) for t in titles})
    assert backfill(db, monkeypatch, [], weeks=1, per_run=99) == len(titles) >= 3
    outlets = {r[0] for r in db.execute("SELECT source_title FROM fact WHERE kind = 'news'")}
    assert len(outlets) >= 3 and db.execute("SELECT count(*), max(repeats) FROM story").fetchone()[:] == (
        1, len(titles) - 1)  # three outlets or more, one story
    live = {"title": "Batterijpark Centrica in Zelzate draait", "url": "https://press.example/zelzate",
            "outlet": "De Tijd",
            "published": "2026-11-14T10:00:00Z", "language": "nl"}
    fake_extract(monkeypatch, {live["title"]: ([CENTRICA], "new asset", lead)})
    assert news.store(db, [live], source="press_vrt", live=True) == 1
    assert db.execute("SELECT count(*) FROM story").fetchone()[0] == 1  # the live item joined the story
    db.commit()
    for profile in (None, "storage"):  # unfiltered, and the profile it is rare for; a digest is this Q1, sent
        found = q1.search(db, {"language": "en", "user": "web:new"}, "2026-11-15T12:00:00Z", profile)
        assert not [i for i in found.items if i.facts[0]["kind"] == "news"]
