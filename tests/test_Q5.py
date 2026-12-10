"""Q5: per party its stance and exact quote on the file, with a code-made tally (spec §5.5 example)."""
import json
from pathlib import Path

from fakes import fake_llm, understood

from onrecord import db as dbm
from onrecord.ask import ask
from onrecord.facts import parties, positions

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


def add_file(db, did, title, authority="CREG", step=None):
    db.execute("INSERT INTO dossier (id, title, products, decision, authority, url) VALUES (?,?,?,?,?,?)",
               (did, title, "[]", did.split("_", 1)[1], authority, f"https://x/{did}"))
    if step:
        dbm.add_fact(db, kind="step", source_title=title, url=f"https://x/{did}", published=step, visible_from=step,
                     payload={"step": "decision", "date": step[:10]}, key=did, dossier_id=did)


def add_quote(db, did, party, stance="supports", day="2025-01-10T12:00:00Z"):
    parties.build(db)
    db.execute("INSERT OR IGNORE INTO party (id, name, type) VALUES (?, ?, 'market party')", (f"p_{party}", party))
    positions.add_doc(db, f"doc_{did}_{party}", "acer", "https://x", f"{party} response", day, f"{party} likes it.")
    dbm.add_fact(db, kind="quote", source_title=f"{party} response", url="https://x", published=day, visible_from=day,
                 key=(did, party), party_id=f"p_{party}", dossier_id=did, search="network code",
                 payload={"party": party, "stance": stance, "quote": f"{party} likes it.", "claim": None,
                          "doc_id": f"doc_{did}_{party}", "language": "en", "consultation": did, "topic": "x"})


def test_a_file_named_whatever_its_date_or_code(db, monkeypatch):  # live, 10 Dec: "T&C BSP mFRR" found nothing
    positions.load(db)
    add_file(db, "creg_B3035", "Décision relative aux modalités et conditions BSP pour la mFRR",
             step="2025-10-21T12:00:00Z")
    add_file(db, "acer_PC_2024_E_07", "PC_2024_E_07 - Public consultation on the draft network code on demand response",
             "ACER")
    db.commit()
    a = q5(db, monkeypatch, "T&C BSP mFRR")
    assert a.lines[0].kind == "quote" and "CREG decision (B)2755" in a.lines[0].source.title
    assert any(x.kind == "absence" and x.text.startswith("CREG decision (B)3035, the latest file of that name") and
               "answered CREG decision (B)2755" in x.text for x in a.lines)
    a = q5(db, monkeypatch, "demand response network code PC_2024_E_07")
    assert [x.kind for x in a.lines] == ["absence"] and a.lines[0].text.startswith(
        "File found: PC_2024_E_07 - Public consultation on the draft network code on demand response. No response")


def test_no_response_lists_only_that_authoritys_respondents_merged(db, monkeypatch):  # live: 36 ACER names
    positions.load(db)
    add_file(db, "acer_PC_2024_E_04", "PC_2024_E_04 - co-optimisation", "ACER")
    for p in ("CRE", "Illwerke", "illwerke vkw AG"):
        add_quote(db, "acer_PC_2024_E_04", p)
    add_file(db, "acer_PC_2024_E_01", "PC_2024_E_01 - price coupling algorithm", "ACER")
    add_quote(db, "acer_PC_2024_E_01", "illwerke vkw AG")
    db.commit()
    assert "No response found from: ABOUSCO, BOP, Centrica, Fluvius." in q5(db, monkeypatch, "B3047").lines[-1].text
    tally = q5(db, monkeypatch, "PC_2024_E_01").lines[-1].text
    assert "No response found from: CRE." in tally and "Illwerke" not in tally


def test_a_party_whose_letter_on_the_file_has_no_quote_here_is_not_called_silent(db, monkeypatch):  # live, 10 Dec
    positions.load(db)
    add_file(db, "acer_PC_2024_E_04", "PC_2024_E_04 - co-optimisation", "ACER")
    add_quote(db, "acer_PC_2024_E_04", "CRE")
    add_file(db, "acer_PC_2024_E_01", "PC_2024_E_01 - price coupling algorithm", "ACER")
    add_quote(db, "acer_PC_2024_E_01", "illwerke vkw AG")
    positions.add_doc(db, "doc_PC_2024_E_01_p_cre_f_1", "acer", "https://x",
                      "CRE response to ACER consultation PC_2024_E_01", "2025-01-10T12:00:00Z", "No comment.")
    db.commit()
    assert "No response found from: none found." in q5(db, monkeypatch, "PC_2024_E_01").lines[-1].text


def test_one_line_per_party_a_mixed_one_with_its_counts(db, monkeypatch):  # live: FEBEG opposes and supports
    positions.load(db)
    a = q5(db, monkeypatch, "B3143")
    quotes = [x.text for x in a.lines if x.kind == "quote"]
    assert [q.split(",")[0] for q in quotes] == ["Febeliec", "FEBEG"]  # no second FEBEG line in the first answer
    assert quotes[1].startswith("FEBEG, opposes (mixed: 3 opposing, 1 supporting quotes on this file): ")
    fake_llm(monkeypatch, understood("Q5", topic="B3143"), choose=[])
    brief = ask("yes", conn=db, as_of=AS_OF, brief=True)
    assert sum(x.text.startswith("FEBEG, opposes: ") for x in brief.lines) == 2  # each other opposing quote


def test_a_weak_match_says_closest_file_found(db, monkeypatch):
    positions.load(db)
    assert q5(db, monkeypatch, "FRR activation strategy").lines[-1].text.startswith(
        "Closest file found (its title does not hold your words): CREG decision (B)3047. On Balancing rules (2025)")
    assert q5(db, monkeypatch, "new imbalance price formula").lines[-1].text.startswith(  # glossary: T&C BRP
        "Closest file found (its title does not hold your words): CREG decision (B)3143.")
    for named in ("B3047", "T&C BRP", "scheduling agent terms and conditions"):
        assert not q5(db, monkeypatch, named).lines[-1].text.startswith("Closest"), named


def test_a_party_named_without_a_letter_gets_the_files_it_could_have_answered(db, monkeypatch):
    positions.load(db)
    fake_llm(monkeypatch, understood("Q5", party="Yuso", topic="T&C BRP"), choose=[])
    a = ask("Did Yuso support the T&C BRP?", conn=db, as_of=AS_OF)
    assert ("No response by Yuso to CREG decision (B)3143 found. Files it could have answered: the 7 CREG "
            "consultations with letters in the record (B2748, B2755, B2992, B3018, B3023, B3047, B3143); it answered "
            "2.") in [x.text for x in a.lines]
