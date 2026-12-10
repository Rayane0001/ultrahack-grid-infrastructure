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


def test_a_new_question_does_not_inherit_the_last_company(db, monkeypatch):
    """Jury pass, 10 Dec 2026: Engie, from a company brief, carried into an unrelated question."""
    seen = []
    fake_handler(monkeypatch, db, 1, seen)
    fake_llm(monkeypatch, understood("Q4", party="Engie"), understood("Q3", party="Engie", topic="imbalance price",
                                                                      follow_up=True),
             understood("Q4", party="Engie"), understood("Q3", party="Engie", topic="imbalance price"))
    q = "Where does the new imbalance price formula stand at the regulator?"
    ask("Brief me on Engie", conn=db, user="mail:x@y.be", as_of=AS_OF)
    ask(q, conn=db, user="mail:x@y.be", as_of=AS_OF)  # the model says follow-up
    ask("Brief me on Engie", conn=db, user="mail:z@y.be", as_of=AS_OF)
    ask(q, conn=db, user="mail:z@y.be", as_of=AS_OF)  # the model says new, and still writes Engie
    assert seen[1]["party"] is None and seen[1]["type"] == "Q3" and seen[3]["party"] is None
