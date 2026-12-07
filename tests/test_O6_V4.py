"""Worker: due sources collected then precomputed, a failing source retried an hour later, a late source notifies the
team once (O6), nightly backup (O6) and link check (V4)."""
import sys
import types
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from onrecord import collect, worker
from onrecord import db as dbm


@pytest.fixture
def feeds(monkeypatch):
    mod = types.ModuleType("onrecord.collect.fakefeed")
    mod.collect = lambda conn, name, cfg: 1 if name == "good" else 1 / 0
    monkeypatch.setitem(sys.modules, "onrecord.collect.fakefeed", mod)
    entry = {"collector": "fakefeed", "kind": "rss", "cadence": "hourly", "terms": "ok", "terms_checked": "2026-12-07"}
    monkeypatch.setattr(collect, "sources", lambda: {"good": entry, "bad": entry})
    monkeypatch.setattr(worker, "precompute", lambda conn: calls.append("precompute"))
    sent = []
    monkeypatch.setattr(worker, "notify", lambda subject, text: sent.append(subject))
    calls = []
    return calls, sent


def test_cycle_collects_precomputes_and_backs_off(db, feeds):
    calls, _ = feeds
    out = worker.cycle(db)
    assert out == {"collected": ["good"], "failed": ["bad"]} and calls == ["precompute"]
    assert db.execute("SELECT count(*) FROM journal WHERE kind = 'job'").fetchone()[0] == 1
    assert collect.due(db) == []
    assert collect.due(db, datetime.now(UTC) + timedelta(minutes=61)) == ["good", "bad"]


def test_late_source_notifies_once(db, feeds):
    _, sent = feeds
    worker.cycle(db)
    assert sent == ["On Record: bad is late"]  # never succeeded: late at once
    later = datetime.now(UTC) + timedelta(hours=4)
    assert worker.late(db, later) == ["good"] and worker.late(db, later) == []


def test_backup_keeps_the_last_three(db, tmp_path):
    for day in ("2026-12-01", "2026-12-02", "2026-12-03"):
        (tmp_path / f"onrecord-{day}.db").write_bytes(b"")
    path = worker.backup(db, str(tmp_path))
    assert path.exists() and len(list(tmp_path.glob("onrecord-*.db"))) == 3
    assert not (tmp_path / "onrecord-2026-12-01.db").exists()


def test_links_checked(db, monkeypatch):
    for i, url in enumerate(["https://ok.example/a", "https://dead.example/b"]):
        dbm.add_fact(db, kind="news", source_title="x", url=url, published="2026-12-01", visible_from="2026-12-01",
                     payload={}, key=i)
    monkeypatch.setattr(httpx.Client, "head", lambda self, url: httpx.Response(200 if "ok" in url else 404))
    assert worker.links(db, pause=0) == {"ok": 1, "total": 2}
    assert db.execute("SELECT ok FROM link_check WHERE url = 'https://dead.example/b'").fetchone()[0] == 0
