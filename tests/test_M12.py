"""M12: an Elia expert asks their own questions for a role and rates each line; stored with role and question only;
the scoreboard's share per role equals the stored rows; the questions join the stretch set as `source: elia-expert`."""
import pytest
import yaml
from fakes import fake_handler, fake_llm, understood
from fastapi.testclient import TestClient

from onrecord.evals import human, scoreboard
from onrecord.surfaces import web


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("QR_SECRET", "s3cret")
    return TestClient(web.app)


def test_expert_rates_each_line_and_nothing_personal_is_stored(client, db, monkeypatch, tmp_path):
    fake_handler(monkeypatch, db, n=2)
    db.commit()
    fake_llm(monkeypatch, understood(), understood())
    assert client.get("/review?role=reserves").status_code == 403  # the link carries the secret
    assert client.get("/review?role=nobody&k=s3cret").status_code == 422
    page = client.get("/review?role=reserves&k=s3cret").text
    assert "Review for aFRR/mFRR reserves (BSP)" in page
    r = client.post("/review", data={"q": "What tripped last night?", "role": "reserves", "k": "s3cret"})
    first = db.execute("SELECT max(id) FROM answer_log").fetchone()[0]
    assert r.text.count("Useful for my role") == 2 and f"/review/rate/{first}/1?role=reserves" in r.text
    rate = f"/review/rate/{first}/{{}}?role=reserves&k=s3cret"
    assert client.post(rate.format(0), data={"rating": "useful"}).status_code == 204
    assert client.post(rate.format(1), data={"rating": "useful"}).status_code == 204
    assert client.post(rate.format(1), data={"rating": "not_useful"}).status_code == 204  # changed mind: one row
    assert client.post(rate.format(2), data={"rating": "useful"}).status_code == 404  # no third line
    assert client.post(f"/review/rate/{first}/0?role=reserves&k=bad", data={"rating": "useful"}).status_code == 403
    client.post("/review", data={"q": "Any outage today?", "role": "storage", "k": "s3cret"})
    second = db.execute("SELECT max(id) FROM answer_log").fetchone()[0]
    client.post(f"/review/rate/{second}/0?role=storage&k=s3cret", data={"rating": "useful"})
    cols = [r[1] for r in db.execute("PRAGMA table_info(review)")]
    assert cols == ["answer_id", "line", "role", "question", "rating", "at"]  # no name, no email, no cookie
    assert scoreboard.data(db)["experts"] == [{"role": "reserves", "useful": 1, "n": 2},
                                              {"role": "storage", "useful": 1, "n": 1}]
    assert "reserves: 50% (1 of 2) of the lines they rated" in " ".join(client.get("/scoreboard").text.split())

    stretch = tmp_path / "stretch.yaml"
    stretch.write_text("- {id: x-1, lang: en, as_of: '2026-11-12T12:00:00Z', q: 'Any outage today?'}\n")
    db.commit()
    assert human.experts(str(tmp_path / "test.db"), stretch) == 1  # the other question is already a case
    assert human.experts(str(tmp_path / "test.db"), stretch) == 0  # once
    case = yaml.safe_load(stretch.read_text())[-1]
    assert {k: case[k] for k in ("source", "profile", "lang", "q")} == {
        "source": "elia-expert", "profile": "reserves", "lang": "en", "q": "What tripped last night?"}
