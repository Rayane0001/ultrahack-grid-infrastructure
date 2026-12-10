"""F15: the model's reading and the question's own words name two different questions: ask back, never guess."""
from fakes import AS_OF, fake_handler, fake_llm, understood

from onrecord import ask as askm
from onrecord.questions import route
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


def test_this_proposal_with_no_file_named_asks_back_with_the_newest_files_for_the_product(db, monkeypatch):
    """Jury pass, 10 Dec 2026: "What does this proposal mean for us?" picked an unrelated file without saying so."""
    from onrecord import db as dbm

    for did, products, d in (("creg_B3001", '["storage"]', "2026-10-01"), ("creg_B3002", '["reserves"]', "2026-11-01"),
                             ("creg_B3003", '["storage"]', "2026-11-02"), ("creg_B3004", '["storage"]', "2026-09-01"),
                             ("creg_B3005", '["storage"]', "2026-06-01")):
        db.execute("INSERT INTO dossier (id, title, products, authority, url) VALUES (?, ?, ?, 'CREG', 'u')",
                   (did, f"Décision sur le fichier {did[-2:]}", products))
        dbm.add_fact(db, kind="step", key=(did, "decision"), dossier_id=did, source_title=did, url=f"https://x/{did}",
                     published=d, visible_from=f"{d}T00:00:00Z", payload={"step": "decision", "date": d})
    db.commit()
    seen = []
    fake_handler(monkeypatch, db, n=1, seen=seen)
    fake_llm(monkeypatch, understood("Q3", topic="energy storage proposal"))
    a = askm.ask("What does this proposal mean for us?", conn=db, user="web:u9", channel="web", profile="storage",
                 as_of=AS_OF)
    assert a.type == "clarify" and not seen and a.notice.startswith("Which file do you mean?")
    assert [c.split(" · ")[1][:5] for c in a.choices] == ["B3003", "B3001", "B3004"]
    db.execute("UPDATE dossier SET title = 'Décision relative au contrat-type de capacité' WHERE id = 'creg_B3003'")
    assert "B3003 CRM capacity contract" in route.unnamed_file(db, "What does this proposal mean for us?", "storage",
                                                               AS_OF)  # a known French title in English, as in Q3
    askm.ask("3", conn=db, user="web:u9", channel="web", profile="storage", as_of=AS_OF)
    assert seen[-1]["type"] == "Q3" and seen[-1]["topic"].startswith("B3004")


def test_two_questions_in_one_answer_one_and_name_the_other(db, monkeypatch):
    """Jury pass, 10 Dec 2026: the second part of a question was dropped in silence."""
    fake_handler(monkeypatch, db, n=1)
    fake_llm(monkeypatch, understood("Q4", party="Luminus"), choose=[])
    a = askm.ask("Brief me on Luminus and how will they react to the new mFRR design?", conn=db, as_of=AS_OF)
    assert a.type == "Q4" and a.notice.endswith('Not answered here: "how will they react". Ask it on its own and I '
                                                'will look for it.')


def test_a_reply_beyond_the_choices_is_a_new_question(db, monkeypatch):
    seen = []
    fake_handler(monkeypatch, db, n=2, seen=seen)
    fake_llm(monkeypatch, understood("Q4", party="Luminus", topic="mFRR design"), understood("other", topic="3"),
             choose=[])
    askm.ask(REACT, conn=db, user="teams:u3", channel="teams", as_of=AS_OF)
    assert askm.ask("3", conn=db, user="teams:u3", channel="teams", as_of=AS_OF).type == "other"  # 2 choices only
