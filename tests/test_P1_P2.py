"""P2: forced-outage alert with notice and alert times, graded on the price that followed; P1: spike score per
quarter-hour on live inputs, one alert per 90 minutes, graded on the top-5% threshold."""
import json

import numpy as np
import pytest

from onrecord import db as dbm
from onrecord.collect import elia
from onrecord.facts import alerts, events


def test_outage_alert_tihange_3(elia_db):
    events.build(elia_db)
    out = alerts.outages(elia_db, as_of="2026-11-09T18:00:00Z")
    t3 = [a for a in out if a["payload"]["unit"] == "TIHANGE 3"]
    assert len(t3) == 1 and t3[0]["notice_at"].startswith("2026-11-09T17:56") and t3[0]["at"] == "2026-11-09T18:00:00Z"
    assert t3[0]["payload"]["lost_mw"] == 1030
    assert alerts.outages(elia_db, as_of="2026-11-09T18:05:00Z") == []  # once
    assert alerts.outages(elia_db, as_of="2026-11-09T21:00:00Z") == []  # only notices seen in the last hour
    assert alerts.grade(elia_db, "2026-11-09T21:00:00Z") >= 1
    assert elia_db.execute("SELECT outcome FROM alert WHERE id = ?", (t3[0]["id"],)).fetchone()[0] == "right"
    line = elia_db.execute("SELECT data FROM journal WHERE kind = 'alert'").fetchone()[0]
    assert json.loads(line)["notice_at"].startswith("2026-11-09T17:56")


class Stub:
    def __init__(self, risk):
        self.risk = risk

    def predict_proba(self, X):
        assert X.shape == (1, 18)  # the script's 18 features
        return np.array([[1 - self.risk, self.risk]])


@pytest.fixture
def live(elia_db, monkeypatch):
    rows = [{"datetime": f"2026-11-09T{h:02d}:{m:02d}:00+00:00", "qualitystatus": "NotValidated",
             "systemimbalance": "-900", "imbalanceprice": str(price)}
            for (h, m), price in zip([(17, 0), (17, 15), (17, 30), (17, 45)], [150, 180, 300, 500], strict=True)]
    elia.store(elia_db, "ods162", rows, live=True)
    risk = {"value": 0.9}
    monkeypatch.setattr(alerts, "model", lambda: {"model": Stub(risk["value"]), "cutoff": 0.5, "threshold": 286.0,
                                                  "precision": 0.84, "alerts": 1631, "test_from": "2026-01-01",
                                                  "test_to": "2026-12-06"})
    return elia_db, risk


def test_spike_alert_once_per_window_and_graded(live):
    conn, risk = live
    a = alerts.spike(conn, as_of=dbm.now())
    assert a["payload"]["quarter"] == "2026-11-09T18:00:00Z" and a["payload"]["risk"] == 0.9
    assert alerts.spike(conn, as_of=dbm.now()) is None  # this quarter-hour is already scored
    elia.store(conn, "ods162", [{"datetime": "2026-11-09T18:00:00+00:00", "qualitystatus": "NotValidated",
                                 "systemimbalance": "-1000", "imbalanceprice": "700"}], live=True)
    assert alerts.spike(conn, as_of=dbm.now()) is None  # within 90 minutes of the last alert
    assert conn.execute("SELECT count(*) FROM spike_score").fetchone()[0] == 2
    alerts.grade(conn)
    assert conn.execute("SELECT outcome FROM alert WHERE kind = 'spike'").fetchone()[0] == "right"


def test_low_risk_no_alert(live):
    conn, risk = live
    risk["value"] = 0.2
    assert alerts.spike(conn, as_of=dbm.now()) is None
    assert conn.execute("SELECT count(*) FROM alert").fetchone()[0] == 0
