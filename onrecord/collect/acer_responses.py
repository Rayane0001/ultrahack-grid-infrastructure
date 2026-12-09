"""D15: organisations' responses to ACER public consultations on electricity since 2023, one PDF per organisation (in
the published ZIP, or linked one by one; spreadsheets of survey answers are not read). Positions pass the checks of
CREG letters (letters.letter); a quote also found in another respondent's file is the survey's own text, not a
position. ACER's survey states it publishes company names and no personal data; quotes naming a person are dropped."""
import html
import io
import json
import re
import time
import zipfile
from email.utils import parsedate_to_datetime
from urllib.parse import unquote

import httpx

from onrecord import db as dbm
from onrecord import verify
from onrecord.collect import acer, creg, letters
from onrecord.collect.elia import UA
from onrecord.facts import parties, positions
from onrecord.tags import tag

CALENDAR = acer.BASE + "/documents/public-consultations/calendar"
PAGES = re.compile(r'/public-consultation/pc20(?:2[3-9])e\d+[a-z0-9-]*')  # electricity, since 2023
SURVEY = "Rules: quote only the party's own answers, never the survey's questions or ACER's text. One item per"
PROMPT = letters.EXTRACT.replace("a public consultation run by Elia, the\nBelgian grid operator",
                                 "a public consultation run by ACER, the EU agency for energy regulators") \
    .replace("Rules: one item per", SURVEY)
assert PROMPT.count("ACER") == 2, "letters.EXTRACT changed: update this wording"


def page(text: str, url: str) -> dict:
    """A consultation page: its id, title, status, dates (ISO) and the response files it links."""
    field = {k: re.search(rf'class="label">{k}:?</div>\s*<div class="content">([^<]+)<', text) for k in
             ("Status", "Open", "Close")}
    iso = {k: "{2}-{1}-{0}".format(*v.group(1).strip().split(".")) for k, v in field.items() if v and k != "Status"}
    title = html.unescape(re.search(r"<title>([^|<]+)", text).group(1)).strip()
    links = {acer.BASE + h if h.startswith("/") else h for h in re.findall(r'href="([^"]+)"', text)}
    files = sorted(h for h in links if (h.lower().endswith(".zip") and "espons" in h.rsplit("/", 1)[-1]) or
                   (h.lower().endswith(".pdf") and "/Responses/" in h))
    return {"id": re.match(r"PC[_-]\d{4}[_-]E[_-]\d+", title).group(0).replace("-", "_"), "title": title,
            "status": field["Status"] and field["Status"].group(1).strip(), "opened": iso.get("Open"),
            "closed": iso.get("Close"), "url": url, "files": files}


def organisation(path: str) -> str:
    """'Energy Traders Europe_Annex.pdf' → 'Energy Traders Europe'; 'PC-2025-E-03-Energy-Traders-Europe.pdf' and
    'ENTSO-E response.pdf' → 'Energy Traders Europe' and 'ENTSO-E'."""
    stem = re.sub(r"\.pdf$", "", unquote(path.rsplit("/", 1)[-1]), flags=re.I)
    stem = re.sub(r"^(?:ACER[-_])?PC[-_]\d{4}[-_]E[-_]\d+[-_ ]*", "", stem, flags=re.I)
    stem = re.sub(r"[-_ ]*(?:annex|response)\w*$", "", stem, flags=re.I).replace("_", " ").strip()
    return stem.replace("-", " ") if stem.count("-") > 1 and " " not in stem else stem  # hyphens as spaces, not ENTSO-E


def responses(c: dict, client) -> list[dict]:
    """(organisation, text, link, publication date of the file) for every PDF response of a consultation."""
    out = []
    for url in c["files"]:
        r = creg.get(client, url)
        date = parsedate_to_datetime(r.headers["Last-Modified"]).strftime("%Y-%m-%dT%H:%M:%SZ")
        if url.lower().endswith(".pdf"):
            out.append({"org": organisation(url), "text": creg.pdf_bytes(r.content), "url": url, "date": date})
            continue
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            out += [{"org": organisation(n), "text": creg.pdf_bytes(z.read(n)), "url": url, "date": date}
                    for n in sorted(z.namelist()) if n.lower().endswith(".pdf")]
    return out


def store(conn, c: dict, docs: list[dict]) -> dict:
    did = f"acer_{c['id']}"
    conn.execute("INSERT OR IGNORE INTO dossier (id, title, products, decision, authority, url) VALUES (?,?,?,?,?,?)",
                 (did, c["title"], json.dumps(tag(c["title"])), c["id"], "ACER", c["url"]))
    stats = {"letters": 0, "extracted": 0, "quotes": 0, "rejected": 0, "people": 0}
    names = parties.names(conn)
    for d in docs:
        if verify.names_person(d["org"], names):  # organisations only (R7)
            stats["people"] += 1
            continue
        party = parties.find(conn, d["org"]) or {"id": parties._add(conn, d["org"], None, []), "name": d["org"]}
        title = f"{party['name']} response to ACER consultation {c['id']}"
        doc_id = positions.add_doc(conn, f"doc_{c['id']}_{party['id']}_{dbm.fact_id(d['text'])[:8]}", "acer", d["url"],
                                   title, d["date"], d["text"])
        others = [o["text"] for o in docs if o["org"] != d["org"]]
        def survey(quote, others=others):  # in another organisation's file too: the survey's text, not a position
            return any(verify.quote_found(quote, t) for t in others)
        letters.letter(conn, {"id": did, "decision": c["id"], "title": c["title"], "url": c["url"],
                              "published": d["date"]}, d["org"], party, d["text"], doc_id, title, stats,
                       prompt=PROMPT, reject=survey, url=d["url"])
    conn.commit()
    return stats


def collect(conn, name: str = "acer_responses", cfg: dict | None = None) -> int:
    """Every electricity consultation since 2023 not read yet whose responses are published; returns quotes kept."""
    seen = {r[0] for r in conn.execute("SELECT DISTINCT json_extract(data, '$.consultation') FROM journal "
                                       "WHERE kind = 'collect' AND text LIKE 'ACER responses of %'")}
    client, kept = httpx.Client(headers=UA, timeout=120, follow_redirects=True), 0
    for path in sorted(set(PAGES.findall(creg.get(client, CALENDAR).text))):
        c = page(creg.get(client, acer.BASE + path).text, acer.BASE + path)
        if c["id"] in seen or not c["files"]:
            continue
        docs = responses(c, client)
        stats = store(conn, c, docs)
        dbm.log(conn, "collect", f"ACER responses of {c['id']}: {len(docs)} documents, {stats['quotes']} quotes kept "
                f"of {stats['extracted']}", consultation=c["id"], **stats)
        kept += stats["quotes"]
        time.sleep(creg.PAUSE)
    return kept
