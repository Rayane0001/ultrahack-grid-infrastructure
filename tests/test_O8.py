"""O8: a market, a source and a topic are each added by one edit of one file; README "Add a source, a market, a
topic" names these tests."""
import gzip
import json
import re
from datetime import date
from pathlib import Path

import httpx
import pytest
import yaml

from onrecord import collect, tags
from onrecord.collect import energycharts
from onrecord.facts import news
from onrecord.questions import outlook
from tests.test_V6_D6 import fake_extract

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def edit(tmp_path, monkeypatch):
    """One edit of a yaml file of the repository, on a copy: edit(module, attribute, change)."""
    def apply(module, attr, change):
        data = yaml.safe_load(getattr(module, attr).read_text(encoding="utf-8"))
        change(data)
        (tmp_path / attr).write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
        monkeypatch.setattr(module, attr, tmp_path / attr)
        clear()
    def clear():
        for f in (collect.entries, collect.sources, tags.profiles):
            f.cache_clear()
    yield apply
    clear()


def test_a_market_is_one_line(db, edit):
    edit(collect, "SOURCES_FILE", lambda d: d["energycharts"]["zones"].update(
        AT={"bzn": "AT", "en": "Austria", "fr": "Autriche", "nl": "Oostenrijk", "de": "Österreich"}))
    recorded = json.loads(gzip.open(FIX / "energycharts_AT.json.gz").read())  # energy-charts, AT, 9-10 Nov 2026

    def api(r):
        assert r.url.params["bzn"] == "AT"
        return httpx.Response(200, json=recorded)
    client = httpx.Client(transport=httpx.MockTransport(api))
    rows = energycharts.fetch("AT", date(2026, 11, 9), date(2026, 11, 10), client)
    assert energycharts.store(db, rows, live=False) == 192
    line = outlook.prices(db, "AT", "en", "2026-11-09T00:00:00Z", "2026-11-11T00:00:00Z", "2026-11-12T00:00:00Z")
    assert line.line.text.startswith("Day-ahead price, Austria,") and "632.10 EUR/MWh" in line.line.text  # the extreme
    assert "bzn=AT" in line.line.source.url


def test_a_source_is_one_entry(db, edit, monkeypatch):
    edit(collect, "SOURCES_FILE", lambda d: d.update(press_new={
        "collector": "rss", "kind": "press", "outlet": "New Outlet", "title": "A new press feed",
        "url": "https://new.example/", "feed": "https://new.example/feed.xml", "languages": ["nl"], "cadence": "hourly",
        "terms": "Public RSS feed; robots.txt allows it.", "terms_checked": "2026-12-09"}))
    feed = gzip.open(FIX / "press/vrt.xml.gz").read()
    monkeypatch.setattr(httpx, "get", lambda url, **kw: httpx.Response(200, content=feed,
                                                                       request=httpx.Request("GET", url)))
    monkeypatch.setattr(news, "ENERGY", re.compile("."))
    fake_extract(monkeypatch, {})  # nothing relevant: the feed is read, its headlines judged, none kept
    assert "press_new" in collect.due(db)
    collect.run(db, "press_new")
    assert db.execute("SELECT last_success FROM source WHERE name = 'press_new'").fetchone()[0]
    assert db.execute("SELECT count(*) FROM press_seen").fetchone()[0] > 0


def test_a_topic_is_one_word(edit):
    assert "storage" not in tags.tag("Flexibility needs assessment")
    edit(tags, "PROFILES_FILE", lambda d: d["storage"]["topics"].append("flexibilit"))
    assert "storage" in tags.tag("Flexibility needs assessment") and "storage" in tags.tag("besoins en flexibilité")
