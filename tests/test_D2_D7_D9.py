import sys
import types
from datetime import UTC, datetime, timedelta

import pytest

from onrecord import collect


@pytest.fixture
def fake_feed(monkeypatch):
    """A new RSS-like source added only by a collector module and a sources.yaml entry."""
    mod = types.ModuleType("onrecord.collect.fakefeed")
    mod.collect = lambda conn, name, cfg: 3
    monkeypatch.setitem(sys.modules, "onrecord.collect.fakefeed", mod)
    entry = {"collector": "fakefeed", "kind": "rss", "cadence": "daily", "terms": "robots.txt allows /feed",
             "terms_checked": "2026-12-02"}
    monkeypatch.setitem(collect.sources(), "newfeed", entry)
    return entry


def test_D2_new_source_is_collected(db, fake_feed):
    assert collect.run(db, "newfeed") == 3
    assert db.execute("SELECT last_success FROM source WHERE name='newfeed'").fetchone()[0]
    assert "newfeed" not in collect.due(db)


def test_D9_every_source_has_a_note_and_none_without(db, fake_feed):
    assert all(collect.compliant(c) for c in collect.sources().values())
    del fake_feed["terms"]
    with pytest.raises(RuntimeError, match="D9"):
        collect.run(db, "newfeed")


def test_D7_cut_source_is_reported_stale(db, fake_feed, monkeypatch):
    collect.run(db, "newfeed")
    assert collect.stale(db, ["newfeed"]) == {}
    later = datetime.now(UTC) + timedelta(days=3)
    since = collect.stale(db, ["newfeed"], now=later)["newfeed"]
    assert since.startswith(datetime.now(UTC).strftime("%Y-%m-%d"))
    monkeypatch.setattr(sys.modules["onrecord.collect.fakefeed"], "collect", lambda *a: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        collect.run(db, "newfeed")
    assert db.execute("SELECT last_error FROM source WHERE name='newfeed'").fetchone()[0]
    assert db.execute("SELECT count(*) FROM journal WHERE kind='error'").fetchone()[0] == 1
