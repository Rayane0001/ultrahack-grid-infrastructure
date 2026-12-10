"""Prediction ledger (M5): every likely stance is logged with its supporting quotes, then graded.

The replay of proof/positions/stance.py (4 consultations, 125 topics, predictions made after the fact on 29 Nov 2026)
is loaded as graded rows whose id starts with "replay_", so the scoreboard keeps it apart from live predictions."""
import json
import sys
from pathlib import Path

from onrecord import db as dbm
from onrecord.facts import parties

PROOF = Path(__file__).parents[2] / "proof/positions"
CASES = [("B3018", "FEBEG"), ("B3018", "Febeliec"), ("B3023", "FEBEG"), ("B3023", "Febeliec"), ("B3023", "BOP"),
         ("B3047", "FEBEG"), ("B3047", "Febeliec"), ("B3047", "Yuso"), ("B3143", "FEBEG"), ("B3143", "Febeliec")]
MEASURED = "2026-11-29T00:00:00Z"
# Measured on 29 Nov 2026 (proof/positions/README.md); stance labels came from a model, not a person. blind: the
# same model without the party's history.
RATE = {"right": 77, "total": 125, "baseline": 47, "blind": 69, "points_right": 12, "points_total": 64}


def replay(conn) -> dict:
    """Load the measured replay: the model's stance per topic, with the party's history, against the letter."""
    sys.path.insert(0, str(PROOF))
    from lib import js  # the proof's own JSON reader

    parties.build(conn)
    right = total = 0
    for d, p in CASES:
        actual = [i.get("stance") for i in js((PROOF / f"out/ext_{d}_{p}.txt").read_text(encoding="utf-8"))]
        topics = [i.get("topic") for i in js((PROOF / f"out/ext_{d}_{p}.txt").read_text(encoding="utf-8"))]
        predicted = {x["i"]: x["stance"] for x in js((PROOF / f"out/st_{d}_{p}_H.txt").read_text(encoding="utf-8"))}
        pid = parties.find(conn, p)["id"]
        for i, (topic, stance) in enumerate(zip(topics, actual, strict=True)):
            ok = predicted.get(i) == stance
            conn.execute("INSERT OR IGNORE INTO prediction (id, party_id, topic, dossier_id, stance, supporting, "
                         "made_at, outcome, graded_at) VALUES (?,?,?,?,?,?,?,?,?)",
                         (f"replay_{d}_{p}_{i}", pid, topic, f"creg_{d}", predicted.get(i) or "none", "[]", MEASURED,
                          "right" if ok else "wrong", MEASURED))
            right, total = right + ok, total + 1
    conn.commit()
    return {"right": right, "total": total}


def log(conn, party_id: str, topic: str, stance: str, supporting: list[str], model: str,
        dossier_id: str | None = None) -> str:
    pid = dbm.fact_id("prediction", party_id, topic, dossier_id, stance, dbm.now())
    conn.execute("INSERT OR IGNORE INTO prediction (id, party_id, topic, dossier_id, stance, supporting, made_at) "
                 "VALUES (?,?,?,?,?,?,?)", (pid, party_id, topic, dossier_id, stance,
                                            json.dumps({"facts": supporting, "model": model}), dbm.now()))
    conn.commit()
    dbm.log(conn, "said", f"prediction logged: {party_id} on {topic!r}: {stance}", id=pid, model=model)
    return pid


def rates(conn) -> dict:
    """Replay and live, apart: graded right / graded, and how many live ones still wait for a response."""
    out = {}
    for name, where in (("replay", "id LIKE 'replay_%'"), ("live", "id NOT LIKE 'replay_%'")):
        r = conn.execute(f"SELECT count(*), sum(outcome = 'right'), sum(outcome IS NOT NULL) FROM prediction "
                         f"WHERE {where}").fetchone()
        out[name] = {"logged": r[0], "right": r[1] or 0, "graded": r[2] or 0}
    return out
