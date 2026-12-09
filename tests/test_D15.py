"""D15: organisations' responses to ACER consultations join the ledger through the letters' checks, and reach Q4 and
Q5 with their link and date; a quote not word for word, the survey's own text or a person's name is dropped."""
import gzip
from pathlib import Path

from fakes import fake_llm, understood

from onrecord.ask import ask
from onrecord.collect import acer_responses as ar
from onrecord.collect import letters
from onrecord.facts import parties

FIX = Path(__file__).parent / "fixtures/acer_responses"
ZIP = "https://www.acer.europa.eu/sites/default/files/2024-09/PC_2024_E_04_Responses.zip"
OWN = "At Centrica, we prioritize efficient cross-zonal capacity allocation."  # Centrica's answer
SURVEY = "Stakeholders are invited to respond to this survey by 19 June 2024"  # in every response: ACER's text
AS_OF = "2026-12-01T00:00:00Z"


def consultation():
    return ar.page(gzip.open(FIX / "pc2024e04.html.gz", "rt", encoding="utf-8").read(), "https://acer/pc2024e04")


def docs():
    return [{"org": org, "text": gzip.open(FIX / f"{org}.txt.gz", "rt", encoding="utf-8").read(), "url": ZIP,
             "date": "2024-09-24T06:56:45Z"} for org in ("Centrica", "Eneco")]


def fake(monkeypatch, quotes):
    def extract(step, prompt, schema):
        assert "consultation run by ACER" in prompt and "never the survey's questions" in prompt
        party = prompt.split("market party (", 1)[1].split(")", 1)[0]
        return {"positions": [{"topic": "co-optimisation in day-ahead coupling", "stance": s, "claim": "A claim.",
                               "quote": q} for q, s in quotes.get(party, [])]}
    monkeypatch.setattr(letters.llm, "extract", extract)


def test_page_lists_the_responses():
    c = consultation()
    assert (c["id"], c["status"], c["opened"], c["closed"], c["files"]) == (
        "PC_2024_E_04", "Closed", "2024-05-27", "2024-06-19", [ZIP])
    assert [ar.organisation(n) for n in ("Energy Traders Europe_Annex.pdf", "ENTSO-E response.pdf",
                                         "Responses/PC-2025-E-03-Energy-Traders-Europe.pdf")] == [
        "Energy Traders Europe", "ENTSO-E", "Energy Traders Europe"]


def test_only_own_verbatim_quotes_reach_q4_and_q5(elia_db, monkeypatch):
    db = elia_db
    parties.build(db)
    fake(monkeypatch, {"Centrica": [(OWN, "opposes"), (SURVEY, "other"),
                                    ("At Centrica, we prioritise efficient cross-zonal capacity allocation.",
                                     "opposes")],  # one letter changed: not word for word
                       "Eneco": [("Mr Jan Peeters said we prioritize efficient cross-zonal capacity", "other")]})
    stats = ar.store(db, consultation(), docs())
    assert (stats["quotes"], stats["rejected"]) == (1, 3)
    db.commit()
    for qtype, party, topic in (("Q4", "Centrica", None), ("Q5", None, "co-optimisation in day-ahead coupling")):
        fake_llm(monkeypatch, understood(qtype, party=party, topic=topic))
        a = ask("question", conn=db, as_of=AS_OF)
        line = next(x for x in a.lines if OWN in x.text)
        assert line.source.url == ZIP and line.source.published.startswith("2024-09-24")
        assert "Centrica response to ACER consultation PC_2024_E_04" in line.source.title
