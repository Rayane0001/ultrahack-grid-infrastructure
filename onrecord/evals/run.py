"""Daily evaluation (M2): the fixed set (M1) through `ask`, then Elia's measures computed by script; real questions
re-run at their own instant (M9). One eval_run row per run; the scoreboard reads it.
Dev loop (`onrecord eval --dev [id prefix ...]`): the fixed set plus stretch.yaml, model answers cached on disk,
nothing stored for the scoreboard; prints what the change fixed or broke against the previous dev run."""
import hashlib
import json
import os
import statistics
import time
from dataclasses import replace
from pathlib import Path

import yaml

from onrecord import db as dbm
from onrecord import llm
from onrecord.ask import ask as ask_once
from onrecord.llm import LLMBusy
from onrecord.render import LANGS, word
from onrecord.render.text import plain

QUESTIONS = Path(__file__).with_name("questions.yaml")
STRETCH = Path(__file__).with_name("stretch.yaml")
HAND = Path(__file__).with_name("hand.yaml")
SOURCED = ("fact", "quote", "prediction", "reading")
PACE = 6  # seconds after a question that called the model: its per-minute quota is shared with live questions
LAST = Path("data/eval_dev.json")  # the previous dev run, question by question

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


def holdout(q: dict) -> bool:
    """Half the hand-written set, fixed by a hash of the id, nobody's choice: never looked at while fixing the bot."""
    return int(hashlib.sha1(q["id"].encode()).hexdigest(), 16) % 2 == 1


def questions(dev: bool = False, held: bool = False) -> list[dict]:
    """The fixed set (M1); dev adds the stretch set and the dev half of the hand-written set, which the scoreboard
    never counts; held: the holdout half alone."""
    hand = yaml.safe_load(HAND.read_text(encoding="utf-8"))
    if held:
        return [q for q in hand if holdout(q)]
    return yaml.safe_load(QUESTIONS.read_text(encoding="utf-8")) + (
        yaml.safe_load(STRETCH.read_text(encoding="utf-8")) + [q for q in hand if not holdout(q)] if dev else [])


def check(q: dict, a, brief: bool = False) -> list[str]:
    """What is wrong with one answer against its frozen expectation (empty = right)."""
    def flat(x: str) -> str:  # French writes 2 547,85 with a narrow no-break space; a hand-typed space is the same
        return x.replace("\u202f", " ").replace("\xa0", " ")

    text, wrong = flat(plain(replace(a, read=None))), []  # F14: the reading repeats the question's own names
    if q.get("type") and a.type not in ([q["type"]] if isinstance(q["type"], str) else q["type"]):
        wrong.append(f"understood as {a.type}, expected {q['type']}")
    # an expected item may be a list: any one of them will do (the same fact, said another acceptable way)
    wrong += [f"missing {s!r}" for s in q.get("expect", [])
              if not any(flat(x) in text for x in ([s] if isinstance(s, str) else s))]
    wrong += [f"contains {s!r}" for s in q.get("forbid", []) if flat(s) in text]
    if "kinds" in q and any(line.kind not in q["kinds"] for line in a.lines):
        wrong.append(f"line kinds {[line.kind for line in a.lines]}, expected only {q['kinds']}")
    if q.get("notice") and not any(flat(x).lower() in flat(a.notice or "").lower()
                                   for x in ([q["notice"]] if isinstance(q["notice"], str) else q["notice"])):
        wrong.append(f"notice lacks {q['notice']!r}")
    return wrong + clean(q, a, brief)


def clean(q: dict, a, brief: bool = False) -> list[str]:
    """What no answer may ever show, whatever was asked: bugs a reader sees."""
    body = [x for x in a.lines if x.kind in ("fact", "quote", "prediction")]
    wrong = ["offers the full brief of an answer with nothing in it"] if a.brief_available and not body else []
    if not a.lines and not a.notice:
        wrong.append("empty answer: no line, no notice")
    if q.get("lang") and a.language != q["lang"]:
        wrong.append(f"answered in {a.language}, asked in {q['lang']}")
    if len({x.text for x in a.lines}) < len(a.lines):
        wrong.append("the same line twice")
    if not brief and len(body) > 3:
        wrong.append(f"{len(body)} lines before the full brief (3 at most, F1)")
    return wrong


def _eval(conn, a) -> None:
    conn.execute("UPDATE answer_log SET origin = 'eval' WHERE id = ?", (a.id,))
    conn.commit()


def repeats(first, again) -> int:
    """Elia's novelty measure: items of the second answer already shown in the first (a named product's next unseen
    items are new, not repeats)."""
    shown, before = {f for x in first.lines for f in x.fact_ids}, {word(g, "shown_before") for g in LANGS}
    return sum(1 for x in again.lines if x.kind != "absence" and getattr(x, "why", None) not in before
               and set(x.fact_ids) & shown)


def run(conn, only: list[str] | None = None, dev: bool = False, held: bool = False) -> dict:
    """The scored run (nightly, scoreboard) judges and times the model itself: nothing replayed from the cache (10 Dec
    2026: a run answered from it read 0.0 s). A dev run keeps it."""
    cache = None if dev else os.environ.pop("ONRECORD_LLM_CACHE", None)
    try:
        return _run(conn, only, dev, held)
    finally:
        if cache:
            os.environ["ONRECORD_LLM_CACHE"] = cache


def _run(conn, only: list[str] | None, dev: bool, held: bool) -> dict:
    stamp, failures, seconds, lines, traced, novelty, misses = dbm.now(), [], [], 0, 0, [], []
    results = []  # per question: its outcome, time and length (the benchmark's scorecard reads them)
    dead = {r[0] for r in conn.execute("SELECT url FROM link_check WHERE ok = 0")}
    for q in questions(dev, held):
        if only and q["id"] not in only:
            continue
        user = f"eval:{q['id']}:{stamp}"
        before = llm.paid
        try:
            if q.get("previous"):  # a follow-up: the same reader asked this just before
                ask(q["previous"], conn=conn, user=user, channel="eval", language=q["lang"], as_of=q["as_of"])
            hits = llm.hits
            a = ask(q["q"], conn=conn, user=user, channel="eval", profile=q.get("profile"), language=q["lang"],
                    as_of=q["as_of"])
            timed = a.receipt.seconds if llm.hits == hits else None  # a model call read from the cache took no time
            if timed is not None:
                seconds.append(timed)  # the answer's own time, without any wait for quota
            _eval(conn, a)
            if q.get("type") == "Q1":  # novelty: the same question again at the same instant shows nothing new
                again = ask(q["q"], conn=conn, user=user, channel="eval", profile=q.get("profile"), language=q["lang"],
                            as_of=q["as_of"])
                _eval(conn, again)
                novelty.append(repeats(a, again))
        except Exception as e:
            failures.append({"id": q["id"], "q": q["q"], "wrong": [f"error: {e!r}"[:200]]})
            results.append({"id": q["id"], "outcome": "wrong", "seconds": None, "chars": 0, "lines": 0})
            continue
        finally:
            if llm.paid > before:  # a question answered from the dev cache costs no quota: no pause
                time.sleep(PACE)
        sourced = [x for x in a.lines if x.kind in SOURCED]
        lines += len(sourced)
        traced += sum(1 for x in sourced if x.source and x.source.url and x.source.published
                      and x.source.url not in dead)
        if (wrong := check(q, a)) and q.get("ok_absent") and all(x.kind == "absence" for x in a.lines):
            misses.append(q["id"])  # beyond what the record answers, and said so: not wrong, not right either
            if dev:  # but a miss when the record holds it: listed, so it is looked at, not filed as honest
                print(f"~ {q['id']} (said 'not found'): {'; '.join(wrong)}", flush=True)
        elif dev and not wrong and q.get("expect") and q.get("kinds") != ["absence"] and q.get("type") != "proof" \
                and a.lines and all(x.kind == "absence" for x in a.lines):
            print(f"~ {q['id']}: passed on a 'not found' line alone, look at it", flush=True)
        if wrong and q["id"] not in misses:
            failures.append({"id": q["id"], "q": q["q"], "wrong": wrong} | ({"answer": plain(a)} if dev else {}))
        results.append({"id": q["id"], "outcome": "honest" if q["id"] in misses else "wrong" if wrong else "right",
                        "seconds": timed, "chars": len(plain(a)),
                        "lines": sum(x.kind in ("fact", "quote", "prediction") for x in a.lines)})
    rated = conn.execute("SELECT sum(rating = 'useful'), count(rating) FROM answer_log WHERE origin = 'live'"
                         ).fetchone()
    measures = {
        "questions": len(only or questions(dev, held)), "wrong": len(failures), "honest_not_found": len(misses),
        "traceability": {"lines": lines, "traced": traced},
        "novelty": {"q1_asked_twice": len(novelty), "repeated_items": sum(novelty)},
        "speed": {"median": round(statistics.median(seconds), 1) if seconds else None, "timed": len(seconds),
                  "p95": round(sorted(seconds)[int(0.95 * (len(seconds) - 1))], 1) if seconds else None},
        "relevance": {"useful": rated[0] or 0, "rated": rated[1]},
    }
    if dev:
        return {"measures": measures, "failures": failures, "results": results}
    measures["real"] = rerun_real(conn)
    conn.execute("INSERT INTO eval_run (at, measures, failures) VALUES (?,?,?)",
                 (stamp, json.dumps(measures), json.dumps(failures, ensure_ascii=False)))
    conn.commit()
    dbm.log(conn, "job", f"evaluation: {len(failures)} wrong of {measures['questions']} questions",
            measures=measures)
    return {"measures": measures, "failures": failures}


def rerun_real(conn) -> dict:
    """M9: each real question of the last 24 hours asked again at its own instant; the same lines must come back.
    Q1, "are you sure?" and commands depend on the user's state and are skipped."""
    rows = conn.execute("SELECT id, question, answer FROM answer_log WHERE origin = 'live' AND type NOT IN "
                        "('Q1', 'proof', 'profile', 'digest', 'person') "
                        "AND at >= strftime('%Y-%m-%dT%H:%M:%SZ', ?, '-1 day')",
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


def snapshot(path: str | None = None):
    """An in-memory copy of the database: a measurement run writes its answers there, never in the real one."""
    src, mem = dbm.connect(path), dbm.connect(":memory:")
    src.backup(mem)
    src.close()
    return mem


def diff(ran: list[str], failures: list[dict], path: Path | None = None) -> list[str]:
    """What this dev run fixed or broke against the previous one; then it becomes the previous one."""
    path = path or LAST
    last = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    now = {i: [] for i in ran} | {f["id"]: f["wrong"] for f in failures}
    fixed = [i for i in ran if last.get(i) and not now[i]]
    broken = [i for i in ran if last.get(i) == [] and now[i]]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(last | now, ensure_ascii=False, indent=1), encoding="utf-8")
    return [f"{name}: {', '.join(ids)}" for name, ids in (("FIXED", fixed), ("BROKEN", broken)) if ids]


def main(ids: list[str] = (), dev: bool = False, held: bool = False) -> None:
    dev = dev or held
    only = [q["id"] for q in questions(dev, held) if q["id"].startswith(tuple(ids))] if ids else None
    if ids and not only:
        raise SystemExit(f"no question id starts with {' or '.join(ids)}")
    if dev:
        os.environ.setdefault("ONRECORD_LLM_CACHE", "data/llm_cache")
    t0 = time.monotonic()
    out = run(snapshot() if dev else dbm.connect(), only, dev, held)  # a dev run never writes to the database
    m = out["measures"]
    if held:  # the score only: a failure read here would be fixed for this question, and the holdout would lie
        print(f"holdout: {m['questions'] - m['wrong'] - m['honest_not_found']} right, {m['honest_not_found']} honest "
              f"'not found', {m['wrong']} wrong of {m['questions']}; run {time.monotonic() - t0:.0f} s")
        return
    for f in out["failures"]:
        print(f"- {f['id']}: {'; '.join(f['wrong'])}")
        if ids and "answer" in f:  # a focused dev run shows what was answered instead
            print(f"  Q: {f['q']}", *f["answer"].splitlines(), sep="\n    ")
    if dev:
        print(*diff(only or [q["id"] for q in questions(dev)], out["failures"]), sep="\n")
    print(f"{m['wrong']} wrong, {m['honest_not_found']} honest 'not found' of {m['questions']}; "
          f"traceability {m['traceability']}; novelty {m['novelty']}; "
          + (f"run {time.monotonic() - t0:.0f} s" if dev else f"speed {m['speed']}"))
