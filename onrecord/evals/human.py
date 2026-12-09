"""People's checks turned into figures: a person's stance labels against the model's (M6), and the questions Elia
experts typed on the review page added to the stretch set as test cases (M12)."""
import csv
import hashlib
import json
import random
import sqlite3
from pathlib import Path

import yaml

from onrecord import db as dbm
from onrecord.evals.run import STRETCH
from onrecord.facts.positions import PROOF

SHEET, ROWS, SEED = Path("data/manual/m6.csv"), 50, 6  # seed fixed: the sample is nobody's choice
STANCES = ("supports", "opposes", "asks_change", "asks_clarification", "other")


def ledger() -> list[dict]:
    return json.loads((PROOF / "ledger.json").read_text(encoding="utf-8"))


def sheet(path: Path = SHEET) -> Path:
    """50 quotes shown in answers (word for word in their letter), drawn at random, with the stance the model gave;
    the `human` column is left for the person."""
    rows = ledger()
    shown = [i for i, p in enumerate(rows) if p["quote_verbatim"]]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["row", "party", "consultation", "topic", "quote", "model", "human"])
        for i in sorted(random.Random(SEED).sample(shown, ROWS)):
            p = rows[i]
            w.writerow([i, p["party"], p["consultation"], p["topic"], p["quote"], p["stance"], ""])
    return path


def agreement(conn, path: Path) -> dict:
    """Fails loudly on an empty or unknown label, or a `model` cell that is not the ledger's (an edited sheet)."""
    rows, truth = list(csv.DictReader(path.open(encoding="utf-8"))), ledger()
    bad = [r["row"] for r in rows if r["human"].strip() not in STANCES]
    edited = [r["row"] for r in rows if truth[int(r["row"])]["stance"] != r["model"]]
    if bad or edited:
        raise SystemExit(f"M6: human label missing or not one of {', '.join(STANCES)} on rows {bad}; "
                         f"model column differs from the ledger on rows {edited}")
    differ = [f"row {r['row']}: model {r['model']}, person {r['human'].strip()}" for r in rows
              if r["model"] != r["human"].strip()]
    m = {"agree": len(rows) - len(differ), "rows": len(rows), "differ": differ}
    dbm.log(conn, "eval", f"M6 agreement: a person agrees with the model's stance on {m['agree']} of {m['rows']} "
            "quotes", **m)
    return m


def experts(db: str, path: Path = STRETCH) -> int:
    """The questions rated on /review in a database copy, appended to the stretch set once each (`source:
    elia-expert`): no expected figure, so the checks every answer must pass (language, at most 3 lines, no empty
    answer) are what they test until someone writes one."""
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    have = {q["q"] for q in yaml.safe_load(path.read_text(encoding="utf-8"))}
    new = []
    for role, question, at, answer in conn.execute(
            "SELECT r.role, r.question, min(r.at), l.answer FROM review r JOIN answer_log l ON l.id = r.answer_id "
            "GROUP BY r.role, r.question ORDER BY min(r.at)"):
        if question in have:
            continue
        a = json.loads(answer)
        new.append({"id": f"e-{role}-{hashlib.sha1(question.encode()).hexdigest()[:6]}", "source": "elia-expert",
                    "profile": role, "lang": a["language"], "as_of": a["as_of"], "added": at[:10], "q": question})
        have.add(question)
    if new:
        with path.open("a", encoding="utf-8") as f:
            f.write(yaml.safe_dump(new, default_flow_style=None, allow_unicode=True, sort_keys=False, width=10_000))
    return len(new)
