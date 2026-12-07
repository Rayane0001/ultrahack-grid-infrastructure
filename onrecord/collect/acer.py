"""ACER individual decisions on electricity market and balancing (D11): listing → file, decision text, dated steps.

robots.txt allows the documents pages and PDFs, disallows /search/: we read the listing pages, never the site search.
Same rules as CREG files: steps extracted offline, kept only when their quote is found word for word (V1)."""
import html
import re
from concurrent.futures import ThreadPoolExecutor

import httpx

from onrecord import llm
from onrecord.collect import creg
from onrecord.collect.elia import UA

BASE = "https://www.acer.europa.eu"
LISTING = BASE + "/documents/official-documents/individual-decisions?page={}"
SINCE = "2023-01-01"
MARKET = re.compile(r"balancing|mFRR|aFRR|FRR|FCR|imbalance|reserve|platform|capacity calculation|Core|"
                    r"intraday|day-ahead|bidding zone|redispatch|system operation|load-frequency", re.I)
WORDING = {"a decision of CREG, the Belgian energy regulator, on a proposal of Elia, the grid operator":
           "a decision of ACER, the EU agency for energy regulators, on a proposal of the transmission system "
           "operators",
           "elia_report (Elia's\nconsultation report)": "elia_report (the TSOs' consultation report)",
           "proposal_to_creg (Elia submitted the proposal)":
           "proposal_to_creg (the TSOs submitted the proposal to ACER)"}
PROMPT = creg.PROMPT
for old, new in WORDING.items():
    assert old in PROMPT, old  # the CREG prompt changed: update this wording
    PROMPT = PROMPT.replace(old, new)


def listing(page: int, client) -> list[dict]:
    out = []
    for block in creg.get(client, LISTING.format(page)).text.split('class="views-row')[1:]:
        d = re.search(r'class="date">\s*(\d\d)\.(\d\d)\.(\d{4})', block)
        m = re.search(r'<div class="title">\s*<a[^>]*href="([^"]+\.pdf)"[^>]*>(.*?)</a>', block, re.S)
        n = m and re.search(r"Decision No\.?\s*(\d+)[-/](\d{4})", m.group(2))
        if d and m and n:
            out.append({"decision": f"{n.group(1)}-{n.group(2)}", "url": BASE + m.group(1) if m.group(1)
                        .startswith("/") else m.group(1), "date": f"{d.group(3)}-{d.group(2)}-{d.group(1)}T12:00:00Z",
                        "title": html.unescape(" ".join(m.group(2).split()))})
    return out


def extract(item: dict) -> dict:
    steps = llm.extract("acer_steps", PROMPT.format(text=item["text"][:150000]), creg.SCHEMA)["steps"] \
        if item["text"] else []
    return {**item, "steps": steps}


def collect(conn, name: str, cfg: dict) -> int:
    done = {r[0] for r in conn.execute("SELECT id FROM doc WHERE source = 'acer'")}
    client, todo, page = httpx.Client(headers=UA, timeout=120, follow_redirects=True), [], 0
    while items := listing(page, client):
        todo += [i for i in items if i["date"][:10] >= SINCE and MARKET.search(i["title"])
                 and f"doc_{i['decision']}_decision" not in done]
        if min(i["date"][:10] for i in items) < SINCE:
            break
        page += 1
    downloaded = [{**i, "text": creg.pdf_text(i["url"], client)} for i in todo]
    with ThreadPoolExecutor(4) as ex:  # the offline extraction is the slow part
        return sum(creg.store(conn, i, "ACER") for i in ex.map(extract, downloaded))
