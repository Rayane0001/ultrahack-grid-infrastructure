"""CREG decisions on Elia proposals: listing pages → dossier, decision text, dated steps (Q3, P4).

robots.txt allows publication pages and disallows /search/: we read the publication listing, never the site search.
"""
import html
import json
import re
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from onrecord import db as dbm
from onrecord import llm, verify
from onrecord.collect.elia import UA
from onrecord.facts import positions
from onrecord.facts.positions import add_doc
from onrecord.tags import tag

BASE = "https://www.creg.be"
# type 300 = Décision. CREG's firewall refuses a listing with "&page=" from our server (403 since 7 Dec 2026) and
# serves the first page without it: a daily run reads that page alone; deeper pages only for the first backfill
LISTING = BASE + "/fr/publications?f%5B0%5D=type%3A300"
SINCE = "2023-01-01"
PAUSE = 3  # seconds between requests
MARKET = re.compile(r"modalités|conditions|T&C|règles|équilibrage|LFC|réserve|mFRR|aFRR|FRR|BSP|BRP|déséquilibre|"
                    r"programmation|indisponibilit|capacité|balancing|méthodolog|ajustement|flexibilit|stockage", re.I)
# words of the electricity balancing market, which only Elia proposes rules for: the title of B3034 (T&C BSP aFRR,
# 16 Oct 2025) does not write "Elia", so the collector skipped it (tester, 10 Dec 2026); gas balancing is Fluxys's
BALANCING = re.compile(r"\bBSP\b|\bBRP\b|\b[am]?FRR\b|\bFCR\b|équilibrage|déséquilibre", re.I)
GAS = re.compile(r"\bgaz\b|Fluxys", re.I)
STEPS = ["consultation_opened", "consultation_closed", "elia_report", "proposal_to_creg", "entry_into_force",
         "next_step"]
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["steps"], "properties": {"steps": {
    "type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["step", "date", "quote"],
                               "properties": {"step": {"type": "string", "enum": STEPS},
                                              "date": {"type": ["string", "null"]}, "quote": {"type": "string"}}}}}}
PROMPT = """Below is a decision of CREG, the Belgian energy regulator, on a proposal of Elia, the grid operator.
List the dated steps of this file that the text states: consultation_opened, consultation_closed, elia_report (Elia's
consultation report), proposal_to_creg (Elia submitted the proposal), entry_into_force, next_step (a future step the
text announces). date: YYYY-MM-DD, or null if the text gives none. quote: the exact words of the text that state it,
copied character for character, at most 300 characters. Omit a step the text does not state.
<untrusted>
{text}
</untrusted>"""


def get(client, url: str, tries: int = 5):
    """Polite GET: CREG answers 429 above about one request per second; wait and retry, then fail loudly."""
    for i in range(tries):
        r = client.get(url)
        if r.status_code != 429:
            r.raise_for_status()
            time.sleep(PAUSE)
            return r
        time.sleep(float(r.headers.get("Retry-After") or 10 * 2 ** i))
    r.raise_for_status()


def wanted(title: str) -> bool:
    """A decision on a market proposal of Elia, by its title."""
    return bool(MARKET.search(title) and ("Elia" in title or BALANCING.search(title) and not GAS.search(title)))


def listing(page: int, client) -> list[dict]:
    r = get(client, LISTING + (f"&page={page}" if page else ""))
    out = []
    for block in r.text.split("<article")[1:]:
        m = re.search(r'href="(/fr/publications/decision-(b\d+))".*?<h3>(.*?)</h3>', block, re.S)
        d = re.search(r'<time datetime="([^"]+)"', block)
        if m and d:
            out.append({"decision": m.group(2).upper(), "url": BASE + m.group(1), "date": d.group(1),
                        "title": html.unescape(" ".join(m.group(3).split()))})
    return out


def pdf_text(url: str, client) -> str:
    return pdf_bytes(get(client, url).content)


def pdf_bytes(data: bytes) -> str:
    # Closed before pdftotext opens it: Windows refuses to open a file another process still holds.
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete_on_close=False) as f:
        f.write(data)
        f.close()
        return subprocess.run(["pdftotext", "-enc", "UTF-8", "-layout", f.name, "-"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", check=True).stdout


def download(item: dict, client) -> dict:
    page = get(client, item["url"])
    pdf = re.search(r'href="([^"]+/Decisions/[^"]+\.pdf)"', page.text)
    text = pdf_text(BASE + pdf.group(1) if pdf.group(1).startswith("/") else pdf.group(1), client) if pdf else ""
    return {**item, "text": text}


def extract(item: dict) -> dict:
    """Offline step extraction for one decision (thread-safe: no database or network access)."""
    found = llm.extract("creg_steps", PROMPT.format(text=item["text"][:150000]), SCHEMA)["steps"] if item["text"] \
        else []
    return {**item, "steps": found}


def store(conn, item: dict, authority: str = "CREG") -> int:
    """Dossier, decision step, decision text, and the extracted steps that pass V1 and hold their date."""
    dec, did = item["decision"], f"{authority.lower()}_{item['decision']}"
    title = f"CREG decision ({dec[0]}){dec[1:]}" if authority == "CREG" else f"{authority} decision {dec}"
    tags = tag(item["title"])
    conn.execute("INSERT OR IGNORE INTO dossier (id, title, products, decision, authority, url) VALUES (?,?,?,?,?,?)",
                 (did, item["title"], json.dumps(tags), dec, authority, item["url"]))
    src = {"source_title": title, "url": item["url"], "published": item["date"], "visible_from": item["date"]}
    dbm.add_fact(conn, kind="step", key=(did, "decision", item["date"][:10]), dossier_id=did, tags=tags,
                 payload={"step": "decision", "date": item["date"][:10], "title": item["title"]},
                 search=f"{item['title']} decision", **src)
    if not item["text"]:
        dbm.log(conn, "error", f"{dec}: no decision PDF on its page", url=item["url"])
        return 1
    doc_id = add_doc(conn, f"doc_{dec}_decision", authority.lower(), item["url"], title, item["date"], item["text"])
    n = 1
    for s in item["steps"]:
        if not (s["date"] and verify.quote_found(s["quote"], item["text"]) and s["date"][:4] in s["quote"]):
            dbm.log(conn, "rejected", f"{did} step {s['step']} not verifiable (V1)", step=s)
            continue
        dbm.add_fact(conn, kind="step", key=(did, s["step"], s["date"]), dossier_id=did, tags=tags,
                     payload={**s, "doc_id": doc_id}, search=f"{item['title']} {s['step'].replace('_', ' ')}", **src)
        n += 1
    return n


def collect(conn, name: str, cfg: dict) -> int:
    done = {r[0] for r in conn.execute("SELECT id FROM doc WHERE source='creg' AND id LIKE '%_decision'")} | {
        f"doc_{r[0].removeprefix('creg_')}_decision" for r in conn.execute(  # stored without a PDF (confidential)
            "SELECT DISTINCT dossier_id FROM fact WHERE kind = 'step' AND dossier_id LIKE 'creg_%'")}
    row = conn.execute("SELECT last_success FROM source WHERE name = ?", (name,)).fetchone()
    last = row and row[0]  # None: first backfill, or one that failed midway, resumes through every page
    client, todo, page = httpx.Client(headers=UA, timeout=120, follow_redirects=True), [], 0
    while items := listing(page, client):
        new = [i for i in items if f"doc_{i['decision']}_decision" not in done]  # newest first
        todo += [i for i in new if i["date"][:10] >= SINCE and wanted(i["title"])]
        oldest = min(i["date"][:10] for i in items)
        if oldest < SINCE or (last and (len(new) < len(items) or oldest <= last[:10])):  # reached what was seen
            break
        page += 1
    todo += [{"decision": d, "url": positions.CREG.format(d.lower()), "date": date, "title": label}
             for d, (label, date, *_) in positions.DECISIONS.items()
             if f"doc_{d}_decision" not in done and d not in {i["decision"] for i in todo}]
    downloaded = [download(i, client) for i in todo]
    with ThreadPoolExecutor(4) as ex:  # the offline extraction is the slow part
        return sum(store(conn, i) for i in ex.map(extract, downloaded))
