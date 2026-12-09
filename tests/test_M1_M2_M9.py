"""Evaluation: the fixed question set (M1), the daily run and its measures (M2), real questions re-run (M9)."""
import json
from collections import Counter

import pytest

from onrecord.evals import run
from tests.fakes import fake_handler, fake_llm, understood

Q = {"id": "t1", "type": "Q2", "lang": "en", "as_of": "2026-11-12T12:00:00Z", "q": "Why the spike?"}


def test_question_set_shape():  # M1
    qs = run.questions()
    assert len(qs) >= 36 and len({q["id"] for q in qs}) == len(qs)
    types = Counter(q.get("type") for q in qs if not q.get("trap"))
    assert all(types[f"Q{n}"] >= 6 for n in range(1, 7))
    assert sum(1 for q in qs if q.get("trap")) >= 6
    assert set(Counter(q["lang"] for q in qs)) == {"en", "fr", "nl", "de"}
    for q in qs:
        assert {"id", "lang", "as_of", "added", "q"} <= set(q), q["id"]
        assert q.get("expect") or "kinds" in q or q.get("forbid") or q.get("type"), f"{q['id']} has nothing to check"


def test_run_stores_measures_and_failures(db, monkeypatch):  # M2
    rows = fake_handler(monkeypatch, db)
    db.commit()
    monkeypatch.setattr(run, "PACE", 0)
    monkeypatch.setattr(run, "questions", lambda: [Q | {"expect": ["Unit loss 100 MW"]},
                                                   Q | {"id": "t2", "expect": ["not in any answer"]}])
    fake_llm(monkeypatch, understood(), understood(), choose=[rows[0]["id"]])
    out = run.run(db)
    m = out["measures"]
    assert m["questions"] == 2 and m["wrong"] == 1 and out["failures"][0]["id"] == "t2"
    assert m["traceability"]["lines"] == m["traceability"]["traced"] > 0
    assert m["speed"]["median"] is not None
    stored = db.execute("SELECT measures, failures FROM eval_run").fetchone()
    assert json.loads(stored["measures"]) == m and json.loads(stored["failures"])[0]["id"] == "t2"
    assert {r[0] for r in db.execute("SELECT DISTINCT origin FROM answer_log")} == {"eval"}  # kept apart (M9)


def test_check_flags_wrong_type_kind_and_forbidden(db, monkeypatch):  # M2 accuracy
    rows = fake_handler(monkeypatch, db)
    db.commit()
    fake_llm(monkeypatch, understood("Q4"), choose=[rows[0]["id"]])
    from onrecord.ask import ask
    a = ask("Why the spike?", conn=db, user="u", channel="eval", as_of=Q["as_of"])
    wrong = run.check(Q | {"kinds": ["absence"], "forbid": ["Unit loss"]}, a)
    assert len(wrong) == 3


def test_real_questions_rerun_at_their_instant(db, monkeypatch):  # M9
    rows = fake_handler(monkeypatch, db)
    db.commit()
    fake_llm(monkeypatch, understood(), understood(), choose=[rows[0]["id"]])
    from onrecord.ask import ask
    a = ask("Why the spike?", conn=db, user="web:1", channel="web", as_of=Q["as_of"])
    assert db.execute("SELECT origin FROM answer_log WHERE id = ?", (a.id,)).fetchone()[0] == "live"
    assert run.rerun_real(db) == {"rerun": 1, "same": 1, "differ": [], "errors": []}
    fake_llm(monkeypatch, understood(), understood(), choose=[rows[0]["id"]])
    db.execute("UPDATE answer_log SET at = '2026-12-07T20:00:00Z'")  # asked yesterday evening, run tonight
    db.commit()
    monkeypatch.setattr(run.dbm, "now", lambda: "2026-12-08T01:00:00Z")
    assert run.rerun_real(db)["rerun"] == 1
    monkeypatch.setattr(run.dbm, "now", lambda: "2026-12-09T01:00:00Z")
    assert run.rerun_real(db)["rerun"] == 0


def test_scoreboard_page(db, monkeypatch):  # M3, O2
    from fastapi.testclient import TestClient

    from onrecord.facts import alerts, positions
    from onrecord.surfaces import web

    positions.load(db)
    run.dbm.log(db, "job", "cycle: 1 sources collected, 0 failed", collected=["x"], failed=[], seconds=4.0)
    measures = {"questions": 42, "wrong": 1, "traceability": {"lines": 97, "traced": 97},
                "novelty": {"q1_asked_twice": 6, "repeated_items": 0}, "speed": {"median": 2.3, "p95": 5.7},
                "relevance": {"useful": 0, "rated": 0}, "real": {"rerun": 2, "same": 2, "differ": []}}
    db.execute("INSERT INTO eval_run (at, measures, failures) VALUES (?,?,?)", ("2026-12-07T02:00:00Z",
               json.dumps(measures | {"wrong": 2}), json.dumps([
                   {"id": "trap-x", "q": "Q?", "wrong": ["missing 'y'"]},
                   {"id": "q-quota", "q": "Q2?", "wrong": ["error: LLMError('NVIDIA API 429')"]}])))
    db.execute("INSERT INTO alert (id, kind, at, outcome) VALUES ('a1', 'spike', '2026-12-07T10:00:00Z', 'right')")
    db.commit()
    monkeypatch.setattr(alerts, "MODEL", alerts.MODEL.with_name("absent.pkl"))
    monkeypatch.setenv("QR_SECRET", "s")
    client = TestClient(web.app)
    client.get("/?k=s")
    text = " ".join(client.get("/scoreboard").text.split())
    for s in ("1 wrong, 1 not answered (error, listed below) of 42", "2 failed, listed above",
              "100% (97 of 97)", "median 2.3 s", "trap-x", "334 of 340", "100% (1 of 1) right",
              "model not trained on this server", "11% within 90 minutes", "12 of 64", "needs a person",
              "median 4.0 s", "46.41 USD a month"):
        assert s in text, s


def test_a_failing_rerun_is_counted_not_fatal(db, monkeypatch):  # M9
    db.execute("INSERT INTO answer_log (at, question, type, answer) VALUES (?, 'q', 'Q2', ?)",
               (run.dbm.now(), json.dumps({"language": "en", "as_of": Q["as_of"], "lines": []})))
    db.commit()

    def boom(*a, **kw):
        raise RuntimeError("429")

    monkeypatch.setattr(run, "ask", boom)
    out = run.rerun_real(db)
    assert out["rerun"] == 1 and out["same"] == 0 and "429" in out["errors"][0]["error"]


def test_over_quota_the_run_waits_and_asks_again(db, monkeypatch):  # M2
    calls = []

    def flaky(question, **kw):
        calls.append(question)
        if len(calls) == 1:
            raise run.LLMBusy("NVIDIA API 429")
        return "answer"

    monkeypatch.setattr(run, "ask_once", flaky)
    monkeypatch.setattr(run, "WAIT_BUSY", (0,))
    assert run.ask("Why?") == "answer" and len(calls) == 2
    monkeypatch.setattr(run, "ask_once", lambda *a, **k: (_ for _ in ()).throw(run.LLMBusy("429")))
    with pytest.raises(run.LLMBusy):  # still refused after the waits: the question is listed as not answered
        run.ask("Why?")
