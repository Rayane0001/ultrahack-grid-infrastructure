"""V12: every production answer of the day is audited at night; a person named in a logged answer is counted and its
answer listed on the scoreboard, with the number of answers audited."""
import json
from datetime import UTC, datetime

from fakes import fake_handler, fake_llm, understood
from fastapi.testclient import TestClient

from onrecord import db as dbm
from onrecord.ask import ask
from onrecord.evals import audit
from onrecord.surfaces import web

NOW = datetime(2026, 12, 10, 1, 0, tzinfo=UTC)


def test_a_person_slipped_into_a_logged_answer_is_counted(db, monkeypatch):
    fake_handler(monkeypatch, db, n=2)
    fake_llm(monkeypatch, understood(), understood(), understood())
    clean, planted, old = (ask(q, conn=db, as_of="2026-11-12T12:00:00Z") for q in ("What tripped?", "And then?", "?"))
    row = json.loads(db.execute("SELECT answer FROM answer_log WHERE id = ?", (planted.id,)).fetchone()[0])
    row["lines"][0]["text"] = "According to Mr. Dupont the unit tripped."  # as if the verifier had let it through
    db.execute("UPDATE answer_log SET answer = ? WHERE id = ?", (json.dumps(row), planted.id))
    db.execute("UPDATE answer_log SET at = '2026-12-09T15:00:00Z'")
    db.execute("UPDATE answer_log SET at = '2026-12-08T15:00:00Z' WHERE id = ?", (old.id,))  # another day
    db.execute("INSERT INTO link_check VALUES (?, '2026-12-10', 404, 0)", (clean.lines[1].source.url,))
    db.commit()
    m = audit.nightly(db, NOW)
    assert (m["answers"], m["person"], m["quote"], m["dead_link"]) == (2, [planted.id], [], [clean.id, planted.id])
    assert audit.nightly(db, datetime(2026, 12, 9, 15, tzinfo=UTC))["answers"] == 1  # only the day before the run
    db.execute("DELETE FROM journal WHERE text LIKE 'V12 audit:%' AND id = (SELECT max(id) FROM journal)")
    db.commit()
    page = " ".join(TestClient(web.app).get("/scoreboard").text.split())
    assert (f"Persons named in 2 production answers since 2026-12-09: 1 (answers {planted.id}). Quotes not found "
            "word for word: 0.") in page


def test_nothing_audited_yet_is_said(db):
    page = " ".join(TestClient(web.app).get("/scoreboard").text.split())
    assert "the nightly audit of production answers has not run yet on this server (V12)" in page
    assert audit.totals(db) is None and dbm.now()
