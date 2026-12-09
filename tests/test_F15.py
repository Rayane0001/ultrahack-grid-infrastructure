"""F15: the model's reading and the question's own words name two different questions: ask back, never guess."""
from fakes import AS_OF, fake_handler, fake_llm, understood

from onrecord import ask as askm
from onrecord.questions.route import cue
from onrecord.render.card import cards
from onrecord.render.text import plain

REACT = "How would Luminus likely react to the new mFRR design?"


def test_disagreement_asks_one_question_with_both_readings_then_answers_the_one_chosen(db, monkeypatch):
    seen = []
    fake_handler(monkeypatch, db, n=2, seen=seen)
    calls = fake_llm(monkeypatch, understood("Q4", party="Luminus", topic="mFRR design"))
    a = askm.ask(REACT, conn=db, user="teams:u1", channel="teams", as_of=AS_OF)
    assert a.type == "clarify" and a.lines == [] and not seen  # nothing searched, nothing answered
    assert a.choices == ["company brief · Luminus · mFRR design",
                         "likely reaction of a company · Luminus · mFRR design"]
    assert plain(a).splitlines()[:3] == ["I can read your question two ways. Reply 1 or 2:",
                                         "1. company brief · Luminus · mFRR design",
                                         "2. likely reaction of a company · Luminus · mFRR design"]
    taps = [x["data"]["msteams"]["value"] for x in cards(a)[-1]["actions"]]
    assert taps == ["1", "2"]  # a tap sends the reply
    b = askm.ask("2", conn=db, user="teams:u1", channel="teams", as_of=AS_OF)
    assert b.type == "Q6" and seen[-1]["type"] == "Q6" and seen[-1]["party"] == "Luminus"
    assert len(calls["understand"]) == 0 and b.read.startswith("Read as: likely reaction of a company · Luminus")


def test_agreement_answers_at_once(db, monkeypatch):
    fake_handler(monkeypatch, db, n=2)
    fake_llm(monkeypatch, understood("Q6", party="Luminus", topic="mFRR design"))
    a = askm.ask(REACT, conn=db, user="teams:u1", channel="teams", as_of=AS_OF)
    assert a.type == "Q6" and a.choices is None and a.lines


def test_a_reading_outside_the_brief_questions_is_not_asked_back(db, monkeypatch):
    fake_handler(monkeypatch, db, n=1)  # a file not in the record: its handler says so, no question back
    fake_llm(monkeypatch, understood("other", topic="B9999"), choose=[])
    assert askm.ask("status of B9999?", conn=db, as_of=AS_OF).type == "other"


def test_cue_words_in_four_languages():
    assert cue("Who supports the new balancing rules?") == "Q5"
    assert cue("Qui s'oppose à la réforme ?") == "Q5"
    assert cue("Hoe zou Engie reageren op het nieuwe ontwerp?") == "Q6"
    assert cue("Ich treffe Luminus morgen") == "Q4"
    assert cue("Où en est le contrat type ?") == "Q3"
    assert cue("What happened on 9 November?") is None
    assert cue("I meet FEBEG: who supports the proposal?") is None  # two questions named: no cue
