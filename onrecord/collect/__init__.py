"""Source registry (D2): a source = one entry in sources.yaml + one collector module with collect(conn, name, cfg)."""
import importlib
import json
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path

import yaml

from onrecord import db as dbm

SOURCES_FILE = Path(__file__).parent.parent / "sources.yaml"
EVERY = {"5min": timedelta(minutes=5), "hourly": timedelta(hours=1), "daily": timedelta(hours=24),
         "weekly": timedelta(days=7), "manual": None}
MAX_AGE = {"5min": timedelta(minutes=30), "hourly": timedelta(hours=3), "daily": timedelta(hours=36),
           "weekly": timedelta(days=9), "manual": None}  # beyond this, answers say "not up to date since" (D7)
RETRY = timedelta(hours=1)


@cache
def entries() -> dict:
    return yaml.safe_load(SOURCES_FILE.read_text(encoding="utf-8"))


@cache
def sources() -> dict:
    """The sources collected; an entry with `collected: false` is only listed on /sources with its reason (D17)."""
    return {k: v for k, v in entries().items() if v.get("collected", True)}


def not_collected() -> dict:
    return {k: v for k, v in entries().items() if not v.get("collected", True)}


def compliant(cfg: dict) -> bool:
    """D9: no compliance note, no collection."""
    return bool(cfg.get("terms")) and bool(cfg.get("terms_checked"))


def register(conn) -> None:
    for name, c in sources().items():
        conn.execute("INSERT INTO source (name, kind, url, languages, cadence, terms, terms_checked) VALUES "
                     "(?,?,?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET kind=excluded.kind, url=excluded.url, "
                     "languages=excluded.languages, cadence=excluded.cadence, terms=excluded.terms, "
                     "terms_checked=excluded.terms_checked",
                     (name, c.get("kind"), c.get("url"), json.dumps(c.get("languages", [])), c.get("cadence"),
                      c.get("terms"), str(c.get("terms_checked") or "")))
    conn.commit()


def run(conn, name: str) -> int:
    """Collect one source; record success or error. Returns the number of new items."""
    cfg = sources()[name]
    if not compliant(cfg):
        raise RuntimeError(f"source {name} has no compliance note (D9): not collected")
    register(conn)
    try:
        n = importlib.import_module(f"onrecord.collect.{cfg['collector']}").collect(conn, name, cfg)
    except Exception as e:
        conn.rollback()
        conn.execute("UPDATE source SET last_error=?, last_error_at=? WHERE name=?", (repr(e)[:500], dbm.now(), name))
        dbm.log(conn, "error", f"collection of {name} failed", source=name, error=repr(e)[:500])
        raise
    conn.execute("UPDATE source SET last_success=? WHERE name=?", (dbm.now(), name))
    dbm.log(conn, "collected", f"{name}: {n} new", source=name, new=n)
    return n


def due(conn, now: datetime | None = None) -> list[str]:
    """Sources whose cadence says they should be collected again."""
    now = now or datetime.now(UTC)
    rows = {r["name"]: r for r in conn.execute("SELECT name, last_success, last_error_at, last_error FROM source")}
    out = []
    for name, c in sources().items():
        every, r = EVERY[c["cadence"]], rows.get(name)
        ok, err, why = (r["last_success"], r["last_error_at"], r["last_error"] or "") if r else (None, None, "")
        if not every or not compliant(c):
            continue
        wait = every if "403" in why else min(every, RETRY)  # a site that refused us: asked again a cadence later
        if err and (not ok or err > ok) and now - datetime.fromisoformat(err) < wait:
            continue  # failed recently: retry after the cadence, at most an hour later, not every minute
        if not ok or now - datetime.fromisoformat(ok) >= every:
            out.append(name)
    return out


def stale(conn, names, now: datetime | None = None) -> dict[str, str]:
    """D7: sources not up to date, with the date of their last success ('never' if none)."""
    now = now or datetime.now(UTC)
    out = {}
    for name in names:
        age = MAX_AGE.get(sources().get(name, {}).get("cadence"))
        if age is None:
            continue
        r = conn.execute("SELECT last_success FROM source WHERE name=?", (name,)).fetchone()
        last = r and r["last_success"]
        if not last or now - datetime.fromisoformat(last) > age:
            out[name] = last or "never"
    return out
