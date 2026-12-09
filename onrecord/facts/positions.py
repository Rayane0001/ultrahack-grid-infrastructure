"""Position ledger → docs and quote facts (R2, V1, F6). Letters and reports come from CREG decision annexes."""
import json
import re
from pathlib import Path

from onrecord import db as dbm
from onrecord import verify
from onrecord.facts import parties
from onrecord.tags import language, tag

PROOF = Path(__file__).parent.parent.parent / "proof/positions"
CREG = "https://www.creg.be/fr/publications/decision-{}"
# decision: (consultation label, CREG publication date, Elia's report, {party: letter}) — from proof/positions/lib.py
DECISIONS = {
    "B2748": ("LFC block operational agreement v6 (2023)", "2024-02-22T12:00:00Z", "B2726__bijlage_4a.txt",
              {"FEBEG": "B2748__FEBEG.txt", "Febeliec": "B2726__bijlage_4c.txt"}),
    "B2755": ("T&C BSP mFRR and balancing rules (Oct 2023)", "2024-02-29T12:00:00Z",
              "B2755__202310_mFRR_Consultation_report.txt",
              {"FEBEG": "B2755__FEBEG_CONS_ELIA_TandC_BSP_mFFR_and_Balancing_Rules.txt",
               "Febeliec": "B2755__Febeliec_answer_Elia_consultation_TandC_mFRR.txt",
               "Centrica": "B2755__Centrica_Response_Elia_Consultation_T_C_mFRR.txt"}),
    "B2992": ("LFC block operational agreement v7 (2024)", "2025-04-10T12:00:00Z",
              "B2992__ConsultationReport_vfinal_submission.txt",
              {"FEBEG": "B2992__FEBEG.txt", "Febeliec": "B2992__FEBELIEC.txt", "Fluvius": "B2992__FLUVIUS.txt",
               "ABOUSCO": "B2992__ABOUSCO.txt"}),
    "B3018": ("T&C outage planning agent (2025)", "2025-06-27T12:00:00Z",
              "B3018__Consultation_report_on_the_public_consultation_on_the_T_C_OP.txt",
              {"FEBEG": "B3018__FEBEG.txt", "Febeliec": "B3018__Febeliec.txt", "BOP": "B3018__BOP.txt"}),
    "B3023": ("T&C scheduling agent (2025)", "2025-06-27T12:00:00Z", "B3023__Consultation_report_Elia.txt",
              {"FEBEG": "B3023__FEBEG.txt", "Febeliec": "B3023__FEBLIEC.txt", "BOP": "B3023__BOP.txt",
               "Yuso": "B3023__YUSO.txt"}),
    "B3047": ("Balancing rules (2025)", "2025-07-17T12:00:00Z", "B3047__ENG_Final_consultation_report.txt",
              {"FEBEG": "B3047__FEBEG.txt", "Febeliec": "B3047__FEBELIEC.txt", "Yuso": "B3047__YUSO.txt"}),
    "B3143": ("T&C BRP (Oct 2025)", "2026-02-05T12:00:00Z", "B3143__20251128_TC_BRP_PCReport_clean.txt",
              {"FEBEG": "B3143__251003_FEBEG_CONS_ELIA_T_C_BRP.txt",
               "Febeliec": "B3143__Febeliec_answer_to_the_Elia_public_consultation.txt"}),
}


def add_doc(conn, doc_id, source, url, title, published, text) -> str:
    conn.execute("INSERT OR IGNORE INTO doc (id, source, url, title, language, published, first_seen, hash, text) "
                 "VALUES (?,?,?,?,?,?,?,?,?)", (doc_id, source, url, title, language(text), published, dbm.now(),
                                                dbm.fact_id(text), text))
    return doc_id


def claim_ok(claim: str, quote: str, names: list[str]) -> bool:
    """F6: our summary is kept only if its figures are in the quote and its names in the party table."""
    return not verify.stray_figures(claim, re.findall(r"\d+(?:[.,]\d+)*", quote)) and \
        not verify.stray_names(claim, [*names, quote])


def load(conn, ledger=PROOF / "ledger.json") -> dict:
    """Store letters, reports and every verifiable quote; returns counts. Quotes failing V1 are dropped and logged."""
    parties.build(conn)
    names, stats = parties.names(conn), {"quotes": 0, "rejected": 0, "claims_dropped": 0}
    for dec, (label, date, report, letters) in DECISIONS.items():
        url = CREG.format(dec.lower())
        conn.execute("INSERT OR IGNORE INTO dossier (id, title, products, decision, authority, url) VALUES "
                     "(?,?,?,?,?,?)", (f"creg_{dec}", label, json.dumps(tag(label)), dec, "CREG", url))
        add_doc(conn, f"doc_{dec}_report", "creg", url,
                f"Elia consultation report, annex of CREG decision (B){dec[1:]}", date,
                (PROOF / "txt" / report).read_text(encoding="utf-8", errors="ignore"))
        for party, f in letters.items():
            add_doc(conn, f"doc_{dec}_{party}", "creg", url,
                    f"{party} response letter, annex of CREG decision (B){dec[1:]}", date,
                    (PROOF / "txt" / f).read_text(encoding="utf-8", errors="ignore"))
    for i, p in enumerate(json.loads(Path(ledger).read_text(encoding="utf-8"))):
        dec, doc_id = p["creg_decision"], f"doc_{p['creg_decision']}_{p['party']}"
        doc = conn.execute("SELECT * FROM doc WHERE id=?", (doc_id,)).fetchone()
        if not (doc and verify.quote_found(p["quote"], doc["text"])) or verify.names_person(p["quote"], names):
            stats["rejected"] += 1
            dbm.log(conn, "rejected", f"quote of {p['party']} on {p['topic']} not displayable (V1/V10)",
                    decision=dec, row=i)
            continue
        claim = p["claim"] if claim_ok(p["claim"], p["quote"], names) else None
        stats["claims_dropped"] += claim is None
        party = parties.find(conn, p["party"])
        dbm.add_fact(conn, kind="quote", key=("ledger", dec, p["party"], p["quote"]), party_id=party["id"],
                     dossier_id=f"creg_{dec}", tags=tag(f"{p['topic']} {p['claim']} {DECISIONS[dec][0]}"),
                     payload={"decision": dec, "consultation": p["consultation"], "party": party["name"],
                              "topic": p["topic"], "stance": p["stance"], "quote": p["quote"], "claim": claim,
                              "doc_id": doc_id, "language": doc["language"]},
                     source_title=doc["title"], url=doc["url"], published=doc["published"],
                     visible_from=doc["published"], first_seen=doc["published"],
                     search=f"{p['topic']} {p['claim']} {p['quote']} {p['consultation']}")
        stats["quotes"] += 1
    conn.commit()
    return stats
