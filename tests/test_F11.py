"""F11: a follow-up ("and for Febeliec?") reuses the topic and period of the previous question."""
from fakes import AS_OF, fake_handler, fake_llm, understood

from onrecord.ask import ask


def test_follow_up_reuses_topic(db, monkeypatch):
    seen = []
    fake_handler(monkeypatch, db, 1, seen)
    first = {**understood("Q5", topic="FRR activation strategy"), "period_from": "2025-01-01T00:00:00Z"}
    fake_llm(monkeypatch, first, understood("other", party="Febeliec", follow_up=True))
    ask("Who supports the new FRR activation strategy?", conn=db, user="mail:x@y.be", as_of=AS_OF)
    ask("And for Febeliec?", conn=db, user="mail:x@y.be", as_of=AS_OF)
    assert seen[1]["type"] == "Q5" and seen[1]["topic"] == "FRR activation strategy"
    assert seen[1]["party"] == "Febeliec" and seen[1]["period_from"] == "2025-01-01T00:00:00Z"
