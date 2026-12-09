"""S4 web page behind the QR secret, S5 ratings, O6 health."""
import pytest
from fakes import fake_handler, fake_llm, understood
from fastapi.testclient import TestClient

from onrecord.surfaces import web


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("QR_SECRET", "s3cret")
    web.recent.clear()
    return TestClient(web.app)


def test_qr_gate(client):
    assert client.get("/").status_code == 403
    assert client.get("/?k=wrong").status_code == 403
    r = client.get("/?k=s3cret", follow_redirects=False)
    assert r.status_code == 303 and "or_key" in r.cookies
    assert client.get("/").status_code == 200


def test_ask_rate_and_pages(client, db, monkeypatch):
    fake_handler(monkeypatch, db, n=2)
    db.commit()  # the page answers on its own connection
    fake_llm(monkeypatch, understood())
    client.get("/?k=s3cret")
    r = client.post("/ask", data={"q": "What tripped last night?"})
    assert r.status_code == 200 and "Unit loss" in r.text and 'class="line fact"' in r.text
    answer_id = db.execute("SELECT max(id) FROM answer_log").fetchone()[0]
    assert f'/rate/{answer_id}' in r.text
    assert client.post(f"/rate/{answer_id}", data={"rating": "useful"}).status_code == 204
    assert db.execute("SELECT rating FROM answer_log WHERE id=?", (answer_id,)).fetchone()[0] == "useful"
    assert client.post(f"/rate/{answer_id}", data={"rating": "meh"}).status_code == 422
    assert client.get(f"/note/{answer_id}").status_code == 200
    assert client.get("/sources").status_code == 200 and client.get("/journal").status_code == 200


def test_home_offers_questions_the_nightly_set_checks(client):
    from onrecord.evals.run import questions
    client.get("/?k=s3cret")
    home = client.get("/").text
    assert len(web.EXAMPLES) == 6 and set(web.EXAMPLES) <= {q["q"] for q in questions()}
    assert all(f'<button name="q" value="{q}">' in home for q in web.EXAMPLES)


def test_stream(client, db, monkeypatch):
    fake_handler(monkeypatch, db, n=2)
    db.commit()  # the page answers on its own connection
    fake_llm(monkeypatch, understood())
    client.get("/?k=s3cret")
    body = client.get("/ask/stream", params={"q": "What tripped?"}).text
    assert "event: step" in body and "event: done" in body and "Unit loss" in body


def test_stream_says_when_the_model_is_over_quota(client, db, monkeypatch):
    def busy(*a):
        raise web.llm.LLMBusy("NVIDIA API 429")
    monkeypatch.setattr(web, "run", busy)
    client.get("/?k=s3cret")
    body = client.get("/ask/stream", params={"q": "What tripped?"}).text
    assert "event: failed" in body and "Ask again in a minute" in body
    form = client.post("/ask", data={"q": "What tripped?"})  # same sentence without JavaScript
    assert form.status_code == 200 and '<p class="failed" role="alert">The model is over its quota' in form.text


def test_rate_limit(client, monkeypatch):
    client.get("/?k=s3cret")
    monkeypatch.setattr(web, "RATE", (0, 60))
    assert client.post("/ask", data={"q": "x"}).status_code == 429


def test_health_public(client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    h = client.get("/health").json()
    assert {"sources", "last_job", "last_eval", "not_configured"} <= h.keys()


def test_search_console_file_public_and_only_ours(client):
    assert client.get(f"/{web.GSC}").text == f"google-site-verification: {web.GSC}"
    assert client.get("/google0000000000000000.html").status_code == 404  # nobody else can claim the site
