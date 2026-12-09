"""V12: every production answer of the last day audited at night, line by line (`bulk.audit`): persons named, quotes
not word for word in their document, links that the nightly check found dead. The scoreboard sums the nights."""
import json
from datetime import UTC, datetime, timedelta

from onrecord import db as dbm
from onrecord.answer import Answer
from onrecord.evals.bulk import audit
from onrecord.facts import parties

FOUND = {"person": ("names a person",), "quote": ("word for word", "differs from the stored quote")}


def nightly(conn, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    since, until = ((now - timedelta(days=d)).strftime("%Y-%m-%dT%H:%M:%SZ") for d in (1, 0))
    names, dead = parties.names(conn), {r[0] for r in conn.execute("SELECT url FROM link_check WHERE ok = 0")}
    out = {"since": since, "answers": 0, "person": [], "quote": [], "dead_link": [], "unreadable": []}
    for r in conn.execute("SELECT id, answer FROM answer_log WHERE origin = 'live' AND at >= ? AND at < ? ORDER BY id",
                          (since, until)):
        try:
            a = Answer.from_dict(json.loads(r["answer"]))
        except (TypeError, KeyError, ValueError):  # an answer logged in an older shape: counted, never skipped
            out["unreadable"].append(r["id"])
            continue
        out["answers"] += 1
        found = audit(conn, a, names)
        for key, marks in FOUND.items():
            if any(m in f for f in found for m in marks):
                out[key].append(r["id"])
        if any(x.source and x.source.url in dead for x in a.lines):
            out["dead_link"].append(r["id"])
    dbm.log(conn, "eval", f"V12 audit: {len(out['person'])} of {out['answers']} production answers name a person",
            **out)
    return out


def totals(conn) -> dict | None:
    """Every night summed: the answers audited and those that failed each check, since the first audit."""
    nights = [json.loads(r[0]) for r in conn.execute("SELECT data FROM journal WHERE kind = 'eval' AND "
                                                     "text LIKE 'V12 audit:%' ORDER BY id")]
    if not nights:
        return None
    return {"since": nights[0]["since"], "nights": len(nights), "answers": sum(n["answers"] for n in nights),
            **{k: [i for n in nights for i in n[k]] for k in ("person", "quote", "dead_link", "unreadable")}}
