"""F2: "yes" after an answer returns the full brief: every item found, sorted."""
from fakes import AS_OF, fake_handler, fake_llm, understood

from onrecord.ask import ask


def test_yes_returns_brief(db, monkeypatch):
    rows = fake_handler(monkeypatch, db, 5)
    calls = fake_llm(monkeypatch, understood(), choose=[rows[0]["id"]])
    first = ask("What happened on 9 November?", conn=db, user="web:abc", channel="web", as_of=AS_OF)
    assert len(first.lines) == 1 and first.brief_available
    brief = ask("Yes", conn=db, user="web:abc", channel="web", as_of=AS_OF)
    assert [line.fact_ids[0] for line in brief.lines] == [r["id"] for r in rows]
    assert not brief.brief_available and len(calls["understand"]) == 0 and calls["choose"] == 1
