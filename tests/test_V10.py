"""V10: organisations only. A sentence naming a person is flagged and never displayed as a quote."""
import json
from pathlib import Path

from onrecord.verify import check_line, names_person

PARTIES = ["FEBEG", "Febeliec", "Yuso", "BOP", "Centrica", "Fluvius", "ABOUSCO", "Jan De Nul"]


def test_person_sentences_flagged():
    assert names_person("Kind regards, Jan Peeters, Head of Regulatory Affairs")
    assert names_person("According to Mr. Dupont the proposal is premature.")
    assert names_person("Wie Frau Schmidt sagte, ist das zu früh.")
    assert check_line("Marie Lambert said the rule is unclear.", kind="fact")


def test_organisations_not_flagged():
    assert not names_person("Jan De Nul and Febeliec support the proposal.", PARTIES)
    assert not names_person("Elia should publish the data by Monday.")


def test_ledger_quotes_contain_no_person():
    quotes = [x["quote"] for x in json.loads(Path("proof/positions/ledger.json").read_text(encoding="utf-8"))]
    assert not [q for q in quotes if names_person(q, PARTIES)]
