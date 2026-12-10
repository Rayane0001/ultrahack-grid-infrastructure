"""Q6: "Based on its past positions, how is Company Y likely to react to this new topic?" The likely stance, marked
prediction, by the measured method (the model reads the party's whole history), with the closest past quotes and the
measured rate. No topic match in its letters: "no prior position found". Every prediction is logged (M5)."""
import os

from onrecord import db as dbm
from onrecord import llm
from onrecord.answer import Line, Searched, Source
from onrecord.facts import parties, predictions
from onrecord.questions import HISTORY_START, Candidates, Item, match, q5, quote_item
from onrecord.render import num, t, word

DESC = {"FEBEG": "the federation of Belgian electricity and gas companies (generators and suppliers)",  # stance.py
        "Febeliec": "the federation of Belgian industrial energy consumers",
        "BOP": "the Belgian Offshore Platform (offshore wind farm owners)",
        "Yuso": "an aggregator and balancing party for renewables and batteries"}


def search(conn, u: dict, as_of: str, profile: str | None) -> Candidates:
    lang, topic = u["language"], u.get("topic") or ""
    letters = conn.execute("SELECT count(*) FROM doc WHERE title LIKE '%response%' AND published <= ?",
                           (as_of,)).fetchone()[0]
    searched = Searched(["consultation responses (CREG annexes, ACER)"], HISTORY_START, as_of[:10], letters)
    party = parties.find(conn, u.get("party") or "")
    if not party:
        return Candidates([], searched)
    history = dbm.visible(conn, as_of, "kind = 'quote' AND party_id = ?", (party["id"],))
    found = match(conn, topic, as_of, "f.kind = 'quote' AND f.party_id = ?", (party["id"],))
    on = q5.on_topic(conn, topic, as_of)  # the analysis reads the same selection: one prediction, not two
    close = [f for f in found if on(f)][:2]
    rejected = [{"fact_ids": [f["id"]], "text": f"{party['name']}: \"{f['payload']['quote'][:120]}\"",
                 "reasons": [f"quote on another file ({f['payload']['consultation']}), not on the topic asked"]}
                for f in found[:2] if not on(f)]
    if not close:
        text, allowed = t(lang, "q6_none", party=party["name"], topic=topic,
                          n=num(len({f["dossier_id"] for f in history}), lang))
        authorities = sorted({r[0] for r in conn.execute(
            "SELECT DISTINCT d.authority FROM fact f JOIN dossier d ON d.id = f.dossier_id WHERE f.kind = 'quote' "
            "AND f.party_id = ? AND f.visible_from <= ?", (party["id"], as_of))})
        if authorities:
            more, also = q5.could(conn, party["id"], authorities, as_of, lang)
            text, allowed = f"{text} {more}", allowed + also
        return Candidates([], searched, extra=[Item(Line(kind="absence", text=text), allowed, [])], rejected=rejected)
    stance, meta = llm.predict(party["name"], DESC.get(party["name"], f"a {party['type'] or 'market party'}"),
                               [{k: f["payload"][k] for k in ("consultation", "topic", "stance", "claim")}
                                for f in history], topic)
    predictions.log(conn, party["id"], topic, stance, [f["id"] for f in close], meta["model"])
    r = predictions.RATE
    text, allowed = t(lang, "q6_prediction", party=party["name"], topic=topic, stance=word(lang, f"st_{stance}"),
                      n=num(len(history), lang), right=num(100 * r["right"] / r["total"], lang),
                      base=num(100 * r["baseline"] / r["total"], lang), total=num(r["total"], lang),
                      blind=num(100 * r["blind"] / r["total"], lang))
    src = Source("Prediction ledger (ours): method measured 29 Nov 2026",
                 os.environ.get("PUBLIC_URL", "") + "/scoreboard#predictions", as_of, dbm.now())
    pred = Item(Line(kind="prediction", text=text, fact_ids=[f["id"] for f in close], source=src), allowed, [])
    return Candidates([pred, *(quote_item(f, lang) for f in close)], searched, rejected=rejected)
