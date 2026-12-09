"""O7: the journal shows since when the service runs, its collections, and every human intervention with its date."""
import pytest
from fastapi.testclient import TestClient

from onrecord import cli, interventions
from onrecord import db as dbm
from onrecord.surfaces import web


def test_journal_counts_runs_and_lists_every_intervention(db):
    for kind, text in [("job", "worker started"), ("collected", "ods134: 4 new"), ("collected", "creg: 0 new"),
                       ("error", "collection of creg failed"), ("job", "worker started")]:
        dbm.log(db, kind, text)
    assert cli.main(["journal", "note", "VM .env: model switched by hand"]) == 0
    with pytest.raises(ValueError):
        interventions.note(db, " ")
    s = interventions.summary(db)
    assert (s["collected"], s["failed"], s["restarts"]) == (2, 1, 1) and s["days"] < 1
    people = interventions.listed(db)
    assert people[0]["what"] == "VM .env: model switched by hand" and people[0]["source"] == "journal"
    assert any(p["what"].startswith("First deploy to the Azure VM") and "d5ede13" in p["source"] for p in people)
    page = " ".join(TestClient(web.app).get("/journal").text.split())
    assert "2 collections done, 1 failed, the worker restarted 1 times" in page
    assert f"What a person had to do ({len(people)})" in page and "model switched by hand" in page


def test_a_database_never_run_says_so(db):
    assert "The worker has not started on this database yet." in TestClient(web.app).get("/journal").text
