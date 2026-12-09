"""Daily evaluation (M2): the fixed set (M1) through `ask`, then Elia's measures computed by script; real questions
re-run at their own instant (M9). One eval_run row per run; the scoreboard reads it."""
import json
import statistics
import time
from pathlib import Path

import yaml

from onrecord import db as dbm
from onrecord.ask import ask as ask_once
from onrecord.llm import LLMBusy
from onrecord.render.text import plain

QUESTIONS = Path(__file__).with_name("questions.yaml")
SOURCED = ("fact", "quote", "prediction", "reading")
PACE = 6  # seconds between questions: the model API's per-minute quota is shared with live questions

WAIT_BUSY = (60, 120)  # seconds


def ask(*args, **kw):
    """Over quota, the run waits and asks the question again instead of counting it lost: it measures answers, and
    nobody is waiting for this one."""
    for wait in (*WAIT_BUSY, None):
        try:
            return ask_once(*args, **kw)
        except LLMBusy:
            if wait is None:
                raise
            time.sleep(wait)


def questions() -> list[dict]:
    return yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))


def check(q: dict, a) -> list[str]:
    """What is wrong with one answer against its frozen expectation (empty = right)."""
    text, wrong = plain(a), []
    if q.get("type") and a.type != q["type"]:
        wrong.append(f"understood as {a.type}, expected {q['type']}")
    wrong += [f"missing {s!r}" for s in q.get("expect", []) if s not in text]
    wrong += [f"contains {s!r}" for s in q.get("forbid", []) if s in text]
    if "kinds" in q and any(line.kind not in q["kinds"] for line in a.lines):
        wrong.append(f"line kinds {[line.kind for line in a.lines]}, expected only {q['kinds']}")
    if q.get("notice") and q["notice"] not in (a.notice or ""):
        wrong.append(f"notice lacks {q['notice']!r}")
    return wrong


def _eval(conn, a) -> None:
    conn.execute("UPDATE answer_log SET origin = 'eval' WHERE id = ?", (a.id,))
    conn.commit()


def run(conn, only: list[str] | None = None) -> dict:
    stamp, failures, seconds, lines, traced, novelty = dbm.now(), [], [], 0, 0, []
    dead = {r[0] for r in conn.execute("SELECT url FROM link_check WHERE ok = 0")}
    for q in questions():
        if only and q["id"] not in only:
            continue
        user = f"eval:{q['id']}:{stamp}"
        time.sleep(PACE)
        try:
            a = ask(q["q"], conn=conn, user=user, channel="eval", profile=q.get("profile"), language=q["lang"],
                    as_of=q["as_of"])
            seconds.append(a.receipt.seconds)  # the answer's own time, without any wait for quota
            _eval(conn, a)
            if q.get("type") == "Q1":  # novelty: the same question again at the same instant shows nothing new
                again = ask(q["q"], conn=conn, user=user, channel="eval", language=q["lang"], as_of=q["as_of"])
                _eval(conn, again)
                novelty.append(sum(1 for x in again.lines if x.kind != "absence"))
        except Exception as e:
            failures.append({"id": q["id"], "q": q["q"], "wrong": [f"error: {e!r}"[:200]]})
            continue
        sourced = [x for x in a.lines if x.kind in SOURCED]
        lines += len(sourced)
        traced += sum(1 for x in sourced if x.source and x.source.url and x.source.published
                      and x.source.url not in dead)
        if wrong := check(q, a):
            failures.append({"id": q["id"], "q": q["q"], "wrong": wrong})
    rated = conn.execute("SELECT sum(rating = 'useful'), count(rating) FROM answer_log WHERE origin = 'live'"
                         ).fetchone()
    measures = {
        "questions": len(only or questions()), "wrong": len(failures),
        "traceability": {"lines": lines, "traced": traced},
        "novelty": {"q1_asked_twice": len(novelty), "repeated_items": sum(novelty)},
        "speed": {"median": round(statistics.median(seconds), 1) if seconds else None,
                  "p95": round(sorted(seconds)[int(0.95 * (len(seconds) - 1))], 1) if seconds else None},
        "relevance": {"useful": rated[0] or 0, "rated": rated[1]},
        "real": rerun_real(conn),
    }
    conn.execute("INSERT INTO eval_run (at, measures, failures) VALUES (?,?,?)",
                 (stamp, json.dumps(measures), json.dumps(failures, ensure_ascii=False)))
    conn.commit()
    dbm.log(conn, "job", f"evaluation: {len(failures)} wrong of {measures['questions']} questions",
            measures=measures)
    return {"measures": measures, "failures": failures}


def rerun_real(conn) -> dict:
    """M9: each real question of the last 24 hours asked again at its own instant; the same lines must come back.
    Q1 and commands depend on the user's state and are skipped."""
    rows = conn.execute("SELECT id, question, answer FROM answer_log WHERE origin = 'live' AND type NOT IN "
                        "('Q1', 'profile', 'digest', 'person') AND at >= strftime('%Y-%m-%dT%H:%M:%SZ', ?, '-1 day')",
                        (dbm.now(),)).fetchall()  # the run is at night: "today" would hold almost nothing
    same, differ, errors = 0, [], []
    for r in rows:
        old = json.loads(r["answer"])
        try:
            new = ask(r["question"], conn=conn, channel="eval", language=old["language"], as_of=old["as_of"])
        except Exception as e:
            errors.append({"id": r["id"], "error": repr(e)[:200]})
            continue
        _eval(conn, new)
        if [x["text"] for x in old["lines"]] == [x.text for x in new.lines]:
            same += 1
        else:
            differ.append(r["id"])
    return {"rerun": len(rows), "same": same, "differ": differ, "errors": errors}


def main() -> None:
    out = run(dbm.connect())
    m = out["measures"]
    print(f"{m['wrong']} wrong of {m['questions']}; traceability {m['traceability']}; novelty {m['novelty']}; "
          f"speed {m['speed']}")
    for f in out["failures"]:
        print(f"- {f['id']}: {'; '.join(f['wrong'])}")
