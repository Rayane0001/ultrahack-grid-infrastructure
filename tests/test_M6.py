"""M6: 50 model-labelled stances drawn at random for a person; their labels against the model's on the scoreboard."""
import csv

import pytest

from onrecord.evals import human, scoreboard


def test_sheet_is_fixed_and_agreement_is_counted(db, tmp_path):
    a, b = human.sheet(tmp_path / "a.csv"), human.sheet(tmp_path / "b.csv")
    assert a.read_text() == b.read_text()  # the same 50 rows every time: nobody picks them
    rows = list(csv.DictReader(a.open()))
    assert len(rows) == 50 and all(r["human"] == "" for r in rows)
    with pytest.raises(SystemExit, match="human label missing"):
        human.agreement(db, a)
    for i, r in enumerate(rows):
        r["human"] = r["model"] if i else "other" if r["model"] != "other" else "supports"  # the person differs once
    with a.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
    m = human.agreement(db, a)
    assert (m["agree"], m["rows"], len(m["differ"])) == (49, 50, 1)
    assert scoreboard.data(db)["human"]["agree"] == 49
