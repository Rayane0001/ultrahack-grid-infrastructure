"""D3: letters in the annexes of other CREG decisions join the ledger; only verbatim quotes under their own
organisation's name are kept, never a person."""
from onrecord.collect import letters
from onrecord.facts import parties

BUNDLE = """Reactions to the public consultation on the T&C BSP aFRR

Response of FEBEG
FEBEG welcomes the proposal to shorten the aFRR activation time to fifteen minutes for all units.

Response of Energy Storage Belgium
Energy Storage Belgium opposes the new penalty regime because it ignores the state of charge of batteries.
"""
DOSSIER = {"id": "creg_B3200", "decision": "B3200", "title": "T&C BSP aFRR (2026)",
           "url": "https://www.creg.be/fr/publications/decision-b3200", "published": "2026-03-01T12:00:00Z"}


def fake(monkeypatch, kind="response_letters", orgs=("FEBEG", "Energy Storage Belgium"), positions=None):
    def extract(step, prompt, schema):
        if step == "annex_sort":
            return {"kind": kind, "organisations": list(orgs)}
        party = prompt.split("market party (", 1)[1].split(")", 1)[0]
        return {"positions": positions[party]}
    monkeypatch.setattr(letters.llm, "extract", extract)


def pos(quote, stance="supports"):
    return {"topic": "aFRR", "stance": stance, "claim": "A claim.", "quote": quote}


def run(db, text=BUNDLE):
    stats = {"letters": 0, "extracted": 0, "quotes": 0, "rejected": 0}
    letters.store(db, DOSSIER, "Bijlage 3/reacties.pdf", text, stats)
    return stats, db.execute("SELECT json_extract(payload, '$.party'), json_extract(payload, '$.quote') FROM fact "
                             "WHERE kind = 'quote' ORDER BY 1").fetchall()


def test_bundle_letters_attributed_by_section(db, monkeypatch):
    parties.build(db)
    fake(monkeypatch, positions={
        "FEBEG": [pos("FEBEG welcomes the proposal to shorten the aFRR activation time"),
                  pos("opposes the new penalty regime because it ignores the state of charge")],  # the other letter
        "Energy Storage Belgium": [pos("opposes the new penalty regime because it ignores the state", "opposes"),
                                   pos("a sentence that is not in the letter at all", "opposes")]})
    stats, rows = run(db)
    assert [tuple(r) for r in rows] == [
        ("Energy Storage Belgium", "opposes the new penalty regime because it ignores the state"),
        ("FEBEG", "FEBEG welcomes the proposal to shorten the aFRR activation time")]
    assert stats == {"letters": 2, "extracted": 4, "quotes": 2, "rejected": 2}
    assert parties.find(db, "Energy Storage Belgium")  # a new organisation becomes a party


def test_not_a_letter_is_skipped(db, monkeypatch):
    fake(monkeypatch, kind="proposal")
    assert run(db) == ({"letters": 0, "extracted": 0, "quotes": 0, "rejected": 0}, [])


def test_a_person_is_never_an_organisation(db, monkeypatch):
    parties.build(db)
    fake(monkeypatch, orgs=["Jean Dupont", "FEBEG"],
         positions={"FEBEG": [pos("FEBEG welcomes the proposal to shorten the aFRR activation time")]})
    stats, rows = run(db, BUNDLE + "\nJean Dupont, Head of Regulatory Affairs")
    assert stats["letters"] == 1 and [r[0] for r in rows] == ["FEBEG"]
