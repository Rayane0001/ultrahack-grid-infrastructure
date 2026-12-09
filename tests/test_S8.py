"""S8: /ahead lists the outlook views (Q8 critical now, Q9 next 36 hours, Q10 last hour), three lines each then
"more", linked from the home page without a tab. Each view is the answer the ask box gives; now and the coming hours
are asked on request without a model (one answer a minute), the last hour is the worker's report."""
import html

import pytest
from fastapi.testclient import TestClient
from test_Q8 import feeds

from onrecord import db as dbm
from onrecord.collect.meteoalarm import DISCLAIMER
from onrecord.surfaces import report, web

RED = "Germany: red weather warning in force in"  # the count that follows is a link to its query
SPLIT = '<section class="board view"'


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("QR_SECRET", "s3cret")
    web.recent.clear()
    c = TestClient(web.app)
    c.get("/?k=s3cret")
    return c


def at(monkeypatch, now):
    monkeypatch.setattr(dbm, "now", lambda: now)


def rows(db, where="origin LIKE 'report:%'"):
    return [r[0] for r in db.execute(f"SELECT id FROM answer_log WHERE {where} ORDER BY id")]


def test_three_views_of_three_lines_linked_from_home(client, db, monkeypatch):
    home = client.get("/").text
    assert '<a href="/ahead">' in home and "/ahead" not in home.split("</nav>")[0]  # a link, not a sixth tab
    feeds(db)
    at(monkeypatch, "2026-12-09T17:00:00Z")
    assert report.hourly(db) == 5  # 4 profiles and no profile
    db.commit()
    assert client.get("/outlook").status_code == 404  # Microsoft host + /outlook: Chrome flagged it as phishing, 9 Dec
    r = client.get("/ahead")
    now, ahead, hour = r.text.split(SPLIT)[1:]
    assert r.status_code == 200 and all(0 < v.count('<li class="line ') <= 3 for v in (now, ahead, hour))
    assert RED in now and r.text.count(html.escape(DISCLAIMER)) == 1  # their disclaimer, once on the page
    # what is not in force is said, with the time of the answer
    assert '<li class="line absence"' in now and "As of 09 Dec, 18:00" in now
    assert "No day-ahead price is in the record" in ahead
    assert RED in hour  # first read within the hour: new once
    for view in (now, ahead, hour):  # every line that states a fact carries its source link and its date
        assert view.count('<li class="line fact"') == view.count('<div class="src"><a href="http')
        assert 'class="receipt"' not in view and '>More</button>' in view
    # one answer a minute for each view asked on request, and the previous copy is not kept
    before = rows(db)
    client.get("/ahead")
    assert rows(db) == before and len(rows(db, "origin = 'report:now'")) == 1
    at(monkeypatch, "2026-12-09T17:02:00Z")
    client.get("/ahead")
    after = rows(db)
    assert len(after) == len(before) and after != before and not rows(db, "origin = 'live'")


def test_more_is_the_full_answer_of_the_ask_box(client, db, monkeypatch):
    feeds(db)
    at(monkeypatch, "2026-12-09T17:00:00Z")
    report.hourly(db)
    db.commit()
    r = client.post("/ahead/now")
    assert r.status_code == 200 and r.text.count('<li class="line ') > 3 and 'class="receipt"' in r.text
    assert "What is critical right now?" in r.text and len(rows(db, "origin = 'live'")) == 1  # a visitor's question
    at(monkeypatch, "2026-12-09T17:40:00Z")  # the last hour, in full, is the hour of the report shown
    assert RED in client.post("/ahead/hour").text
    assert client.post("/ahead/nothing").status_code == 404


def test_a_report_that_is_missing_or_old_is_said(client, db, monkeypatch):
    at(monkeypatch, "2026-12-09T17:00:00Z")
    hour = client.get("/ahead").text.split(SPLIT)[3]
    assert "No hourly report has been written yet." in hour and '<li class="line ' not in hour
    report.hourly(db)
    db.commit()
    assert "Nothing new since" in client.get("/ahead").text.split(SPLIT)[3]
    at(monkeypatch, "2026-12-09T20:00:00Z")
    hour = client.get("/ahead").text.split(SPLIT)[3]
    assert "No report has been written since 09 Dec, 18:00." in hour


def test_read_for_the_visitors_profile(client, db, monkeypatch):
    feeds(db)
    at(monkeypatch, "2026-12-09T17:00:00Z")
    assert "No profile set" in client.get("/ahead").text
    uid = client.cookies["or_uid"]
    db.execute("INSERT INTO user (id, channel, profile) VALUES (?, 'web', 'clients')", (f"web:{uid}",))
    db.commit()
    at(monkeypatch, "2026-12-09T17:02:00Z")
    page = client.get("/ahead").text
    assert "Germany: red" not in page and "Read for: " in page  # client relations follows Belgium only
