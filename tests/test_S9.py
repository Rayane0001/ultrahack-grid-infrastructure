"""S9: /dashboard shows the record's figures on load, one view per subject, without a model call. A single value
links to the query that returns it; a value more than two hours old is marked; what is missing is said. Expected
values are read from tests/fixtures/elia (ods134, ods202, ods001) and tests/fixtures/dayahead.json.gz."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from onrecord import db as dbm
from onrecord import llm
from onrecord.collect import energycharts
from onrecord.surfaces import dashboard, web

EVENING = "2026-11-09T18:30:00Z"  # 19:30 Belgian time, the evening of the 9 November spike
QUERY = "ods134/records?where=datetime%3Ddate%272026-11-09T18%3A00%3A00Z%27"
OLD = '<span class="flag">not current</span>'


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("QR_SECRET", "s3cret")
    monkeypatch.setattr(llm, "call", lambda *a, **k: pytest.fail("the dashboard called the model"))
    c = TestClient(web.app)
    c.get("/?k=s3cret")
    return c


@pytest.fixture
def record(elia_db, tmp_path, monkeypatch):
    energycharts.load_fixture(elia_db, Path(__file__).parent / "fixtures/dayahead.json.gz")
    elia_db.commit()
    monkeypatch.setenv("ONRECORD_DB", str(tmp_path / "elia.db"))
    monkeypatch.setattr(dbm, "now", lambda: EVENING)
    return elia_db


def tiles(html: str) -> dict:
    return {t.split("</h3>")[0].split(">")[-2].removesuffix("</a"): t for t in html.split('<li class="tile ')[1:]}


def test_figures_on_load_with_time_source_and_query(client, record):
    r = client.get("/dashboard")
    t = tiles(r.text)
    assert r.status_code == 200 and '<a href="/dashboard" aria-current="page">Dashboard</a>' in r.text
    price = t["Imbalance price"]
    assert ">596.44</a>" in price and QUERY in price and "System imbalance -803 MW (shortfall)" in price
    assert "09 Nov, 19:00" in price and "Elia Open Data ods134" in price and OLD not in price  # Belgian time
    assert "<b>426.70</b>" in t["Day-ahead price, this hour"] and "<b>324.85</b>" in t["Day-ahead price, tomorrow"]
    assert "Highest 455.68 at 17:45" in t["Day-ahead price, tomorrow"] and OLD not in t["Day-ahead price, tomorrow"]
    assert "<b>1,030</b>" in t["Forced outages running"] and "largest TIHANGE 3" in t["Forced outages running"]
    assert "<b>11,100</b>" in t["Load"] and "forecast for that quarter-hour: 11,083 MW" in t["Load"]
    assert t["Spike risk, 90 minutes ahead"].startswith("prediction")  # never shown as a fact
    for name in ("Imbalance price", "Load", "Forced outages running"):  # every measured figure: its time and source
        assert '<p class="src">' in t[name] and "opendata.elia.be/explore/dataset/" in t[name]


def test_an_old_value_is_marked_and_a_missing_one_is_said(client, record, monkeypatch):
    assert OLD in tiles(client.get("/dashboard").text)["Solar"]  # the fixture's last solar value is of August
    monkeypatch.setattr(dbm, "now", lambda: "2026-12-05T12:00:00Z")  # the record stops on 1 December
    t = tiles(client.get("/dashboard").text)
    assert OLD in t["Imbalance price"] and "old" in t["Imbalance price"].split('"')[0]
    assert OLD not in t["Forced outages running"]  # the time of the last notice read is not an age
    assert "NOT FOUND" in t["Day-ahead price, this hour"] and "<b>" not in t["Day-ahead price, this hour"]
    assert "published around 13:00 Belgian time, collected once a day." in t["Day-ahead price, tomorrow"]


def test_an_empty_record_shows_no_figure(client, db):
    for view in dashboard.VIEWS:
        r = client.get(f"/dashboard/{view}")
        assert r.status_code == 200 and "NOT FOUND" in r.text and "<svg class" not in r.text
    t = tiles(client.get("/dashboard").text)
    assert all("NOT FOUND" in t[k] for k in ("Imbalance price", "Load", "Wind", "Journal", "Fixed question set"))
    assert client.get("/dashboard/nothing").status_code == 404
    assert TestClient(web.app).get("/dashboard").status_code == 200  # open without the QR link, like the ask page


def test_market_view_draws_what_the_record_holds(client, record):
    r = client.get("/dashboard/market").text
    assert r.count('<svg class="plot"') == 3 and "No forecast for the next 36 hours in the record." in r
    assert "Up to 09 Nov, 19:00" in r and ">now</text>" in r
    belgium = r.split(">Belgium</a></td>")[1].split("</tr>")[0]
    assert "426.70" in belgium and "324.85" in belgium and "455.68" in belgium
    month = dashboard.months(record, EVENING)[-1]  # the mean of a month is the mean of its quarter-hours
    rows = [x[0] for x in record.execute("SELECT imbalanceprice FROM elia_ods134 WHERE datetime >= "
                                         "'2026-10-31T23:00:00Z' AND visible_from <= ?", (EVENING,))]
    assert month["month"] == "2026-11" and month["quarters"] == len(rows)
    assert month["mean"] == pytest.approx(sum(rows) / len(rows)) and month["max"] == max(rows)


def test_what_was_not_public_yet_is_not_shown(client, record, monkeypatch):
    monkeypatch.setattr(dbm, "now", lambda: "2026-11-09T10:30:00Z")  # before the next day is published
    t = tiles(client.get("/dashboard").text)
    assert "Not in the record" in t["Day-ahead price, tomorrow"] and "596.44" not in t["Imbalance price"]


def test_assets_and_parties_views(client, db, monkeypatch):
    monkeypatch.setattr(dbm, "now", lambda: EVENING)
    db.execute("INSERT INTO event (id, day, direction, at, imbalance, price, price_at, rank, drivers, main_driver, "
               "unexplained, visible_from) VALUES ('e1', '2026-11-09', 'shortfall', '2026-11-09T17:45:00Z', -1440, "
               "1234.34, '2026-11-09T18:00:00Z', 3, '{}', 'outages', 0, '2026-11-09T18:15:00Z')")
    db.execute("INSERT INTO dossier (id, title, decision, authority, url) VALUES ('creg_B1', 'LFC block agreement', "
               "'B1', 'CREG', 'https://www.creg.be/fr/publications/decision-b1')")
    quotes = [("FEBEG", "supports", "2026-01-01"), ("FEBEG", "opposes", "2026-01-01"),
              ("Febeliec", "opposes", "2026-01-01"), ("BOP", "opposes", "2027-01-01")]
    for i, (party, stance, seen) in enumerate(quotes):
        db.execute("INSERT INTO fact (id, kind, party_id, dossier_id, payload, source_title, url, published, "
                   "first_seen, visible_from) VALUES (?, 'quote', ?, 'creg_B1', ?, 'letter', 'https://creg.be', "
                   "?, ?, ?)", (f"f{i}", party, json.dumps({"party": party, "stance": stance}),
                                *[f"{seen}T00:00:00Z"] * 3))
    for i, change in enumerate([{"change": "new_unit", "unit": "Vilvoorde BESS 2", "mw": 100.0},
                                {"change": "new_brp", "name": "Some Trader AS"}]):  # seen live: no unit, no power
        db.execute("INSERT INTO fact (id, kind, payload, query, source_title, url, published, first_seen, "
                   "visible_from) VALUES (?, 'change', ?, 'https://q', 'ods179', 'https://u', ?, ?, ?)",
                   (f"c{i}", json.dumps(change), *["2026-11-01T00:00:00Z"] * 3))
    db.commit()
    a = client.get("/dashboard/assets").text
    assert ">100.0 MW</a>" in a and "new unit" in a and "Some Trader AS" not in a and "new brp" not in a
    assert ">1,234.34</a>" in a and "-1,440 MW" in a and 'value="What happened on 2026-11-09' in a
    assert "No forced outage is running in the notices of the record." in a
    p = client.get("/dashboard/parties").text
    assert '<b class="big">3</b> quotes' in p and "BOP" not in p  # a letter not public yet is not counted
    assert 'aria-label="Supports 1, Opposes 2"' in p and "stances labelled by a model" in p
    assert p.index("FEBEG") < p.index("Febeliec") and 'value="I meet FEBEG on Thursday. What should I know?"' in p
    assert "12 of 64 guessed" in p and "graded by a model" in p  # the measured failure stays on screen
