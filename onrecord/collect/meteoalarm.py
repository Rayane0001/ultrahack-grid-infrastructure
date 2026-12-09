"""Weather warnings of the national services (D13), read from the Meteoalarm Atom feeds: one source per country.

Their terms (sources.yaml): the feed's own title is stored and shown unchanged, with the service's name, the time of
issue and a link to meteoalarm.org, and a warning counts as current only from a reading less than 10 minutes old.
The feed lists what is active now and drops what is cancelled, so history is what we store: `first_seen`, and
`last_seen`, the last reading that still listed it. Green entries say "no warning" and are not stored."""
import gzip
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

import httpx

from onrecord import db as dbm
from onrecord.collect.elia import UA
from onrecord.collect.rss import _when

ATOM, CAP = "{http://www.w3.org/2005/Atom}", "{urn:oasis:names:tc:emergency:cap:1.2}"
LEVELS = ("Yellow", "Orange", "Red")  # rising
TITLE = re.compile(r"(Green|Yellow|Orange|Red) (.+?) Warning issued for .+")
FRESH = timedelta(minutes=10)
# their terms: every redistributor publishes this sentence, unchanged (shown with any answer that holds a warning)
DISCLAIMER = ("Time delays between this website and the www.meteoalarm.org website are possible. For the most "
              "up-to-date awareness information as published by the participating National Meteorological and "
              "Hydrological Services, please refer to www.meteoalarm.org.")
COLUMNS = ("id", "source", "country", "level", "type", "area", "event", "title", "sent", "onset", "expires", "url",
           "cap_url", "first_seen", "last_seen")


def table(conn) -> None:
    conn.execute(f"CREATE TABLE IF NOT EXISTS warning ({', '.join(f'{c} TEXT NOT NULL' for c in COLUMNS)}, "
                 "PRIMARY KEY (id))")
    conn.execute("CREATE INDEX IF NOT EXISTS warning_source ON warning(source, expires)")
    conn.execute("CREATE TABLE IF NOT EXISTS warning_read (source TEXT NOT NULL, at TEXT NOT NULL, "
                 "listed INTEGER NOT NULL, PRIMARY KEY (source, at))")  # every reading, also one that lists nothing


def parse(xml: bytes) -> list[dict]:
    """One row per warning and area above green. An entry it cannot read fails the whole reading, loudly."""
    out = []
    for e in ET.fromstring(xml).iter(f"{ATOM}entry"):
        title, links = (e.findtext(f"{ATOM}title") or "").strip(), e.findall(f"{ATOM}link")
        row = {"id": e.findtext(f"{ATOM}id"), "area": e.findtext(f"{CAP}areaDesc"), "event": e.findtext(f"{CAP}event"),
               "title": title, **{k: e.findtext(f"{CAP}{k}") for k in ("sent", "onset", "expires")},
               "url": next((x.get("href") for x in links if x.get("title") and not x.get("rel")), None),
               "cap_url": next((x.get("href") for x in links if x.get("type") == "application/cap+xml"), None)}
        m = TITLE.fullmatch(title)
        if not m or not all(row.values()):
            raise ValueError(f"meteoalarm: entry without a known level, id, area, dates or links: {title!r}")
        if m[1] != "Green":
            out.append({**row, "level": m[1], "type": m[2], **{k: _when(row[k]) for k in ("sent", "onset", "expires")}})
    return out


def store(conn, name: str, cfg: dict, rows: list[dict], now: str | None = None) -> int:
    """Insert what is new, move `last_seen` of what is still listed, record the reading. Returns the rows added."""
    table(conn)
    now = now or dbm.now()
    count = "SELECT count(*) FROM warning WHERE source = ?"
    before = conn.execute(count, (name,)).fetchone()[0]
    conn.executemany(f"INSERT INTO warning ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))}) "
                     "ON CONFLICT (id) DO UPDATE SET last_seen = excluded.last_seen",
                     [tuple({**r, "source": name, "country": cfg["country"], "first_seen": now, "last_seen": now}[c]
                            for c in COLUMNS) for r in rows])
    conn.execute("INSERT OR REPLACE INTO warning_read VALUES (?,?,?)", (name, now, len(rows)))
    conn.commit()
    return conn.execute(count, (name,)).fetchone()[0] - before


def collect(conn, name: str, cfg: dict) -> int:
    r = httpx.get(cfg["feed"], headers=UA, timeout=60, follow_redirects=True)
    r.raise_for_status()
    return store(conn, name, cfg, parse(r.content))


def current(conn, as_of: str) -> tuple[list[dict], dict[str, str], dict[str, str]]:
    """Warnings in force at as_of, by the last reading of each feed at that instant: (rows, {source: reading time},
    {source not read in the 10 minutes before as_of: its last reading or 'never'}). A stale feed gives no row."""
    from onrecord.collect import sources

    table(conn)
    rows, read, stale = [], {}, {}
    for name, cfg in sources().items():
        if cfg["collector"] != "meteoalarm":
            continue
        at = conn.execute("SELECT max(at) FROM warning_read WHERE source = ? AND at <= ?", (name, as_of)).fetchone()[0]
        if not at or _t(as_of) - _t(at) > FRESH:
            stale[name] = at or "never"
            continue
        read[name] = at
        rows += [dict(r) for r in conn.execute(
            "SELECT * FROM warning WHERE source = ? AND first_seen <= ? AND last_seen >= ? AND onset <= ? AND "
            "expires > ? ORDER BY expires, id", (name, as_of, at, as_of, as_of))]
    return rows, read, stale


def _t(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def load_fixture(conn, name: str, path, now: str) -> int:
    """tests/fixtures/meteoalarm/<country>.xml.gz: a feed as recorded, read at `now`."""
    from onrecord.collect import sources

    with gzip.open(path) as f:
        return store(conn, name, sources()[name], parse(f.read()), now)
