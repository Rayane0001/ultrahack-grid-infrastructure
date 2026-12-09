import json
from pathlib import Path

import pytest

from onrecord import db as dbm
from onrecord.answer import Answer, Line
from onrecord.tags import profiles, tag

FIX = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize("name", ["q2_example", "q5_example"])
def test_answer_round_trip(name):
    d = json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))
    assert Answer.from_dict(d).to_dict() == d


def test_unknown_line_kind_rejected():
    with pytest.raises(ValueError):
        Line(kind="opinion", text="x")


def test_fact_insert_once_and_visible(db):
    kw = dict(kind="measure", source_title="Elia Open Data ods134", url="u", published="2026-11-09T19:30:00Z",
              visible_from="2026-11-09T19:45:00Z", payload={"mw": -1440}, key=("ods134", "2026-11-09T19:15"))
    fid = dbm.add_fact(db, **kw, first_seen="2026-11-09T19:45:00Z")
    assert dbm.add_fact(db, **kw, first_seen="2026-12-01T00:00:00Z") == fid
    assert db.execute("SELECT first_seen FROM fact").fetchall()[0][0] == "2026-11-09T19:45:00Z"
    assert dbm.visible(db, "2026-11-09T19:44:59Z") == []
    assert dbm.visible(db, "2026-11-09T19:45:00Z")[0]["payload"] == {"mw": -1440}


def test_profiles_and_tags():
    assert set(profiles()) == {"reserves", "imbalance", "storage", "clients"}
    assert "storage" in tag("Nieuwe batterij van 25 MW")
    assert tag("", dataset="ods196") == ["clients", "imbalance"]
