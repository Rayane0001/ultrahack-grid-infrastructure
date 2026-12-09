"""One SQLite database (WAL, FTS5). The `fact` table is the contract every producer and question shares."""
import hashlib
import json
import os
import sqlite3
from datetime import UTC, datetime

SCHEMA = """
CREATE TABLE IF NOT EXISTS source (
  name TEXT PRIMARY KEY, kind TEXT, url TEXT, languages TEXT, cadence TEXT, terms TEXT, terms_checked TEXT,
  last_success TEXT, last_error TEXT, last_error_at TEXT);
CREATE TABLE IF NOT EXISTS doc (
  id TEXT PRIMARY KEY, source TEXT, url TEXT, title TEXT, language TEXT, published TEXT, first_seen TEXT,
  hash TEXT, text TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS doc_fts USING fts5(title, text, content='doc', content_rowid='rowid');
CREATE TRIGGER IF NOT EXISTS doc_ai AFTER INSERT ON doc BEGIN
  INSERT INTO doc_fts(rowid, title, text) VALUES (new.rowid, new.title, new.text); END;
CREATE TABLE IF NOT EXISTS fact (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK (kind IN ('measure','quote','change','step','news','prediction')),
  party_id TEXT, dossier_id TEXT, tags TEXT NOT NULL DEFAULT '[]', payload TEXT NOT NULL DEFAULT '{}',
  query TEXT, source_title TEXT NOT NULL, url TEXT NOT NULL, published TEXT NOT NULL, first_seen TEXT NOT NULL,
  visible_from TEXT NOT NULL, search TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS fact_visible ON fact(visible_from);
CREATE INDEX IF NOT EXISTS fact_party ON fact(party_id);
CREATE INDEX IF NOT EXISTS fact_dossier ON fact(dossier_id);
CREATE VIRTUAL TABLE IF NOT EXISTS fact_fts USING fts5(search, content='fact', content_rowid='rowid');
CREATE TRIGGER IF NOT EXISTS fact_ai AFTER INSERT ON fact BEGIN
  INSERT INTO fact_fts(rowid, search) VALUES (new.rowid, new.search); END;
CREATE TABLE IF NOT EXISTS party (id TEXT PRIMARY KEY, name TEXT NOT NULL, type TEXT, eic TEXT, press_url TEXT,
  feed_url TEXT);
CREATE TABLE IF NOT EXISTS party_alias (alias TEXT PRIMARY KEY, party_id TEXT NOT NULL REFERENCES party(id));
CREATE TABLE IF NOT EXISTS dossier (id TEXT PRIMARY KEY, title TEXT NOT NULL, products TEXT NOT NULL DEFAULT '[]',
  decision TEXT, authority TEXT, url TEXT);
CREATE TABLE IF NOT EXISTS story (id TEXT PRIMARY KEY, lead_fact_id TEXT NOT NULL, party_id TEXT, dossier_id TEXT,
  kind TEXT, first_published TEXT NOT NULL, repeats INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS event (
  id TEXT PRIMARY KEY, day TEXT NOT NULL, direction TEXT NOT NULL, at TEXT NOT NULL, imbalance REAL NOT NULL,
  price REAL, price_at TEXT, rank INTEGER, drivers TEXT NOT NULL, main_driver TEXT, unexplained REAL,
  visible_from TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS prediction (
  id TEXT PRIMARY KEY, party_id TEXT NOT NULL, topic TEXT NOT NULL, dossier_id TEXT, stance TEXT NOT NULL,
  supporting TEXT NOT NULL DEFAULT '[]', made_at TEXT NOT NULL, outcome TEXT, graded_at TEXT);
CREATE TABLE IF NOT EXISTS alert (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, at TEXT NOT NULL, notice_at TEXT, payload TEXT NOT NULL DEFAULT '{}',
  outcome TEXT);
CREATE TABLE IF NOT EXISTS user (
  id TEXT PRIMARY KEY, channel TEXT NOT NULL, profile TEXT, language TEXT, last_update TEXT, cadence TEXT,
  conversation TEXT, last_question TEXT);
CREATE TABLE IF NOT EXISTS seen (user_id TEXT NOT NULL, fact_id TEXT NOT NULL, PRIMARY KEY (user_id, fact_id));
CREATE TABLE IF NOT EXISTS answer_log (
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, question TEXT NOT NULL, profile TEXT, channel TEXT, type TEXT,
  facts TEXT, rejected TEXT, timings TEXT, tokens INTEGER, answer TEXT, rating TEXT, origin TEXT DEFAULT 'live');
CREATE TABLE IF NOT EXISTS journal (id INTEGER PRIMARY KEY, at TEXT NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL,
  data TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS eval_run (id INTEGER PRIMARY KEY, at TEXT NOT NULL, measures TEXT NOT NULL,
  failures TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS link_check (url TEXT PRIMARY KEY, checked_at TEXT NOT NULL, status INTEGER, ok INTEGER);
CREATE TABLE IF NOT EXISTS teams_sent (activity_id TEXT PRIMARY KEY, answer_id INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS mail_in (message_id TEXT PRIMARY KEY, sender TEXT NOT NULL, at TEXT);
CREATE TABLE IF NOT EXISTS review (answer_id INTEGER NOT NULL, line INTEGER NOT NULL, role TEXT NOT NULL,
  question TEXT NOT NULL, rating TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY (answer_id, line));
CREATE TABLE IF NOT EXISTS five (id INTEGER PRIMARY KEY, question INTEGER NOT NULL, passed INTEGER NOT NULL);
"""


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect(path: str | None = None) -> sqlite3.Connection:
    path = path or os.environ.get("ONRECORD_DB", "data/onrecord.db")
    if path != ":memory:":
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)
    return conn


def fact_id(*parts) -> str:
    return "f_" + hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:12]


def add_fact(conn, *, kind, source_title, url, published, visible_from, payload, key, query=None, party_id=None,
             dossier_id=None, tags=(), search="", first_seen=None) -> str:
    """Insert once: a re-run keeps the original first_seen (D1); only the query link is refreshed (a fixed link)."""
    fid = fact_id(kind, *key) if isinstance(key, tuple) else fact_id(kind, key)
    conn.execute("INSERT INTO fact (id, kind, party_id, dossier_id, tags, payload, query, source_title, url,"
                 " published, first_seen, visible_from, search) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)"
                 " ON CONFLICT (id) DO UPDATE SET query = excluded.query",
                 (fid, kind, party_id, dossier_id, json.dumps(sorted(tags)), json.dumps(payload), query,
                  source_title, url, published, first_seen or now(), visible_from, search))
    return fid


def visible(conn, as_of: str, where: str = "1", params=()) -> list[dict]:
    """Facts public at as_of (R11). Every question reads facts through here."""
    rows = conn.execute(f"SELECT * FROM fact WHERE visible_from <= ? AND ({where}) ORDER BY visible_from DESC",
                        (as_of, *params)).fetchall()
    return [fact_dict(r) for r in rows]


def fact_dict(row) -> dict:
    d = dict(row)
    d["tags"], d["payload"] = json.loads(d["tags"]), json.loads(d["payload"])
    return d


def log(conn, kind: str, text: str, **data) -> None:
    """Journal line (M7): what was collected, said, kept silent and why."""
    conn.execute("INSERT INTO journal (at, kind, text, data) VALUES (?,?,?,?)", (now(), kind, text, json.dumps(data)))
    conn.commit()
