"""Evaluation: the fixed question set (M1), the daily run and its measures (M2), real questions re-run (M9)."""
import json
import os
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
    extra = run.questions(dev=True)[len(qs):]  # the stretch set stays apart: dev runs only
    assert extra and all(q["id"].startswith(("x-", "h-")) and {"lang", "as_of", "q"} <= set(q) for q in extra)


def test_run_stores_measures_and_failures(db, monkeypatch):  # M2
    rows = fake_handler(monkeypatch, db)
    db.commit()
    monkeypatch.setattr(run, "PACE", 0)
    monkeypatch.setattr(run, "questions", lambda *a: [Q | {"expect": ["Unit loss 100 MW"]},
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


def test_dev_run_caches_the_model_and_stays_off_the_scoreboard(db, monkeypatch, tmp_path, capsys):
    from onrecord import llm

    rows, paid = fake_handler(monkeypatch, db), []
    db.commit()
    monkeypatch.setattr(run, "questions", lambda *a: [Q | {"expect": ["Unit loss 100 MW"]}])
    monkeypatch.setattr(run, "LAST", tmp_path / "last.json")
    monkeypatch.setattr(run, "PACE", 0)
    monkeypatch.setattr(run, "snapshot", lambda: db)
    monkeypatch.setenv("ONRECORD_LLM", "nvidia")
    monkeypatch.setenv("NVIDIA_API_KEY", "x")
    monkeypatch.setenv("ONRECORD_LLM_CACHE", str(tmp_path / "cache"))

    def provider(step, prompt, schema):
        paid.append(step)
        return (understood() if step == "understand" else {"lines": [{"fact_id": rows[0]["id"]}], "reading": None},
                {"input_tokens": 1, "output_tokens": 1})

    monkeypatch.setattr(llm, "_compatible", provider)
    run.main(dev=True)
    assert paid == ["understand", "choose"] and "0 wrong, 0 honest 'not found' of 1" in capsys.readouterr().out
    monkeypatch.setattr(run, "questions", lambda *a: [Q | {"expect": ["not in any answer"]}])
    monkeypatch.setattr(run.dbm, "now", lambda: "2026-12-08T12:00:00Z")  # a later run: a new user, no previous question
    run.main(["t"], dev=True)
    assert paid == ["understand", "choose"]  # same prompts: answered from disk
    out = capsys.readouterr().out
    assert "BROKEN: t1" in out and "Unit loss 100 MW" in out  # a focused run shows the failing answer
    assert db.execute("SELECT count(*) FROM eval_run").fetchone()[0] == 0
    monkeypatch.setattr(run.dbm, "now", lambda: "2026-12-08T13:00:00Z")
    speed = run.run(db, dev=True)["measures"]["speed"]
    assert speed == {"median": None, "p95": None, "timed": 0}  # every call from disk: no time to read (10 Dec: 0.0 s)
    monkeypatch.setattr(run.dbm, "now", lambda: "2026-12-08T14:00:00Z")
    speed = run.run(db)["measures"]["speed"]  # the scored run asks the model itself, cache or not
    assert paid[2:] == ["understand", "choose"] and speed["timed"] == 1
    assert os.environ["ONRECORD_LLM_CACHE"] == str(tmp_path / "cache")  # given back to live answers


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
    db.execute("UPDATE answer_log SET type = 'proof'")  # "are you sure?" checks the answer before it: not re-run alone
    assert run.rerun_real(db)["rerun"] == 0
    db.execute("UPDATE answer_log SET type = 'Q2'")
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
    db.execute("INSERT INTO alert (id, kind, at, outcome, payload) VALUES ('a1', 'spike', '2026-12-07T10:00:00Z', "
               "'right', ?)", (json.dumps({"quarter": "2026-12-07T10:00:00Z", "precision": 0.84, "test_alerts": 1631,
                                           "test_from": "2026-01-01", "test_to": "2026-12-06", "peak": 412.5,
                                           "peak_at": "2026-12-07T10:30:00Z", "limit": 281.27}),))
    db.commit()
    monkeypatch.setattr(alerts, "MODEL", alerts.MODEL.with_name("absent.pkl"))
    monkeypatch.setenv("QR_SECRET", "s")
    client = TestClient(web.app)
    client.get("/?k=s")
    text = " ".join(client.get("/scoreboard").text.split())
    for s in ("1 wrong, 1 not answered (error, listed below) of 42", "2 failed, listed above",
              "100% (97 of 97)", "median 2.3 s", "trap-x", "334 of 340", "100% (1 of 1) right",
              "model not trained on this server", "11% within 90 minutes", "12 of 64", "needs a person",
              "median 4.0 s", "46.41 USD a month", "Right.</b> Alert: price spike risk from 7 December 2026, 11:00",
              "highest imbalance price 412.50 EUR/MWh in the quarter-hour of 7 December 2026, 11:30"):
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


def test_hand_set_and_its_holdout():  # hand.yaml: half hidden by a hash, every question with something to check
    dev = [q for q in run.questions(dev=True) if q["id"].startswith("h-")]
    held = run.questions(held=True)
    assert dev and held and not {q["id"] for q in dev} & {q["id"] for q in held}
    for q in dev + held:
        assert {"id", "lang", "as_of", "q", "read"} <= set(q), q["id"]
        assert q.get("expect") or "kinds" in q or q.get("forbid") or q.get("notice"), f"{q['id']} has nothing to check"


def test_novelty_counts_items_shown_twice_only():  # M2: the next unseen items of a named product are not repeats
    from types import SimpleNamespace as N
    first = N(lines=[N(kind="fact", fact_ids=["a"]), N(kind="fact", fact_ids=["b"])])
    assert run.repeats(first, N(lines=[N(kind="fact", fact_ids=["c"]), N(kind="absence", fact_ids=[])])) == 0
    assert run.repeats(first, N(lines=[N(kind="fact", fact_ids=["b"]), N(kind="fact", fact_ids=["d"])])) == 1
    marked = N(kind="fact", fact_ids=["a"], why="already shown to you: not new")  # shown again, said not new
    assert run.repeats(first, N(lines=[marked])) == 0


def test_scoreboard_compares_the_spike_model_with_its_baselines(db, monkeypatch, tmp_path):  # M3, P1
    import pickle

    from fastapi.testclient import TestClient

    from onrecord.facts import alerts, positions
    from onrecord.surfaces import web

    positions.load(db)
    db.commit()
    m = {"precision": 0.842, "baseline": 0.713, "chance": 0.13, "calm": 0.372, "calm_baseline": 0.321,
         "calm_chance": 0.065, "alerts": 1631, "test_from": "2026-01-01", "test_to": "2026-12-06"}
    monkeypatch.setattr(alerts, "MODEL", tmp_path / "spike_model.pkl")
    alerts.MODEL.write_bytes(pickle.dumps(m))
    monkeypatch.setenv("QR_SECRET", "s")
    client = TestClient(web.app)
    client.get("/?k=s")
    text = " ".join(client.get("/scoreboard").text.split())
    assert ("84% of 1631 alerts right, against 71% for alerting whenever prices were already high in the last hour, "
            "with as many alerts, and 13% for a quarter-hour picked at random") in text
    assert "no top-5% price in the last hour): 37% right, against 32% and 6%" in text
