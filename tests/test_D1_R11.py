from onrecord.collect import elia


def test_D1_rerun_creates_no_duplicate(elia_db, monkeypatch):
    n = elia_db.execute("SELECT count(*) FROM elia_ods134").fetchone()[0]
    assert n > 80000
    rows = [dict(r) for r in elia_db.execute("SELECT * FROM elia_ods134 ORDER BY datetime DESC LIMIT 50")]
    monkeypatch.setattr(elia, "fetch", lambda ds, where=None, client=None: rows)
    assert elia.collect(elia_db, "ods134", {}) == 0
    assert elia_db.execute("SELECT count(*) FROM elia_ods134").fetchone()[0] == n


def test_D1_live_rows_visible_when_first_seen(db):
    row = {"datetime": "2026-12-02T10:00:00+00:00", "qualitystatus": "NotValidated", "systemimbalance": "-120",
           "imbalanceprice": "95.5"}
    assert elia.store(db, "ods162", [row], live=True) == 1
    r = db.execute("SELECT * FROM elia_ods162").fetchone()
    assert r["visible_from"] == r["first_seen"] and r["datetime"] == "2026-12-02T10:00:00Z"
    assert r["imbalanceprice"] == 95.5


def test_R11_history_visible_from_rules(elia_db):
    tihange = elia_db.execute("SELECT * FROM elia_ods202 WHERE productionunitname='TIHANGE 3' "
                              "AND startdatetime LIKE '2026-11-09%' ORDER BY version LIMIT 1").fetchone()
    assert tihange["visible_from"] == tihange["lastupdated"] == "2026-11-09T17:56:16Z"
    qh = elia_db.execute("SELECT visible_from FROM elia_ods134 WHERE datetime='2026-11-09T19:15:00Z'").fetchone()
    assert qh[0] == "2026-11-09T19:45:00Z"
    unit = elia_db.execute("SELECT date, visible_from FROM elia_ods179 WHERE date>='2026-11-01' LIMIT 1").fetchone()
    assert unit["visible_from"].endswith(("T23:00:00Z", "T22:00:00Z"))  # Belgian midnight in UTC


def test_D1_forecasts_days_ahead_are_fetched_again(db, monkeypatch):  # the latest version, not only new days
    from datetime import UTC, datetime, timedelta

    now = datetime.now(UTC)
    ahead = (now + timedelta(days=6)).strftime("%Y-%m-%dT%H:%M:%SZ")
    elia.store(db, "ods086_da", [{"datetime": ahead, "dayaheadforecast": "3312.1"}], live=True)
    asked = []
    monkeypatch.setattr(elia, "fetch", lambda ds, where=None, client=None: asked.append(where) or [])
    elia.collect(db, "ods086_da", {})
    assert asked[0] <= f'datetime>="{(now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")}"'


def test_D1_a_column_added_to_a_dataset_is_added_to_its_table(db, monkeypatch):
    db.execute("CREATE TABLE elia_ods002_da (datetime TEXT, dayaheadforecast, first_seen TEXT NOT NULL, "
               "visible_from TEXT NOT NULL, PRIMARY KEY (datetime))")  # as created before 9 Dec 2026
    elia.store(db, "ods002_da", [{"datetime": "2026-12-09T16:00:00Z", "dayaheadforecast": "1",
                                  "mostrecentforecast": "2"}], live=True)
    assert db.execute("SELECT mostrecentforecast FROM elia_ods002_da").fetchone()[0] == 2
