"""M8: the November events a person listed, against what the replayed 07:00 digests would have shown."""
import json

from onrecord import db as dbm
from onrecord.evals import recall
from onrecord.tags import tag


def test_recall_counts_events_in_the_replayed_digests_and_names_the_misses(db):
    trip = {"template": "outage", "unit": "TIHANGE 3", "lost_mw": 1030, "start": "2026-11-09T17:54:00Z",
            "notice": "2026-11-09T17:56:00Z"}
    dbm.add_fact(db, kind="measure", key="o1", payload=trip, source_title="t", url="https://x/o1",
                 published="2026-11-09T17:56:00Z", visible_from="2026-11-09T17:56:00Z",
                 tags=tag("forced outage", "ods202"), search="outage TIHANGE 3")
    db.commit()
    journal = db.execute("SELECT count(*) FROM journal").fetchone()[0]
    m = recall.measure(db, [{"date": "2026-11-09", "what": "Tihange 3 trip", "match": ["tihange 3"]},
                            {"date": "2026-11-20", "what": "Something we never collected", "match": ["Zzyzx"]}])
    assert m == {"found": 1, "events": 2, "missed": ["2026-11-20: Something we never collected"]}
    assert db.execute("SELECT count(*) FROM journal").fetchone()[0] == journal  # the replay journals on its copy


def test_scoreboard_shows_the_last_recall(db):
    from onrecord.evals import scoreboard

    assert scoreboard.data(db)["recall"] is None
    dbm.log(db, "eval", "M8 recall: 1 of 2 November events in the digests", found=1, events=2, missed=["2026-11-20: x"])
    r = scoreboard.data(db)["recall"]
    assert (r["found"], r["events"], r["missed"]) == (1, 2, ["2026-11-20: x"]) and json.dumps(r)
