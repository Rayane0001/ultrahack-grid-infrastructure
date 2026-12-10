"""Press feeds (RSS 2.0 or Atom): title, outlet, link, date. Never the text behind the link."""
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin

import httpx

from onrecord import db as dbm
from onrecord.collect.elia import UA
from onrecord.facts import news


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _when(s: str) -> str:
    d = parsedate_to_datetime(s) if s[:1].isalpha() else datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(xml: bytes, outlet: str, language: str, undated: list | None = None, base: str = "") -> list[dict]:
    """undated receives the headlines left out: a live blog keeps the date it started and a headline of today
    (VRT, 9 Dec: a December headline dated March), so no single publication date can be shown for it. base: the
    feed's address, for links written relative to it."""
    out = []
    for el in ET.fromstring(xml).iter():
        if _local(el.tag) not in ("item", "entry"):
            continue
        f = {_local(c.tag): c for c in el}
        # Atom gives several links (the feed itself, the article, its picture): the article is rel="alternate"
        links = [c for c in el if _local(c.tag) == "link" and c.get("rel", "alternate") == "alternate"]
        url = (links[0].get("href") or links[0].text) if links else None
        title = f.get("title")
        anchor = next((a.get("href") for a in title if _local(a.tag) == "a"), None) if title is not None else None
        url = urljoin(base, anchor or url or "")  # ACER puts the article's link in an <a> of its title, and its
        # <link> is that <a> escaped; its date is a <time datetime> (its pubDate reads 'Tue, 12/08/2026 - 14:29')
        stamp = next((c.get("datetime") for c in el.iter() if _local(c.tag) == "time" and c.get("datetime")), None)
        date = stamp or next((f[k].text for k in ("pubDate", "published", "updated", "date") if k in f), None)
        text = " ".join("".join(title.itertext()).split()) if title is not None else ""
        if not (url and date and text):
            raise ValueError(f"{outlet}: feed item without title, link or date")
        stamps = [_when(f[k].text.strip()) for k in ("published", "updated") if k in f and f[k].text]
        if len(stamps) == 2 and datetime.fromisoformat(stamps[1]) - datetime.fromisoformat(stamps[0]) > timedelta(1):
            if undated is not None:
                undated.append(text)
            continue
        out.append({"title": text, "url": url.strip(), "published": _when(date.strip()),
                    "outlet": outlet, "language": language})
    return out


def collect(conn, name: str, cfg: dict) -> int:
    r = httpx.get(cfg["feed"], headers=UA, timeout=60, follow_redirects=True)
    r.raise_for_status()
    undated = []
    items = parse(r.content, cfg["outlet"], cfg["languages"][0], undated, base=str(r.url))
    if undated:
        dbm.log(conn, "silent", f"{name}: {len(undated)} headlines left out, published and updated more than a day "
                "apart (live blogs): no single publication date")
    return news.store(conn, items, source=name, live=True)
