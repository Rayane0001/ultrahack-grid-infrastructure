"""The benchmark: every written question (fixed set, stretch, hand-written dev and holdout) through the real chain,
one scorecard by kind of question, dev beside holdout, and the trend since the previous runs.
`onrecord eval --bench [id prefix ...]`. Model answers are cached (ONRECORD_LLM_CACHE): a rerun costs only the
questions a change altered. Dev failures are printed with the answer; holdout failures never are."""
import json
import os
import re
import statistics
import subprocess
import time
from collections import defaultdict
from pathlib import Path

from onrecord import llm
from onrecord.evals import run

HISTORY = Path("data/eval_history.jsonl")
KINDS = {  # id token -> what a reader would call it
    "q1": "What's new", "q2": "Price events", "q3": "Regulatory files", "q4": "Meeting prep",
    "q5": "Who supports, who opposes", "q6": "Likely reaction", "fu": "Follow-ups", "v": "Vague questions",
    "y": "Over a year or month", "c": "Counts and rankings", "t": "Are you sure?", "p": "Pushback",
    "b": "Invention bait", "r": "Risks and outlook", "d": "Definitions", "l": "Greetings, noise, rambling",
    "x": "Out of scope", "trap": "Traps", "w": "Daily work", "s": "Conversation",
}
SHARE_GAP = 10  # points of dev over holdout that suggest fixes fit the dev questions, not questions in general


def kind(qid: str) -> str:
    token = re.match(r"(?:[hx]-)?([a-z]+\d?)", qid).group(1)
    return KINDS.get(token, token)


def pct(ok: int, n: int) -> str:
    return f"{100 * ok / n:.0f}%" if n else "-"


def scorecard(results: dict[str, list[dict]]) -> dict:
    """{kind: {split: {right, honest, wrong}}} plus ALL."""
    card = defaultdict(lambda: {s: {"right": 0, "honest": 0, "wrong": 0} for s in results})
    for split, rs in results.items():
        for r in rs:
            for k in (kind(r["id"]), "ALL"):
                card[k][split][r["outcome"]] += 1
    return dict(card)


def show(card: dict, results: dict[str, list[dict]], seconds: float) -> None:
    print(f"{'':28}{'dev (fix on these)':>26}   {'holdout (never read)':>26}")
    print(f"{'kind of question':28}{'right':>10}{'not found':>10}{'wrong':>6}   {'right':>10}{'not found':>10}"
          f"{'wrong':>6}")
    for k in sorted(card, key=lambda k: (k == "ALL", k)):
        if k == "ALL":
            print("-" * 88)
        row = f"{k:28}"
        for split in ("dev", "holdout"):
            c = card[k].get(split, {"right": 0, "honest": 0, "wrong": 0})
            n = sum(c.values())
            row += (f"{c['right']:>4}/{n:<3}{pct(c['right'], n):>4}{c['honest']:>9}{c['wrong']:>7}   " if n
                    else f"{'':>29}   ")
        print(row)
    rs = [r for split in results.values() for r in split]
    times = sorted(r["seconds"] for r in rs if r["seconds"] is not None)
    short = sum(r["lines"] <= 3 for r in rs)
    if times:
        p95 = times[int(.95 * (len(times) - 1))]
        print(f"\nPleasant to use: answer in {statistics.median(times):.1f} s (median), {p95:.1f} s (p95), "
              f"{times[-1]:.1f} s (slowest), a cached model call counting 0 s; {pct(short, len(rs))} with 3 lines "
              f"or fewer; median answer "
              f"{statistics.median(r['chars'] for r in rs):.0f} characters. Run {seconds:.0f} s.")
    d, h = card["ALL"].get("dev"), card["ALL"].get("holdout")
    if d and h and sum(d.values()) and sum(h.values()):
        gap = 100 * d["right"] / sum(d.values()) - 100 * h["right"] / sum(h.values())
        if gap > SHARE_GAP:
            print(f"Warning: dev is {gap:.0f} points above holdout: recent fixes may fit the dev questions only.")


def trend(card: dict) -> None:
    """Append this run to the history and say what moved since the last comparable one."""
    past = [json.loads(x) for x in HISTORY.read_text(encoding="utf-8").splitlines()] if HISTORY.exists() else []
    now = {"at": time.strftime("%Y-%m-%d %H:%M"), "model": llm.model("understand"),
           "commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True
                                    ).stdout.strip(),
           "all": card["ALL"]}
    last = next((p for p in reversed(past) if p["model"] == now["model"]), None)
    if last:
        moves = []
        for split in ("dev", "holdout"):
            a, b = last["all"].get(split), now["all"].get(split)
            if a and b and sum(a.values()) and sum(b.values()):
                moves.append(f"{split} {pct(a['right'], sum(a.values()))} -> {pct(b['right'], sum(b.values()))}")
        print(f"Since {last['at']} ({last['commit']}): {', '.join(moves)}")
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    with HISTORY.open("a") as f:
        f.write(json.dumps(now) + "\n")


def main(ids: list[str] = ()) -> None:
    os.environ.setdefault("ONRECORD_LLM_CACHE", "data/llm_cache")
    t0, conn, results, failures = time.monotonic(), run.snapshot(), {}, []
    for split, held in (("dev", False), ("holdout", True)):
        only = [q["id"] for q in run.questions(not held, held) if q["id"].startswith(tuple(ids))] if ids else None
        if only == []:
            continue
        out = run.run(conn, only, dev=True, held=held)
        results[split] = out["results"]
        failures += [] if held else out["failures"]
    if not results:
        raise SystemExit(f"no question id starts with {' or '.join(ids)}")
    card = scorecard(results)
    for f in failures:
        print(f"- {f['id']} ({kind(f['id'])}): {f['q']}\n    wrong: {'; '.join(f['wrong'])}")
        print(*("    | " + x for x in (f.get("answer") or "").splitlines()[:4]), sep="\n")
    print(*run.diff([r["id"] for r in results.get("dev", [])], failures), sep="\n")
    print()
    show(card, results, time.monotonic() - t0)
    if not ids:  # only a full run is comparable with the previous ones
        trend(card)
