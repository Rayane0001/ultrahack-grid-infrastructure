"""D5: register snapshots say what changed and when ("Aspiravi Harelbeke 60 MW, seen 25 Nov 2026")."""
from datetime import UTC, datetime

from onrecord import db as dbm
from onrecord.facts import registers
from onrecord.render import day

AS_OF = "2026-12-01T00:00:00Z"


def changes(conn, as_of=AS_OF):
    return [f["payload"] for f in dbm.visible(conn, as_of, "kind = 'change'")]


def test_new_unit_with_its_day(elia_db):
    registers.units(elia_db)
    new = [c for c in changes(elia_db) if c["change"] == "new_unit" and "Harelbeke" in c["name"]]
    assert [(c["name"], c["mw"], day(c["day"], "en")) for c in new] == [
        ("Aspiravi Harelbeke BESS", 60, "25 November 2026")]
    assert not [c for c in changes(elia_db, "2026-11-24T22:59:59Z") if "Harelbeke" in c["name"]]
    n = elia_db.execute("SELECT count(*) FROM fact").fetchone()[0]
    registers.units(elia_db)
    assert elia_db.execute("SELECT count(*) FROM fact").fetchone()[0] == n


def test_brp_register_diff(elia_db):
    assert registers.snapshot(elia_db, datetime(2026, 12, 1, 8, tzinfo=UTC)) == 0  # baseline
    gone = elia_db.execute("SELECT eiccode, displayname FROM elia_ods196 LIMIT 1").fetchone()
    elia_db.execute("DELETE FROM elia_ods196 WHERE eiccode = ?", (gone[0],))
    elia_db.execute("INSERT INTO elia_ods196 VALUES ('Voltra Energy BV', 'Voltra Energy B.V.', '22X-VOLTRA', 'x', 'x')")
    assert registers.snapshot(elia_db, datetime(2026, 12, 2, 8, tzinfo=UTC)) == 2
    got = {(c["change"], c["name"]) for c in changes(elia_db, "2026-12-03T00:00:00Z")}
    assert got == {("new_brp", "Voltra Energy BV"), ("removed_brp", gone[1])}
