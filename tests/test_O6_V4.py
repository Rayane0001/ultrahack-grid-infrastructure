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


def test_purge_after_30_days(db):
    """§10: real questions and mail addresses go after 30 days; the fixed question set and subscribers stay."""
    old, recent = "2026-01-01T00:00:00Z", dbm.now()
    for at, origin in ((old, "live"), (old, "eval"), (recent, "live")):
        db.execute("INSERT INTO answer_log (at, question, origin) VALUES (?, 'q', ?)", (at, origin))
    db.executemany("INSERT INTO mail_in VALUES (?,?,?)", [("m1", "gone@x.be", old), ("m2", "active@x.be", recent)])
    db.executemany("INSERT INTO user (id, channel, cadence) VALUES (?, 'mail', ?)",
                   [("mail:gone@x.be", None), ("mail:active@x.be", None), ("mail:subscriber@x.be", "daily")])
    db.execute("INSERT INTO seen VALUES ('mail:gone@x.be', 'f_1')")
    dbm.log(db, "digest", "digest sent on mail", user="mail:gone@x.be")
    db.execute("UPDATE journal SET at = ?", (old,))
    worker.purge(db)
    assert [tuple(r) for r in db.execute("SELECT at, origin FROM answer_log ORDER BY id")] == [(old, "eval"),
                                                                                                (recent, "live")]
    assert [r[0] for r in db.execute("SELECT sender FROM mail_in")] == ["active@x.be"]
    assert {r[0] for r in db.execute("SELECT id FROM user")} == {"mail:active@x.be", "mail:subscriber@x.be"}
    assert not db.execute("SELECT 1 FROM seen").fetchone()
    assert db.execute("SELECT data FROM journal WHERE kind = 'digest'").fetchone()[0] == "{}"


def test_a_site_that_refuses_us_is_asked_again_a_cadence_later(db, monkeypatch):  # CREG 403, hourly since 7 Dec
    entry = {"collector": "fakefeed", "kind": "rss", "cadence": "daily", "terms": "ok", "terms_checked": "2026-12-07"}
    monkeypatch.setattr(collect, "sources", lambda: {"refused": entry, "down": entry})
    at = datetime.now(UTC) - timedelta(minutes=61)
    for name, error in (("refused", "HTTPStatusError(\"Client error '403 Forbidden'\")"), ("down", "ConnectError()")):
        db.execute("INSERT INTO source (name, cadence, last_success, last_error, last_error_at) VALUES (?, 'daily', ?, "
                   "?, ?)", (name, (at - timedelta(days=2)).isoformat(), error, at.isoformat()))
    assert collect.due(db) == ["down"]
    assert collect.due(db, datetime.now(UTC) + timedelta(days=1)) == ["refused", "down"]
