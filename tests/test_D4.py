from onrecord.facts import parties


def test_D4_three_spellings_one_record(elia_db):
    n = parties.build(elia_db)
    assert n > 150
    ids = {parties.find(elia_db, s)["id"] for s in ("BayWa r.e. Energy Trading GmbH", "BayWa r e Energy Trading",
                                                     "baywa r.e. energy trading")}
    assert len(ids) == 1
    assert parties.find(elia_db, "FEBELIEC")["id"] == parties.find(elia_db, "Febeliec vzw")["id"]
    assert parties.find(elia_db, "Aspiravi")["eic"] == "22X20180610----L"
    assert parties.build(elia_db) == n  # rebuilding adds nothing


def test_D4_unit_owner_and_unknown(elia_db):
    parties.build(elia_db)
    assert parties.owner_of_unit("TIHANGE 3") == parties.find(elia_db, "Electrabel")["id"]
    assert parties.find(elia_db, "Nonexistent Widgets") is None
    assert "Febeliec" in parties.names(elia_db)
