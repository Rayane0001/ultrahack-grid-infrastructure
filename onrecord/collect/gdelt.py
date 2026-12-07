"""GDELT DOC API (no key): press search across outlets, for parties without a feed and on-demand collection (D8).

At most one query per 5 s; it may return nothing, so it is never the only source of an answer.
"""
import threading
import time
from datetime import datetime

import httpx

from onrecord.collect.elia import UA
from onrecord.facts import news

API = "https://api.gdeltproject.org/api/v2/doc/doc"
LANGS = {"english": "en", "french": "fr", "dutch": "nl", "german": "de"}
SPACING = 5.5
_lock, _last = threading.Lock(), [0.0]


def search(query: str, timespan: str = "3months", client: httpx.Client | None = None,
           patient: bool = True) -> list[dict]:
    params = {"query": query, "mode": "artlist", "format": "json", "maxrecords": 75, "timespan": timespan,
              "sort": "datedesc"}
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
    first = not conn.execute("SELECT 1 FROM fact WHERE kind='news' AND source_title LIKE 'GDELT%' LIMIT 1").fetchone()
    items = [a for q in cfg["queries"] for a in search(q, "3months" if first else "2days")]
    return news.store(conn, items, source=name, live=not first)
