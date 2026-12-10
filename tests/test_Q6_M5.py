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
                               "consultations. Files it could have answered: the 7 CREG consultations with letters in "
                               "the record (B2748, B2755, B2992, B3018, B3023, B3047, B3143); it answered 2.")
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


def test_an_off_topic_quote_is_dropped_and_counted(db, monkeypatch):  # live, 10 Dec: Annex 12.D, an mFRR file
    positions.load(db)
    a, _ = q6(db, monkeypatch, "Centrica", "new imbalance price formula")
    assert [line.kind for line in a.lines] == ["absence"] and a.receipt.lines_rejected == 1
    assert "Annex 12.D" not in str(a.lines)


def test_both_baselines_shown(db, monkeypatch):
    positions.load(db)
    a, _ = q6(db, monkeypatch, "Febeliec", "aFRR activation strategy")
    assert "against 38% for \"same as usual\" and 55% for the same model without the party's history" in a.lines[0].text


def test_the_analysis_reads_the_same_selection(db, monkeypatch):  # live: two predictions, one off-topic quote
    positions.load(db)
    prompts = []

    def call(step, prompt, schema):
        meta = {"provider": "fake", "model": step, "seconds": 0, "input_tokens": 1, "output_tokens": 1}
        prompts.append(prompt)
        if step == "understand":
            return understood("Q6", party="Febeliec", topic="aFRR activation strategy"), meta
        if step == "predict":
            return {"stance": "asks_change"}, meta
        return {"position": "Expect a request for changes.", "confidence": "low", "least_sure": "", "points": []}, meta

    monkeypatch.setattr(llm, "call", call)
    a = ask("How is Febeliec likely to react to the aFRR activation strategy? Your analysis?", conn=db, as_of=AS_OF)
    shown = [x for x in a.lines if x.kind == "quote"]
    advise = prompts[-1]
    assert a.analysis and a.lines[0].text.split(" Read by")[0] in advise  # the prediction itself is read
    assert all(x.text in advise for x in shown)
    assert "Febeliec remains very much worried by Elia" not in advise  # B2748, LFC block agreement: another file
