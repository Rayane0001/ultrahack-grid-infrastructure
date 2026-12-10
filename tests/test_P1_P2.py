"""P2: forced-outage alert with notice and alert times, graded on the price that followed; P1: spike score per
quarter-hour on live inputs, one alert per 90 minutes, graded on the top-5% threshold."""
import json

import numpy as np
import pytest

from onrecord import db as dbm
from onrecord.collect import elia
from onrecord.facts import alerts, events
from onrecord.render import hm
from onrecord.surfaces.digest import alert_text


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
                                                  "precision": 0.84, "baseline": 0.71, "alerts": 1631,
                                                  "test_from": "2026-01-01", "ranks": [i / 100 for i in range(101)],
                                                  "test_to": "2026-12-06"})
    return elia_db, risk


def test_spike_alert_once_per_window_and_graded(live):
    conn, risk = live
    a = alerts.spike(conn, as_of=dbm.now())
    assert a["payload"]["quarter"] == "2026-11-09T18:00:00Z" and a["payload"]["risk"] == 0.9
    assert alert_text(a, "en").endswith("84% of its 1,631 alerts were followed by a top-5% price. Alerting whenever "
                                        "prices were already high in the last hour, with as many alerts: 71%.")
    assert alerts.spike(conn, as_of=dbm.now()) is None  # this quarter-hour is already scored
    elia.store(conn, "ods162", [{"datetime": "2026-11-09T18:00:00+00:00", "qualitystatus": "NotValidated",
                                 "systemimbalance": "-1000", "imbalanceprice": "700"}], live=True)
    assert alerts.spike(conn, as_of=dbm.now()) is None  # within 90 minutes of the last alert
    assert conn.execute("SELECT count(*) FROM spike_score").fetchone()[0] == 2
    alerts.grade(conn)
    outcome, p = conn.execute("SELECT outcome, payload FROM alert WHERE kind = 'spike'").fetchone()
    assert outcome == "right" and json.loads(p)["peak"] == 1234.34 and json.loads(p)["limit"] == 286.0  # shown with it


def test_low_risk_no_alert(live):
    conn, risk = live
    risk["value"] = 0.2
    assert alerts.spike(conn, as_of=dbm.now()) is None
    assert conn.execute("SELECT count(*) FROM alert").fetchone()[0] == 0


def test_spike_risk_on_request(live, monkeypatch):  # P1 asked through Q7: the latest live score, ranked, with its rate
    from onrecord.ask import ask
    from tests.fakes import fake_llm, understood

    conn, risk = live
    q = "Is there a risk of a price spike in the next hours?"
    fake_llm(monkeypatch, understood("figure", metric="spike_risk"), understood("figure", metric="spike_risk"))
    assert ask(q, conn=conn, as_of=dbm.now()).lines[0].kind == "absence"  # nothing scored yet
    risk["value"] = 0.965
    alerts.spike(conn, as_of=dbm.now())
    conn.commit()
    [line] = ask(q, conn=conn, as_of=dbm.now()).lines  # no "nothing found" under it
    assert line.text.startswith("Price spike risk for the 90 minutes from 9 November 2026, 19:00 (Belgian time): "
                                "level 96 on a scale from zero (the calmest quarter-hours of")
    assert "84% of its alerts were followed by an imbalance price above 286.00 EUR/MWh, against 71%" in line.text
    assert line.source.url.endswith("/scoreboard")


def test_grid_outlook_for_the_hours_asked(live, monkeypatch):  # Q7 grid_outlook: Elia's forecasts, then spike risk
    from datetime import timedelta
    from urllib.parse import unquote_plus

    from onrecord.ask import ask
    from onrecord.facts.events import iso, ts
    from tests.fakes import fake_llm, understood

    conn, risk = live
    alerts.spike(conn, as_of=dbm.now())
    now = ts(dbm.now())
    start = now.replace(second=0) + timedelta(minutes=-now.minute % 15)
    quarters = [iso(start + timedelta(minutes=15 * i)) for i in range(12)]  # 3 hours stored, 2 asked
    elia.store(conn, "ods002_da", [{"datetime": q, "dayaheadforecast": 9000, "mostrecentforecast": 10000 + 100 * i}
                                   for i, q in enumerate(quarters)], live=True)  # the latest forecast is shown
    elia.store(conn, "ods086_da", [{"datetime": q, "dayaheadforecast": 1, "mostrecentforecast": 3000 - 50 * i}
                                   for i, q in enumerate(quarters)], live=True)
    elia.store(conn, "ods210_da", [{"datetime": q, "dayaheadforecast": 0, "mostrecentforecast": 0} for q in quarters],
               live=True)
    conn.commit()
    fake_llm(monkeypatch, understood("figure", metric="grid_outlook"))
    a = ask("I'm a system operator, can you do a forecast for the upcoming 2 hours on the grid?", conn=conn,
            as_of=dbm.now())
    load, wind, solar, spike = a.lines
    assert load.text.startswith("Total load, Elia's most recent forecast from ")
    assert load.text.endswith(f": 10,000 MW to 10,700 MW, highest at {hm(quarters[7])}.")  # 8 quarter-hours
    assert f"datetime >= date'{quarters[0]}' and datetime < date'{quarters[8]}'" in unquote_plus(load.query)
    assert wind.text.endswith(f": 2,650 MW to 3,000 MW, highest at {hm(quarters[0])}.")
    assert "group_by=datetime" in wind.query
    assert solar.text.endswith(": 0 MW throughout.")
    assert spike.text.startswith("Price spike risk for the 90 minutes from ")


def test_grid_outlook_on_a_database_collected_before_the_latest_forecast(db):  # laptop fallback (O5): no crash
    from onrecord.questions import figure

    db.execute("CREATE TABLE elia_ods002_da (datetime TEXT, dayaheadforecast, first_seen TEXT NOT NULL, "
               "visible_from TEXT NOT NULL, PRIMARY KEY (datetime))")
    load = figure.forecast(db, "ods002_da", "en", "2026-12-09T16:00:00Z", "2026-12-09T21:00:00Z", dbm.now())
    assert load.line.kind == "absence" and load.line.text.startswith("Total load: no forecast from Elia collected")


def _now_rows(conn):
    """The last hour of imbalance price and 3 hours of Elia's forecasts around now, stored live."""
    from datetime import timedelta

    from onrecord.facts.events import iso, ts

    now = ts(dbm.now())
    start = now.replace(second=0) + timedelta(minutes=-now.minute % 15)
    past = [iso(start - timedelta(minutes=15 * i)) for i in (4, 3, 2, 1)]
    elia.store(conn, "ods162", [{"datetime": q, "qualitystatus": "NotValidated", "systemimbalance": "-900",
                                 "imbalanceprice": str(p)} for q, p in zip(past, [150, 180, 300, 500], strict=True)],
               live=True)
    quarters = [iso(start + timedelta(minutes=15 * i)) for i in range(12)]
    elia.store(conn, "ods002_da", [{"datetime": q, "dayaheadforecast": 9000, "mostrecentforecast": 10000 + 100 * i}
                                   for i, q in enumerate(quarters)], live=True)
    conn.commit()
    return past, quarters


def test_outlook_chart_is_the_stored_rows(live, monkeypatch):  # Q7: the chart draws the rows behind the lines
    from onrecord.ask import ask
    from onrecord.render import local
    from tests.fakes import fake_llm, understood

    conn, risk = live
    past, quarters = _now_rows(conn)
    alerts.spike(conn, as_of=dbm.now())
    fake_llm(monkeypatch, understood("figure", metric="grid_outlook"))
    a = ask("Forecast the grid for the next 2 hours", conn=conn, as_of=dbm.now())
    prices, forecasts = (p["layer"][-1]["data"]["values"] for p in a.chart["vconcat"])
    assert [r["price"] for r in prices] == [150, 180, 300, 500]
    assert [r["mw"] for r in forecasts] == [10000 + 100 * i for i in range(8)]  # 2 hours of load; wind, solar none
    assert {r["series"] for r in forecasts} == {"Total load"}
    [span] = a.chart["vconcat"][0]["layer"][0]["data"]["values"]  # the 90 minutes scored, from the next quarter
    assert span["time"] == local(quarters[0]).strftime("%Y-%m-%dT%H:%M")


def test_spike_alert_is_the_outlook_with_its_chart(live, monkeypatch):  # P1 pushed as the Q7 answer, chart signed
    from onrecord.render import card
    from onrecord.surfaces import digest, teams
    from onrecord.surfaces.web import chart_url

    monkeypatch.setenv("QR_SECRET", "s3cret")
    monkeypatch.setenv("PUBLIC_URL", "https://onrecord.example")
    conn, risk = live
    _now_rows(conn)
    a = alerts.spike(conn, as_of=dbm.now())
    conn.execute("INSERT INTO user (id, channel, cadence, language) VALUES ('teams:c1', 'teams', 'daily', 'en')")
    conn.commit()
    pushed = []
    monkeypatch.setattr(teams, "push", lambda conn, user, answer=None, text=None: pushed.append(answer))
    assert digest.push_alerts(conn) == 1
    [answer] = pushed
    assert answer.notice == alert_text(a, "en") and answer.chart
    spike = answer.lines[-1]
    assert spike.kind == "prediction" and "84% of its alerts" in spike.text and "against 71%" in spike.text
    image = [b for b in card.cards(answer, chart_url(answer.id))[-1]["body"] if b["type"] == "Image"]
    assert image[0]["url"].startswith(f"https://onrecord.example/chart/{answer.id}/")
