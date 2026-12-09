"""GDELT DOC API (no key): press search across outlets, for parties without a feed and on-demand collection (D8).

At most one query per 5 s; it may return nothing, so it is never the only source of an answer.
"""
import threading
import time
from datetime import UTC, datetime, timedelta

import httpx

from onrecord import db as dbm
from onrecord.collect.elia import UA
from onrecord.facts import news, parties

API = "https://api.gdeltproject.org/api/v2/doc/doc"
LANGS = {"english": "en", "french": "fr", "dutch": "nl", "german": "de"}
SPACING = 5.5
MAX = 250  # GDELT's cap per query
_lock, _last = threading.Lock(), [0.0]


def search(query: str, timespan: str = "3months", client: httpx.Client | None = None,
           patient: bool = True, window: tuple[datetime, datetime] | None = None) -> list[dict]:
    span = {"startdatetime": window[0].strftime("%Y%m%d%H%M%S"), "enddatetime": window[1].strftime("%Y%m%d%H%M%S"),
            "maxrecords": MAX} if window else {"timespan": timespan, "maxrecords": 75}
    params = {"query": query, "mode": "artlist", "format": "json", "sort": "datedesc", **span}
    with _lock:  # one query per 5 s, process-wide
        for wait in (30, 120, None) if patient else (None,):  # GDELT answers 429 after a burst: back off, fail loudly
            time.sleep(max(0.0, _last[0] + SPACING - time.monotonic()))
            r = (client or httpx).get(API, params=params, headers=UA, timeout=60)
            _last[0] = time.monotonic()
            if r.status_code != 429 or wait is None:
                break
            time.sleep(wait)
    r.raise_for_status()
    if not r.headers.get("content-type", "").startswith("application/json"):
        raise RuntimeError(f"GDELT refused the query: {r.text[:200]}")
    return [{"title": " ".join(a["title"].split()), "url": a["url"], "outlet": a["domain"],
             "language": LANGS[a["language"].lower()],
             "published": datetime.strptime(a["seendate"], "%Y%m%dT%H%M%SZ").strftime("%Y-%m-%dT%H:%M:%SZ")}
            for a in r.json().get("articles", []) if a.get("language", "").lower() in LANGS]


def collect(conn, name: str, cfg: dict) -> int:
    if "weeks" in cfg:
        return history(conn, name, cfg)
    first = not conn.execute("SELECT 1 FROM fact WHERE kind='news' AND json_extract(payload, '$.source') = ? LIMIT 1",
                             (name,)).fetchone()
    items = [a for q in cfg["queries"] for a in search(q, "3months" if first else "2days")]
    return news.store(conn, items, source=name, live=not first)


def queries(cfg: dict) -> list[str]:
    """The seed parties, BSPs first, a few names per query (GDELT refuses words under 4 letters), then the topics."""
    seed = sorted(parties.seed().items(), key=lambda p: p[1]["type"] != "BSP")
    names = [f'"{n}"' if " " in n or "-" in n else n for name, p in seed for n in [name, *p.get("aliases", [])]
             if len(n) >= 4]
    groups = [names[k:k + cfg["names_per_query"]] for k in range(0, len(names), cfg["names_per_query"])]
    return [f"({' OR '.join(g)}) {cfg['filter']}" for g in groups] + [f"{t} {cfg['filter']}" for t in cfg["topics"]]


def windows(weeks: int, now: datetime) -> list[tuple[datetime, datetime]]:
    """Whole weeks from Monday 00:00 UTC, newest first: the same windows on every run, so a run resumes."""
    monday = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return [(monday - timedelta(weeks=k + 1), monday - timedelta(weeks=k)) for k in range(weeks)]


def history(conn, name: str, cfg: dict, now: datetime | None = None, client=None) -> int:
    """D16: press back `weeks`, stored as history (never new: no Q1, digest or alert). A window asked is recorded and
    never asked again; each run asks at most `per_run` windows, so the worker is never held for long."""
    conn.execute("CREATE TABLE IF NOT EXISTS gdelt_history (query TEXT, start TEXT, articles INTEGER, "
                 "PRIMARY KEY (query, start))")
    done = {tuple(r) for r in conn.execute("SELECT query, start FROM gdelt_history")}
    todo = [(q, w) for w in windows(cfg["weeks"], now or datetime.now(UTC)) for q in queries(cfg)
            if (q, w[0].isoformat()) not in done][:cfg["per_run"]]
    added = 0
    for q, w in todo:
        found = search(q, client=client, patient=False, window=w)  # refused: the next run resumes
        added += news.store(conn, found, source=name, live=False)
        conn.execute("INSERT INTO gdelt_history VALUES (?,?,?)", (q, w[0].isoformat(), len(found)))
        conn.commit()
        if len(found) >= MAX:
            dbm.log(conn, "collect", f"{name}: {MAX} articles or more for one week, the oldest not read", query=q,
                    week=w[0].isoformat())
    return added
