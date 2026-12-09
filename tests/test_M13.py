"""M13: the 5-second test: one of the six main questions in turn, shown for 5 seconds; only the question's number and
the result are stored; the scoreboard rate equals the rows."""
from fakes import fake_handler, fake_llm, understood
from fastapi.testclient import TestClient

from onrecord.evals import scoreboard
from onrecord.surfaces import web


def test_five_second_test_stores_only_question_and_result(db, monkeypatch):
    monkeypatch.setenv("QR_SECRET", "s3cret")
    client = TestClient(web.app)
    fake_handler(monkeypatch, db, n=2)
    db.commit()
    fake_llm(monkeypatch, *[understood()] * 3)
    assert client.get("/five").status_code == 403
    page = client.get("/five?k=s3cret").text
    assert f"Question 1 of 6:</b> {web.EXAMPLES[0]}" in page and 'id="five" hidden' in page and "Unit loss" in page
    r = client.post("/five", data={"i": 0, "passed": 1, "k": "s3cret"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/five?k=s3cret"
    assert f"Question 2 of 6:</b> {web.EXAMPLES[1]}" in client.get("/five?k=s3cret").text  # the next one in turn
    client.post("/five", data={"i": 1, "passed": 0, "k": "s3cret"})
    assert client.post("/five", data={"i": 6, "passed": 1, "k": "s3cret"}).status_code == 422
    assert [r[1] for r in db.execute("PRAGMA table_info(five)")] == ["id", "question", "passed"]
    assert scoreboard.data(db)["five"] == {"passed": 1, "n": 2}
    assert "on a phone 50% (1 of 2)" in " ".join(client.get("/scoreboard").text.split())
