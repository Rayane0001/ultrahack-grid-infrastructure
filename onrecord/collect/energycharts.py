"""Day-ahead prices for Belgium and its neighbours from energy-charts.info, used until the ENTSO-E token works."""
import gzip
import json
import time
from datetime import UTC, date, datetime, timedelta

import httpx

from onrecord import db as dbm
from onrecord.collect import sources
from onrecord.collect.elia import UA

API = "https://api.energy-charts.info/price"
START = date(2024, 5, 22)
CREDIT = "energy-charts.info (Bundesnetzagentur | SMARD.de)"


def zones() -> dict[str, str]:
    """O8: a market is one line under `zones` of the energycharts entry in sources.yaml: {code: its bidding zone}."""
    return {z: v["bzn"] for z, v in sources()["energycharts"]["zones"].items()}


def name(zone: str, lang: str) -> str:
    return sources()["energycharts"]["zones"][zone][lang]


def table(conn) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS dayahead (zone TEXT NOT NULL, datetime TEXT NOT NULL, price REAL,"
                 " first_seen TEXT NOT NULL, visible_from TEXT NOT NULL, PRIMARY KEY (zone, datetime))")


def published(t: datetime) -> str:
    """Day-ahead auction results are public around 13:00 Belgian time (11:00 UTC) the day before delivery."""
    return (datetime.combine(t.date() - timedelta(days=1), datetime.min.time()) + timedelta(hours=11)
            ).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch(zone: str, start: date, end: date, client: httpx.Client) -> list[tuple[str, str, float]]:
    for wait in (5, 20, 60, None):  # the API rate-limits hard and drops connections: back off, then fail loudly
        try:
            r = client.get(API, params={"bzn": zones()[zone], "start": start.isoformat(), "end": end.isoformat()})
        except httpx.TransportError:
            if wait is None:
                raise
            time.sleep(wait)
            continue
        if r.status_code != 429 or wait is None:
            break
        time.sleep(int(r.headers.get("retry-after", wait)))
    r.raise_for_status()
    d = r.json()
    return [(zone, datetime.fromtimestamp(s, UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), p)
            for s, p in zip(d["unix_seconds"], d["price"], strict=True) if p is not None]


def store(conn, rows, live: bool) -> int:
    table(conn)
    now, before = dbm.now(), conn.total_changes
    conn.executemany("INSERT OR IGNORE INTO dayahead VALUES (?,?,?,?,?)",
                     [(z, t, p, now, now if live else published(datetime.fromisoformat(t[:10]))) for z, t, p in rows])
    conn.commit()
    return conn.total_changes - before


def collect(conn, name: str, cfg: dict) -> int:
    table(conn)
    last = conn.execute("SELECT max(datetime) FROM dayahead").fetchone()[0]
    start = date.fromisoformat(last[:10]) if last else START
    end, n = date.today() + timedelta(days=1), 0
    with httpx.Client(headers=UA, timeout=120) as client:
        while start <= end:  # one month per call keeps responses small
            stop = min(start + timedelta(days=30), end)
            live = last is not None and start >= date.today() - timedelta(days=2)  # a resumed backfill is history
            n += store(conn, [r for z in zones() for r in fetch(z, start, stop, client)], live=live)
            start = stop + timedelta(days=1)
    return n


def at(conn, t: str, as_of: str) -> dict[str, dict]:
    """Price per zone in force at quarter-hour t, as public at as_of (R11): {zone: {price, datetime, visible_from}}."""
    table(conn)
    out, lo = {}, (datetime.fromisoformat(t[:19]) - timedelta(hours=1)).isoformat() + "Z"
    for z in zones():
        r = conn.execute("SELECT * FROM dayahead WHERE zone = ? AND datetime > ? AND datetime <= ?"
                         " AND visible_from <= ? ORDER BY datetime DESC LIMIT 1", (z, lo, t, as_of)).fetchone()
        if r:
            out[z] = dict(r)
    return out


def load_fixture(conn, path) -> int:
    """tests/fixtures/dayahead.json.gz: [[zone, datetime, price], ...] recorded by scripts/record_fixtures.py."""
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return store(conn, json.load(f), live=False)
