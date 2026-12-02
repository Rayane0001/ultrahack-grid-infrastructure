"""F1: first answer has at most 3 items, then the brief is offered."""
from fakes import AS_OF, fake_handler, fake_llm, understood

from onrecord.ask import ask


def test_first_answer_at_most_three_items(db, monkeypatch):
    rows = fake_handler(monkeypatch, db, 5)
    fake_llm(monkeypatch, understood(), choose=[r["id"] for r in reversed(rows)])
    a = ask("What happened on 9 November?", conn=db, as_of=AS_OF)
    assert len(a.lines) == 3 and a.brief_available
    assert a.lines[0].fact_ids == [rows[-1]["id"]]  # the model's order is kept


def test_three_or_fewer_skip_the_model(db, monkeypatch):
    fake_handler(monkeypatch, db, 2)
    calls = fake_llm(monkeypatch, understood(), choose=[])
    a = ask("What happened on 9 November?", conn=db, as_of=AS_OF)
    assert len(a.lines) == 2 and not a.brief_available and calls["choose"] == 0
