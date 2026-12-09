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


def test_a_file_named_by_its_title_newest_first(db, monkeypatch):  # found by `eval --bulk`: v6 asked, v7 answered
    positions.load(db)
    for topic, did in (("LFC block operational agreement", "creg_B2992"),
                       ("LFC block operational agreement v6", "creg_B2748")):
        a = q5(db, monkeypatch, topic)
        quotes = [x for x in a.lines if x.kind == "quote"]
        assert quotes and all(db.execute("SELECT dossier_id FROM fact WHERE id = ?", (x.fact_ids[0],)).fetchone()[0]
                              == did for x in quotes), topic


def test_a_file_name_read_as_party_finds_the_file(db, monkeypatch):  # found by `eval --bench`: q5-nl-brp
    positions.load(db)
    fake_llm(monkeypatch, understood("Q5", party="outage planning agent", topic="supporters and opponents"), choose=[])
    a = ask("Wie steunt de outage planning agent en wie is ertegen?", conn=db, as_of=AS_OF)
    assert "oppose at least one point: BOP" in a.lines[-1].text


def test_a_file_named_before_it_is_public_is_not_answered_with_another(db, monkeypatch):  # h-q5-fr-early
    positions.load(db)
    q, topic = "Qui s'oppose aux T&C du scheduling agent ?", "scheduling agent terms and conditions"
    fake_llm(monkeypatch, *[understood("Q5", topic=topic, language="fr")] * 2, choose=[])
    assert [line.kind for line in ask(q, conn=db, as_of="2025-06-01T12:00:00Z").lines] == ["absence"]
    quotes = [x for x in ask(q, conn=db, as_of=AS_OF).lines if x.kind == "quote"]
    assert quotes and {db.execute("SELECT dossier_id FROM fact WHERE id = ?", (x.fact_ids[0],)).fetchone()[0]
                       for x in quotes} == {"creg_B3023"}


def test_a_topic_only_partly_in_a_file_is_not_that_file(db, monkeypatch):  # h-q5-en-nuclear
    positions.load(db)
    a = q5(db, monkeypatch, "balancing energy pipelines law")  # every word but "pipelines" is in some letter
    assert [line.kind for line in a.lines] == ["absence"]


def test_two_parties_named_are_both_known_and_shown_first(db, monkeypatch):  # h-x-en-two
    from onrecord.facts import parties

    positions.load(db)
    parties.build(db)
    db.commit()
    fake_llm(monkeypatch, understood("Q5", party="FEBEG and Febeliec", topic="balancing rules"), choose=[])
    a = ask("Compare FEBEG and Febeliec on balancing rules", conn=db, as_of=AS_OF)
    assert [x.text.split(",")[0] for x in a.lines[:2]] == ["FEBEG", "Febeliec"]
