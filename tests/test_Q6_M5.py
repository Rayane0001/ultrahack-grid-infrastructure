"""Q6: likely stance marked as a prediction, with the closest quotes and the measured rate, logged in the ledger (M5);
no precedent: "no prior position found". M5: the replay of the last 4 consultations recovers 77 of 125."""
import pytest
from fakes import fake_llm, understood

from onrecord import llm
from onrecord.ask import ask
from onrecord.facts import positions, predictions

AS_OF = "2026-11-12T12:00:00Z"


def q6(db, monkeypatch, party, topic, stance="asks_change"):
    calls = fake_llm(monkeypatch, understood("Q6", party=party, topic=topic), predict=stance)
    return ask(f"How is {party} likely to react to {topic}?", conn=db, as_of=AS_OF), calls


def test_prediction_with_quotes_rate_and_ledger(db, monkeypatch):
    positions.load(db)
    a, calls = q6(db, monkeypatch, "Febeliec", "aFRR activation strategy")
    pred = a.lines[0]
    assert pred.kind == "prediction" and pred.text.startswith('Febeliec, on "aFRR activation strategy": likely asks '
                                                              "for a change.")
    assert "right 62% of the time on 125 past topics, against 38%" in pred.text
    assert [line.kind for line in a.lines[1:]] == ["quote", "quote"] and a.receipt.lines_rejected == 0
    assert "<untrusted>aFRR activation strategy</untrusted>" in calls["prompts"][-1]
    row = db.execute("SELECT party_id, stance, outcome FROM prediction").fetchone()
    assert tuple(row) == ("p_febeliec", "asks_change", None)


def test_no_precedent(db, monkeypatch):
    positions.load(db)
    a, _ = q6(db, monkeypatch, "Yuso", "hydrogen pipelines")
    assert [line.kind for line in a.lines] == ["absence"]
    assert a.lines[0].text == ("No prior position found: Yuso said nothing on hydrogen pipelines in its letters to 2 "
                               "consultations.")
    assert db.execute("SELECT count(*) FROM prediction").fetchone()[0] == 0


def test_model_output_outside_schema_rejected(monkeypatch):
    monkeypatch.setattr(llm, "call", lambda *a: ({"stance": "will sue Elia for 5 MEUR"}, {}))
    with pytest.raises(llm.LLMError):
        llm.predict("FEBEG", "a federation", [], "x")


def test_replay_of_last_four_consultations(db):
    assert predictions.replay(db) == {"right": 77, "total": 125}
    assert predictions.rates(db)["replay"] == {"logged": 125, "right": 77, "graded": 125}


def test_same_question_twice_in_one_second(db, monkeypatch):  # found by `eval --bench`: the second ask crashed
    positions.load(db)
    monkeypatch.setattr(predictions.dbm, "now", lambda: "2026-11-12T12:00:00Z")
    for _ in range(2):
        a, _ = q6(db, monkeypatch, "Febeliec", "aFRR activation strategy")
        assert a.lines[0].kind == "prediction"
    assert db.execute("SELECT count(*) FROM prediction").fetchone()[0] == 1
