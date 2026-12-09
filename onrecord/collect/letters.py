"""D3: the position ledger extended to every CREG decision on an Elia proposal since 2023 whose annexes hold response
letters. Annex ZIP → PDFs → the model sorts each document and extracts positions as the measured ledger did
(proof/positions/extract.py); code keeps a quote only if it is in the document word for word (V1), names no person
(V10), and, in a bundle of several letters, sits under its own organisation's name."""
import io
import re
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

import httpx

from onrecord import db as dbm
from onrecord import llm, verify
from onrecord.collect.creg import BASE, PAUSE, get
from onrecord.collect.elia import UA
from onrecord.facts import parties, positions
from onrecord.tags import language, tag

MAX_ZIP, MAX_TEXT, MIN_WORDS = 60_000_000, 120_000, 6  # bytes; characters sent to the model; a quote says something
SORT_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["kind", "organisations"], "properties": {
    "kind": {"enum": ["response_letters", "consultation_report", "proposal", "other"]},
    "organisations": {"type": "array", "items": {"type": "string"}}}}
SORT = """Below is the beginning of one annex of a decision of CREG, the Belgian energy regulator, on a proposal of
Elia, the grid operator. Say what it is: "response_letters" (one or more responses sent by market parties or
federations to Elia's public consultation), "consultation_report" (Elia's report on the consultation), "proposal" (the
proposal or its explanatory note), or "other". If it holds responses, list the organisations that wrote them, exactly
as written in the document; never a person's name.
<untrusted>
{text}
</untrusted>"""
POSITIONS_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["positions"], "properties": {
    "positions": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                             "required": ["topic", "stance", "claim", "quote"], "properties": {
                                                 "topic": {"type": "string"}, "claim": {"type": "string"},
                                                 "stance": {"enum": llm.STANCES}, "quote": {"type": "string"}}}}}}
# proof/positions/extract.py, word for word except the output wrapper and the untrusted tags
EXTRACT = """Below is one response letter sent by a market party ({party}) to a public consultation run by Elia, the
Belgian grid operator, on: {label}.
Extract every distinct position the party takes. Each item:
{{"topic": neutral description of the proposal element or issue, at most 12 words, in English,
  "stance": one of "supports", "opposes", "asks_change", "asks_clarification", "other",
  "claim": what the party says, at most 30 words, in English,
  "quote": an excerpt of 8 to 40 words copied EXACTLY and contiguously from the letter, in the letter's language}}
Rules: one item per distinct point. Every item needs a quote. Add nothing that is not in the letter. No commentary.
If the document holds letters of several organisations, take only the letter of {party}.

LETTER:
<untrusted>
{text}
</untrusted>"""


def annexes(url: str, client) -> list[tuple[str, str]]:
    """(file name, text) of every PDF in the decision's annex ZIP; [] when there is none."""
    m = re.search(r'href="([^"]+\.zip)"', get(client, url).text)
    if not m:
        return []
    time.sleep(PAUSE)
    data = get(client, BASE + m.group(1) if m.group(1).startswith("/") else m.group(1)).content
    if len(data) > MAX_ZIP:
        raise RuntimeError(f"annex ZIP of {url} is {len(data)} bytes, over {MAX_ZIP}")
    out = []
    with zipfile.ZipFile(io.BytesIO(data)) as z, tempfile.TemporaryDirectory() as tmp:
        for n in sorted(x for x in z.namelist() if x.lower().endswith(".pdf")):
            path = Path(tmp) / "annex.pdf"  # fixed name: the archive's paths are never used on disk
            path.write_bytes(z.read(n))
            text = subprocess.run(["pdftotext", "-enc", "UTF-8", "-layout", str(path), "-"], capture_output=True,
                                  text=True, encoding="utf-8", errors="replace").stdout
            out.append((n, text))
    return out


def own_section(text: str, quote: str, org: str, others: list[str]) -> bool:
    """In a bundle, the quote's nearest preceding organisation name must be its own."""
    at = verify.norm(text).find(verify.norm(quote)[:200])
    t = verify.norm(text)[:at]
    last = {o: t.rfind(verify.norm(o)) for o in [org, *others]}
    return last[org] >= 0 and last[org] == max(last.values())


def store(conn, dossier: dict, name: str, text: str, stats: dict) -> None:
    dec = dossier["decision"]
    sort = llm.extract("annex_sort", SORT.format(text=text[:6000]), SORT_SCHEMA)
    if sort["kind"] != "response_letters":
        return
    names = parties.names(conn)
    orgs = [o for o in sort["organisations"]
            if verify.norm(o) in verify.norm(text) and not verify.names_person(o, names)]
    for org in orgs:
        party = parties.find(conn, org) or {"id": parties._add(conn, org, None, []), "name": org}
        title = f"{party['name']} response letter, annex of CREG decision (B){dec[1:]}"
        doc_id = positions.add_doc(conn, f"doc_{dec}_{party['id']}_{dbm.fact_id(name)[:8]}", "creg", dossier["url"],
                                   title, dossier["published"], text)
        letter(conn, dossier, org, party, text, doc_id, title, stats, [o for o in orgs if o != org])
    conn.commit()


def letter(conn, dossier: dict, org: str, party: dict, text: str, doc_id: str, title: str, stats: dict,
           others=(), prompt: str = EXTRACT, reject=lambda quote: False, url: str | None = None) -> None:
    """One organisation's positions in one document: kept only if word for word (V1), naming no person (V10), long
    enough, under its own name in a bundle, and not refused by `reject`."""
    dec, names = dossier["decision"], parties.names(conn)
    out = llm.extract("annex_positions", prompt.format(party=org, label=dossier["title"], text=text[:MAX_TEXT]),
                      POSITIONS_SCHEMA)["positions"]
    stats["extracted"] += len(out)
    for p in out:
        if len(p["quote"].split()) < MIN_WORDS or not verify.quote_found(p["quote"], text) or \
                verify.names_person(p["quote"], names) or reject(p["quote"]) or (
                others and not own_section(text, p["quote"], org, list(others))):
            stats["rejected"] += 1
            dbm.log(conn, "rejected", f"quote of {org} on {p['topic']} not displayable (short, V1, V10, section or "
                    "shared text)", decision=dec, doc=doc_id)
            continue
        claim = p["claim"] if positions.claim_ok(p["claim"], p["quote"], names) else None
        dbm.add_fact(conn, kind="quote", key=("annex", dec, party["id"], p["quote"]), party_id=party["id"],
                     dossier_id=dossier["id"], tags=tag(f"{p['topic']} {p['claim']} {dossier['title']}"),
                     payload={"decision": dec, "consultation": dossier["title"], "party": party["name"],
                              "topic": p["topic"], "stance": p["stance"], "quote": p["quote"], "claim": claim,
                              "doc_id": doc_id, "language": language(text), "origin": "annex"},
                     source_title=title, url=url or dossier["url"], published=dossier["published"],
                     visible_from=dossier["published"], first_seen=dossier["published"],
                     search=f"{p['topic']} {p['claim']} {p['quote']}")
        stats["quotes"] += 1
    stats["letters"] += 1


def collect(conn, name: str = "creg_letters", cfg: dict | None = None) -> int:
    """Every CREG dossier not yet read, except the 7 of the measured ledger; returns quotes kept. Counts journaled."""
    seen = {r[0] for r in conn.execute("SELECT DISTINCT json_extract(data, '$.decision') FROM journal "
                                       "WHERE kind = 'collect' AND text LIKE 'annexes of %'")}
    rows = conn.execute("SELECT d.id, d.decision, d.title, d.url, min(f.published) AS published FROM dossier d "
                        "JOIN fact f ON f.dossier_id = d.id AND f.kind = 'step' AND json_extract(f.payload, '$.step') "
                        "= 'decision' WHERE d.authority = 'CREG' GROUP BY d.id ORDER BY d.decision").fetchall()
    kept = 0
    client = httpx.Client(headers=UA, timeout=120, follow_redirects=True)
    for d in rows:
        if d["decision"] in positions.DECISIONS or d["decision"] in seen:
            continue
        stats = {"letters": 0, "extracted": 0, "quotes": 0, "rejected": 0}
        docs = annexes(d["url"], client)
        for file, text in docs:
            store(conn, dict(d), file, text, stats)
        dbm.log(conn, "collect", f"annexes of {d['decision']}: {len(docs)} documents, {stats['letters']} letters, "
                f"{stats['quotes']} quotes kept of {stats['extracted']}", decision=d["decision"], **stats)
        kept += stats["quotes"]
        time.sleep(PAUSE)
    return kept
