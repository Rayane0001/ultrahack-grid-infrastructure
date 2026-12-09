"""Stand-ins for the model and for question handlers, so the chain is tested offline and deterministically."""
from onrecord import ask as askm
from onrecord import db as dbm
from onrecord import llm
from onrecord.answer import Searched
from onrecord.questions import Candidates, item
from onrecord.render import mw, t

AS_OF = "2026-11-12T12:00:00Z"
SEARCHED = Searched(["ods134", "ods202"], "2024-05-22", "2026-11-12", 42)


def understood(qtype="Q2", party=None, topic=None, follow_up=False, language="en", country="BE", metric=None,
               fuel=None):
    return {"type": qtype, "party": party, "topic": topic, "period_from": None, "period_to": None,
            "language": language, "follow_up": follow_up, "country": country, "metric": metric, "fuel": fuel}


def fake_llm(monkeypatch, *answers, choose=None, predict=None, file=None):
    """answers: successive understand outputs; choose: fact-id list the model returns (unvalidated); predict: stance;
    file: the regulatory file id it picks (Q3)."""
    calls = {"understand": list(answers), "choose": 0, "prompts": []}

    def call(step, prompt, schema):
        calls["prompts"].append(prompt)
        meta = {"provider": "fake", "model": step, "seconds": 0, "input_tokens": 10, "output_tokens": 5}
        if step == "understand":
            return calls["understand"].pop(0), meta
        if step == "predict":
            return {"stance": predict}, meta
        if step == "file":
            return {"file": file}, meta
        calls["choose"] += 1
        return {"lines": [{"fact_id": i} for i in choose], "reading": None}, meta

    monkeypatch.setattr(llm, "call", call)
    return calls


def facts(db, n):
    out = []
    for i in range(n):
        fid = dbm.add_fact(db, kind="measure", source_title="Elia Open Data ods202", url=f"https://x/{i}",
                           published="2026-11-09T17:56:00Z", first_seen="2026-11-09T17:56:00Z",
                           visible_from="2026-11-09T17:56:00Z", payload={"mw": 100 * (i + 1)}, key=i,
                           search=f"outage unit {i}")
        out.append(dbm.visible(db, AS_OF, "id = ?", (fid,))[0])
    return out


def fake_handler(monkeypatch, db, n=5, seen=None):
    rows = facts(db, n)

    def search(conn, u, as_of, profile):
        if seen is not None:
            seen.append(u)
        items = []
        for f in rows:
            text, allowed = t("en", "stale", source=f"Unit loss {mw(f['payload']['mw'], 'en')}", since="now")
            items.append(item(f, text, allowed, source_name="ods202"))
        return Candidates(items, SEARCHED)

    monkeypatch.setattr(askm, "handler", lambda qtype: search)
    return rows
