"""Q5: per party its stance and exact quote on the file, with a code-made tally (spec §5.5 example)."""
import json
from pathlib import Path

from fakes import fake_llm, understood

from onrecord.ask import ask
from onrecord.facts import positions

AS_OF = "2026-11-12T12:00:00Z"


def q5(db, monkeypatch, topic, lang="en"):
    fake_llm(monkeypatch, understood("Q5", topic=topic, language=lang), choose=[])
    return ask("Who supports the new FRR activation strategy, who opposes it, and why?", conn=db, as_of=AS_OF)


def test_worked_example_identical(db, monkeypatch):
    positions.load(db)
    a = q5(db, monkeypatch, "FRR activation strategy")
    expected = json.loads((Path(__file__).parent / "fixtures/q5_example.json").read_text(encoding="utf-8"))
    assert [line.text for line in a.lines[:3]] == [line["text"] for line in expected["lines"]]
    assert all(line.kind == "quote" and "CREG decision (B)3047" in line.source.title for line in a.lines[:3])
    assert a.lines[0].source.url == "https://www.creg.be/fr/publications/decision-b3047"
    tally = a.lines[3]
    assert tally.kind == "tally" and "oppose at least one point: none found" in tally.text
    assert "No response found from: ABOUSCO, BOP, Centrica, Fluvius." in tally.text
    assert a.receipt.quotes_verified == 3 and a.receipt.lines_rejected == 0


def test_named_decision_and_opposition(db, monkeypatch):
    positions.load(db)
    a = q5(db, monkeypatch, "decision B3018 outage planning")
    assert {line.text.split(",")[0] for line in a.lines if line.kind == "quote"} == {"FEBEG", "Febeliec", "BOP"}
    assert "oppose at least one point: BOP" in a.lines[-1].text


def test_summary_under_quote_in_another_language(db, monkeypatch):
    positions.load(db)
    a = q5(db, monkeypatch, "FRR activation strategy", lang="fr")
    assert a.lines[0].text.startswith("FEBEG, soutient : « In general") and a.lines[0].summary


def test_unknown_topic_says_where_it_looked(db, monkeypatch):
    positions.load(db)
    a = q5(db, monkeypatch, "hydrogen pipelines")
    assert [line.kind for line in a.lines] == ["absence"] and "21 documents searched" in a.lines[0].text


def test_unknown_named_party_says_where_it_looked(db, monkeypatch):
    positions.load(db)
    fake_llm(monkeypatch, understood("Q5", party="Zorglub Energy", topic="FRR activation strategy"), choose=[])
    a = ask("What did Zorglub Energy say about the FRR activation strategy?", conn=db, as_of=AS_OF)
    assert [line.kind for line in a.lines] == ["absence"]


def test_a_word_of_the_file_title_read_as_party_is_ignored(db, monkeypatch):
    positions.load(db)
    fake_llm(monkeypatch, understood("Q5", party="T&C", topic="outage planning agent"), choose=[])
    a = ask("Qui soutient la proposition de T&C pour l'outage planning agent ?", conn=db, as_of=AS_OF)
    assert "oppose at least one point: BOP" in a.lines[-1].text
