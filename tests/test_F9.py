"""F9: receipt under every answer; its numbers match the journal and the answer log."""
import json

from fakes import AS_OF, facts, fake_llm, understood

from onrecord import ask as askm
from onrecord.answer import Searched
from onrecord.questions import Candidates, item
from onrecord.verify import fill


def test_receipt_matches_journal(db, monkeypatch):
    good, bad = facts(db, 2)
    db.execute("INSERT INTO doc (id, text) VALUES ('d1', 'We support the change. It lowers costs by 5 %.')")
    q = facts(db, 3)[2]
    q["kind"], q["payload"] = "quote", {"quote": "It lowers costs by 5 %.", "doc_id": "d1"}

    def search(conn, u, as_of, profile):
        text, allowed = fill("Unit lost {mw} MW at {t}.", mw="1,030", t="18:54")
        return Candidates([item(good, text, allowed),
                           item(bad, "Unit lost 2,000 MW.", []),  # figure with no origin: rejected (V2)
                           item(q, 'FEBEG: "It lowers costs by 5 %."', ['"It lowers costs by 5 %."'], kind="quote")],
                          Searched(["ods202"], "2024-05-22", "2026-11-12", 3))

    monkeypatch.setattr(askm, "handler", lambda qtype: search)
    fake_llm(monkeypatch, understood())
    a = askm.ask("What happened?", conn=db, as_of=AS_OF)
    r = a.receipt
    assert (r.lines_rejected, r.quotes_verified, r.figures_recomputed, r.links_ok) == (1, 1, 3, 2)
    assert r.sources == ["Elia Open Data ods202"] and r.seconds >= 0
    log = db.execute("SELECT rejected, answer FROM answer_log").fetchone()
    assert len(json.loads(log["rejected"])) == r.lines_rejected
    assert json.loads(log["answer"])["receipt"] == a.to_dict()["receipt"]
    assert db.execute("SELECT count(*) FROM journal WHERE kind = 'rejected'").fetchone()[0] == r.lines_rejected
