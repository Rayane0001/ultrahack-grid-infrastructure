"""Press feeds (RSS 2.0 or Atom): title, outlet, link, date. Never the text behind the link."""
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx

from onrecord.collect.elia import UA
from onrecord.facts import news


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _when(s: str) -> str:
    d = parsedate_to_datetime(s) if s[:1].isalpha() else datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(xml: bytes, outlet: str, language: str) -> list[dict]:
    out = []
    for el in ET.fromstring(xml).iter():
        if _local(el.tag) not in ("item", "entry"):
            continue
        f = {_local(c.tag): c for c in el}
        # Atom gives several links (the feed itself, the article, its picture): the article is rel="alternate"
        links = [c for c in el if _local(c.tag) == "link" and c.get("rel", "alternate") == "alternate"]
        url = (links[0].get("href") or links[0].text) if links else None
        date = next((f[k].text for k in ("pubDate", "published", "updated", "date") if k in f), None)
        if not (url and date and f.get("title") is not None and f["title"].text):
            raise ValueError(f"{outlet}: feed item without title, link or date")
        out.append({"title": " ".join(f["title"].text.split()), "url": url.strip(), "published": _when(date.strip()),
                    "outlet": outlet, "language": language})
    return out


def collect(conn, name: str, cfg: dict) -> int:
    r = httpx.get(cfg["feed"], headers=UA, timeout=60, follow_redirects=True)
    r.raise_for_status()
    return news.store(conn, parse(r.content, cfg["outlet"], cfg["languages"][0]), source=name, live=True)
