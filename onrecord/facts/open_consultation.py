"""P8: dated stance predictions on a public consultation open now, ACER's PC_2026_E_10 (closes 17 Dec 2026), made
once by Q6's measured method and committed to git with their date (the commit is the public timestamp); the worker
loads them into the prediction ledger and grades them once ACER's published responses are in the record (D15).
Stance only: specific points are never predicted (12 of 64, spec R9).
Run once: `uv run python -m onrecord.facts.open_consultation`."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from onrecord import db as dbm
from onrecord import llm
from onrecord.facts import predictions
from onrecord.questions import match
from onrecord.questions.q6 import DESC

FILE = Path(__file__).with_name("open_predictions.json")
CONSULTATION = {
    "id": "PC_2026_E_10", "dossier": "acer_PC_2026_E_10", "closes": "2026-12-17",
    "title": "PC_2026_E_10: Public consultation on ACER's preliminary model for assessing electricity flexibility "
             "needs in the EU",
    "url": "https://www.acer.europa.eu/public-consultation/pc2026e10-public-consultation-acers-preliminary-model-"
           "assessing-electricity-flexibility-needs-eu"}
TOPICS = [  # what the consultation asks about, in neutral words, from ACER's paper of 5 Nov 2026 (its chapters 3 and 4)
    "ACER's open-source model to assess flexibility needs across the EU",
    "modelling short-term markets (day-ahead, intraday, balancing) in the flexibility needs assessment",
    "contribution of storage, demand response and flexible generation to flexibility needs",
]
PROMPT = llm.PREDICT_PROMPT.replace("Elia, the Belgian grid operator, runs", "ACER, the EU agency for energy "
                                    "regulators, runs").replace("in earlier Elia consultations", "in earlier "
                                                                "consultations of Elia and ACER")
assert PROMPT.count("ACER") == 2, "llm.PREDICT_PROMPT changed: update this wording"


def key(cid: str, p: dict) -> str:
    return f"open_{cid}_{p['party_id']}_{dbm.fact_id(p['topic'])[2:10]}"


def make(conn, as_of: str) -> dict:
    """For each party with quotes and each topic: the predicted stance with the two closest past quotes, or why none."""
    names = conn.execute("SELECT DISTINCT p.id, p.name, p.type FROM party p JOIN fact f ON f.party_id = p.id AND "
                         "f.kind = 'quote' AND f.visible_from <= ? ORDER BY p.name", (as_of,)).fetchall()
    jobs, none = [], []
    for p in names:
        history = dbm.visible(conn, as_of, "kind = 'quote' AND party_id = ?", (p["id"],))
        for topic in TOPICS:
            close = match(conn, topic, as_of, "f.kind = 'quote' AND f.party_id = ?", (p["id"],), limit=2)
            if close:
                jobs.append((dict(p), history, topic, close))
            else:
                none.append({"party": p["name"], "topic": topic, "files": len({f["dossier_id"] for f in history})})

    def one(job):
        p, history, topic, close = job
        stance, meta = llm.predict(p["name"], DESC.get(p["name"], f"a {p['type'] or 'market party'}"),
                                   [{k: f["payload"][k] for k in ("consultation", "topic", "stance", "claim")}
                                    for f in history], topic, PROMPT)
        return {"party": p["name"], "party_id": p["id"], "topic": topic, "stance": stance, "model": meta["model"],
                "rests_on": [{"fact": f["id"], "quote": f["payload"]["quote"], "source": f["source_title"],
                              "url": f["url"], "published": f["published"][:10]} for f in close]}
    with ThreadPoolExecutor(6) as ex:
        made = list(ex.map(one, jobs))
    return {"consultation": CONSULTATION, "made_at": as_of, "predictions": made, "no_history": none}


def load(conn, file: Path | None = None) -> int:
    """The committed predictions into the ledger, once each (their id holds the consultation, party and topic)."""
    file = file or FILE
    if not file.exists():
        return 0
    d = json.loads(file.read_text(encoding="utf-8"))
    c = d["consultation"]
    conn.execute("INSERT OR IGNORE INTO dossier (id, title, products, decision, authority, url) VALUES (?,?,?,?,?,?)",
                 (c["dossier"], c["title"], "[]", c["id"], "ACER", c["url"]))
    n = sum(conn.execute("INSERT OR IGNORE INTO prediction (id, party_id, topic, dossier_id, stance, supporting, "
                         "made_at) VALUES (?,?,?,?,?,?,?)",
                         (key(c["id"], p), p["party_id"],
                          p["topic"], c["dossier"], p["stance"], json.dumps(
                              {"facts": [r["fact"] for r in p["rests_on"]], "model": p["model"]}), d["made_at"])
                         ).rowcount for p in d["predictions"])
    conn.commit()
    return n


def grade(conn) -> int:
    """Once the consultation's responses are in the record: right when the party's quote on that file closest to the
    topic takes the stance predicted; a party with no quote on the file: 'no response'. Before that: ungraded."""
    n = 0
    for p in conn.execute("SELECT * FROM prediction WHERE id LIKE 'open_%' AND outcome IS NULL").fetchall():
        if not conn.execute("SELECT 1 FROM fact WHERE kind = 'quote' AND dossier_id = ?",
                            (p["dossier_id"],)).fetchone():
            continue  # responses not published yet
        said = match(conn, p["topic"], dbm.now(), "f.kind = 'quote' AND f.dossier_id = ? AND f.party_id = ?",
                     (p["dossier_id"], p["party_id"]), limit=1)
        outcome = "no response" if not said else "right" if said[0]["payload"]["stance"] == p["stance"] else "wrong"
        conn.execute("UPDATE prediction SET outcome = ?, graded_at = ? WHERE id = ?", (outcome, dbm.now(), p["id"]))
        n += 1
    conn.commit()
    return n


def view(conn, file: Path | None = None) -> dict | None:
    """For the scoreboard: the committed predictions with their outcome so far, the measured rate, and why none."""
    file = file or FILE
    if not file.exists():
        return None
    d = json.loads(file.read_text(encoding="utf-8"))
    out = {r["id"]: r["outcome"] for r in conn.execute("SELECT id, outcome FROM prediction WHERE id LIKE 'open_%'")}
    for p in d["predictions"]:
        p["outcome"] = out.get(key(d["consultation"]["id"], p))
    return {**d, "rate": predictions.RATE}


if __name__ == "__main__":
    made = make(dbm.connect(), dbm.now())
    FILE.write_text(json.dumps(made, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(made['predictions'])} predictions, {len(made['no_history'])} without history, in {FILE}")
