"""F14: the first line says, in code's words, how the question was read; one reply or tap corrects it."""
import pytest
from fakes import AS_OF, fake_handler, fake_llm, understood

from onrecord import ask as askm
from onrecord.answer import Searched
from onrecord.render import LANGS
from onrecord.render.text import html_lines, markdown, plain, reading

YEAR = Searched(["creg"], "2025-12-09", "2026-12-09", 12)


@pytest.mark.parametrize("u, en", [
    (understood("Q1"), "what is new · 9 December 2025 to 9 December 2026"),
    (understood("Q2"), "a market event · 9 December 2025 to 9 December 2026"),
    (understood("Q3", topic="B2538"), "where a regulatory file stands · B2538 · 9 December 2025 to 9 December 2026"),
    (understood("Q4", party="Luminus"), "company brief · Luminus · 9 December 2025 to 9 December 2026"),
    (understood("Q5", topic="aFRR"), "who supports or opposes · aFRR · 9 December 2025 to 9 December 2026"),
    (understood("Q6", party="FEBEG", topic="mFRR"), "likely reaction of a company · FEBEG · mFRR · "
                                                    "9 December 2025 to 9 December 2026"),
    (understood("figure", metric="spike_risk"), "spike risk now · 9 December 2025 to 9 December 2026"),
    ({**understood("other"), "market": "FR"}, "search of the record · market FR · 9 December 2025 to 9 December 2026"),
])
def test_each_type_reads_back_its_fields(u, en):
    assert reading(u, "en", YEAR) == en
    for lang in LANGS:  # every type has its words in each language, and the fields stay as read
        assert all(x in reading(u, lang, YEAR) for x in filter(None, (u.get("party"), u.get("topic"))))
    assert reading(u, "fr", YEAR).endswith("du 9 décembre 2025 au 9 décembre 2026")
    assert reading(u, "nl", YEAR).endswith("9 december 2025 tot 9 december 2026")
    assert reading(u, "de", YEAR).endswith("9 Dezember 2025 bis 9 Dezember 2026")


def test_one_day_is_said_once_and_the_period_asked_is_a_belgian_day():
    assert reading(understood("Q2"), "en", Searched([], "2026-11-09", "2026-11-09", 1)) == \
        "a market event · 9 November 2026"
    evening = {**understood("Q2"), "period_from": "2026-11-09T15:00:00Z", "period_to": "2026-11-09T22:59:00Z"}
    assert reading(evening, "en", Searched([], "2026-11-08", "2026-11-09", 1)) == "a market event · 9 November 2026"


def test_the_answer_opens_with_its_reading_and_how_to_correct_it(db, monkeypatch):
    fake_handler(monkeypatch, db, n=2)
    fake_llm(monkeypatch, understood("Q4", party="Luminus", language="fr"))
    a = askm.ask("Je rencontre Luminus jeudi, que dois-je savoir ?", conn=db, user="web:u1", channel="web",
                 as_of=AS_OF)
    assert a.read == "Compris comme : fiche d'entreprise · Luminus · du 22 mai 2024 au 12 novembre 2026."
    assert plain(a).startswith(a.read + " Ce n'est pas ce que vous vouliez dire ? Reformulez")
    assert markdown(a).startswith(f"_{a.read} Ce n'est pas")
    assert html_lines(a).startswith('<p class="read">Compris comme : fiche d&#x27;entreprise')
    assert '<a href="#q">Pas ce que vous vouliez dire ? Reformuler</a>' in html_lines(a)
    assert len(a.lines) == 2  # the reading is not one of the lines


def test_a_question_whose_type_was_given_is_not_read_back(db, monkeypatch):
    fake_handler(monkeypatch, db, n=1)
    a = askm.ask("digest", conn=db, as_of=AS_OF, qtype="Q1", language="en")
    assert a.read is None and not plain(a).startswith("Read as")
