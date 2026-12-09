"""P8: dated stance predictions on a consultation open now: label, past quotes, rate; none without history, said why;
loaded into the ledger once, graded only when the responses are in the record."""
import json

import pytest

from onrecord import db as dbm
from onrecord.facts import open_consultation as oc
from onrecord.facts import parties

AS_OF = "2026-12-09T22:00:00Z"
FLEX = "Centrica asks that storage and demand response count fully in the flexibility needs of each country."


def quote(db, party, text, dossier="creg_B3047", stance="asks_change"):
    return dbm.add_fact(db, kind="quote", key=(party, text), party_id=party, dossier_id=dossier, tags=[], search=text,
                        payload={"consultation": "Balancing rules (2025)", "party": party, "topic": "a topic",
                                 "stance": stance, "claim": None, "quote": text},
                        source_title=f"{party} response letter", url=f"https://x/{party}", published="2025-07-17",
                        visible_from="2025-07-17")


@pytest.fixture
def made(db, monkeypatch, tmp_path):
    parties.build(db)
    quote(db, "p_centrica", FLEX)
    quote(db, "p_yuso", "We ask Elia to publish the outage schedule earlier in the week.")
    db.commit()
    prompts = []
    monkeypatch.setattr(oc.llm, "predict", lambda party, desc, history, topic, prompt: (
        prompts.append(prompt) or "asks_change", {"model": "fake"}))
    file = tmp_path / "open.json"
    file.write_text(json.dumps(oc.make(db, AS_OF)), encoding="utf-8")
    assert prompts and all("ACER, the EU agency" in p for p in prompts)
    return file


def test_prediction_carries_label_quotes_and_rate(db, made, monkeypatch):
    from fastapi.testclient import TestClient

    from onrecord.surfaces import web

    d = json.loads(made.read_text(encoding="utf-8"))
    assert {p["party"] for p in d["predictions"]} == {"Centrica"} and d["made_at"] == AS_OF
    assert d["predictions"][0]["rests_on"][0] == {"fact": d["predictions"][0]["rests_on"][0]["fact"], "quote": FLEX,
                                                  "source": "p_centrica response letter", "url": "https://x/p_centrica",
                                                  "published": "2025-07-17"}
    assert {(x["party"], x["files"]) for x in d["no_history"]} == {("Yuso", 1)}  # no prediction, and why
    assert oc.load(db, made) == len(d["predictions"]) and oc.load(db, made) == 0  # once
    monkeypatch.setattr(oc, "FILE", made)
    monkeypatch.setenv("QR_SECRET", "s")
    client = TestClient(web.app)
    client.get("/?k=s")
    text = " ".join(client.get("/scoreboard").text.split())
    for s in ("Predicted on 2026-12-09, before any response is public", "<b>PREDICTION</b> Centrica on",
              "<b>asks change</b> · not graded yet", FLEX, "62% (77 of 125) right, against 38% (47 of 125)",
              "No prediction, no past statement on the topic in their responses: Yuso on"):
        assert s in text, s


def test_graded_only_once_the_responses_are_published(db, made):
    oc.load(db, made)
    assert oc.grade(db) == 0  # nothing published on the file yet
    quote(db, "p_centrica", "Centrica supports the open-source model for flexibility needs.", oc.CONSULTATION[
        "dossier"], "supports")
    db.commit()
    assert oc.grade(db) == len(oc.TOPICS)
    assert {r[0] for r in db.execute("SELECT outcome FROM prediction WHERE id LIKE 'open_%'")} == {"wrong"}
