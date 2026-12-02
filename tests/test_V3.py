"""V3: a party name in model-written text comes from the party table (or the facts offered), never from the model."""
from onrecord.verify import check_line, stray_names

PARTIES = ["FEBEG", "Febeliec", "Yuso", "Engie Electrabel"]


def test_invented_name_rejected():
    assert stray_names("FEBEG and Voltaria Energy both pushed back on the change.", PARTIES) == ["Voltaria", "Energy"]
    assert check_line("Like FEBEG, NORDGRID opposed it.", kind="reading", names=PARTIES)


def test_party_and_fact_terms_allowed():
    facts = ["Yuso asks for a change: reactive balancing and BSPs' bids under the T&C"]
    text = "Both Febeliec and Yuso tie their support to Elia's reactive balancing for BSPs."
    assert stray_names(text, PARTIES + facts) == []
    assert check_line("Engie Electrabel's outage drove the shortfall.", kind="reading", names=PARTIES) == []


def test_german_checks_acronyms_only():
    assert stray_names("Die Abschaltung von Tihange erklärt den Preis.", PARTIES, "de") == []
    assert stray_names("Laut ZEPHYRA war das erwartet.", PARTIES, "de") == ["ZEPHYRA"]
