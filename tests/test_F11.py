"""F11: a follow-up ("and for Febeliec?") reuses the topic and period of the previous question."""
from fakes import AS_OF, fake_handler, fake_llm, understood

from onrecord.ask import ask


def test_follow_up_reuses_topic(db, monkeypatch):
    seen = []
    (row,) = fake_handler(monkeypatch, db, 1, seen)  # the stand-in finds the same line for any party: the model picks
    first = {**understood("Q5", topic="FRR activation strategy"), "period_from": "2025-01-01T00:00:00Z"}
    fake_llm(monkeypatch, first, understood("other", party="Febeliec", follow_up=True), choose=[row["id"]])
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


def test_a_follow_up_never_gets_the_same_card_again(db, monkeypatch):
    """Testers, 10 Dec 2026: "go-live date?", "what concretely changed?" returned the card of the question before."""
    fake_handler(monkeypatch, db, 1)
    calls = fake_llm(monkeypatch, understood("Q3", topic="T&C BSP aFRR"), understood("Q3", follow_up=True), choose=[])
    a = ask("Where does the T&C BSP aFRR stand?", conn=db, user="mail:x@y.be", as_of=AS_OF)
    b = ask("go-live date?", conn=db, user="mail:x@y.be", as_of=AS_OF)
    assert [x.kind for x in a.lines] == ["fact"] and calls["choose"] == 1  # the model reads every line found
    assert "go-live date? (a follow-up to: Where does the T&C BSP aFRR stand?)" in calls["prompts"][-1]
    assert [x.kind for x in b.lines] == ["absence"] and "Where does the T&C BSP aFRR stand?" in b.lines[0].text
    assert a.lines[0].text not in [x.text for x in b.lines]  # none answers: said, the card is not repeated


def test_a_follow_up_gets_the_line_that_answers_it(db, monkeypatch):
    (row,) = fake_handler(monkeypatch, db, 1)
    fake_llm(monkeypatch, understood("Q3", topic="T&C BSP aFRR"), understood("Q3", follow_up=True), choose=[row["id"]])
    ask("Where does the T&C BSP aFRR stand?", conn=db, user="mail:x@y.be", as_of=AS_OF)
    b = ask("go-live date?", conn=db, user="mail:x@y.be", as_of=AS_OF)
    assert [x.fact_ids for x in b.lines] == [[row["id"]]]


def test_a_detail_asked_of_a_file_keeps_the_file(db, monkeypatch):  # "go-live date?" searched a file named "go-live"
    seen = []
    (row,) = fake_handler(monkeypatch, db, 1, seen)
    fake_llm(monkeypatch, understood("Q3", topic="T&C BSP aFRR"),
             understood("Q3", topic="go-live date", follow_up=True), choose=[row["id"]])
    ask("Where does the T&C BSP aFRR stand?", conn=db, user="mail:x@y.be", as_of=AS_OF)
    ask("go-live date?", conn=db, user="mail:x@y.be", as_of=AS_OF)
    assert seen[1]["topic"] == "T&C BSP aFRR"
