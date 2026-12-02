from onrecord import db as dbm
from onrecord import verify
from onrecord.facts import positions


def test_ledger_loads_verbatim_quotes_only(db):
    stats = positions.load(db)
    assert stats["quotes"] + stats["rejected"] == 340 and stats["quotes"] >= 330
    facts = dbm.visible(db, "2026-12-01T00:00:00Z", "kind='quote'")
    assert len(facts) == stats["quotes"]
    assert all(verify.quote_ok(db, f) for f in facts[:50])
    yuso = [f for f in facts if f["payload"]["party"] == "Yuso" and f["dossier_id"] == "creg_B3047"]
    assert yuso and yuso[0]["published"] == "2025-07-17T12:00:00Z"
    assert dbm.visible(db, "2025-07-17T11:59:59Z", "dossier_id='creg_B3047'") == []  # R11
    assert positions.load(db)["quotes"] == stats["quotes"]
    assert db.execute("SELECT count(*) FROM fact").fetchone()[0] == stats["quotes"]  # D1


def test_claim_dropped_when_figure_not_in_quote():
    assert positions.claim_ok("FEBEG supports the change.", "We support it.", ["FEBEG"])
    assert not positions.claim_ok("FEBEG wants 15 minutes.", "We support it.", ["FEBEG"])
