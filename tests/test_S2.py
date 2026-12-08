"""S2: a Teams message gets the same answer as the web page, as an Adaptive Card with its links, a chart when there
is one and Teams' thumbs feeding the ratings; the conversation is the only thing stored; push fails loudly without
keys. The Teams service itself is checked end to end by hand (README), not offline."""
import json

import pytest
from fakes import fake_handler, fake_llm, understood
from fastapi.testclient import TestClient

from onrecord.surfaces import teams


def answered(db, monkeypatch):
    rows = fake_handler(monkeypatch, db)
    db.commit()
    fake_llm(monkeypatch, understood(), choose=[rows[0]["id"]])
    return teams.reply("What tripped last night?", "19:abc", "https://smba.example/emea/")


def card_text(m) -> str:
    return json.dumps([a.content for a in m.attachments], ensure_ascii=False)


def test_reply_is_the_answer_as_a_card(db, monkeypatch):
    a = answered(db, monkeypatch)
    [m] = teams.messages(a)
    assert m.attachments[0].content_type == "application/vnd.microsoft.card.adaptive"
    body = card_text(m)
    assert '"FACT"' in body and "Unit loss 100 MW" in body and "](https://x/0)" in body and "Receipt" in body
    assert m.channel_data.feedback_loop.type == "default"  # thumbs up/down under the answer
    row = db.execute("SELECT channel, conversation FROM user WHERE id = 'teams:19:abc'").fetchone()
    assert row["channel"] == "teams" and json.loads(row["conversation"]) == {"service_url": "https://smba.example/emea/"}


def test_thumbs_become_ratings(db, monkeypatch):
    a = answered(db, monkeypatch)
    teams.sent("msg-1", a.id)
    assert teams.rate("msg-1", "like") and not teams.rate("msg-2", "like") and not teams.rate("msg-1", "laugh")
    assert db.execute("SELECT rating FROM answer_log WHERE id = ?", (a.id,)).fetchone()[0] == "useful"


def test_chart_in_the_card_and_long_answers_split(db, monkeypatch):
    from onrecord.render import card
    from onrecord.surfaces import web

    monkeypatch.setenv("QR_SECRET", "s3cret")
    monkeypatch.setenv("PUBLIC_URL", "https://onrecord.example")
    a = answered(db, monkeypatch)
    a.chart = {"title": "Price", "data": {"values": [{"x": 1}]}, "mark": "point", "encoding": {"x": {"field": "x"}}}
    db.execute("UPDATE answer_log SET answer = ? WHERE id = ?", (json.dumps(a.to_dict()), a.id))
    db.commit()
    url = teams.chart_url(a.id)
    assert url.startswith(f"https://onrecord.example/chart/{a.id}/") and url in card_text(teams.messages(a)[-1])
    client = TestClient(web.app)  # Teams fetches the image with no cookie: the signed link alone opens it
    assert client.get(url.removeprefix("https://onrecord.example")).content[:4] == b"\x89PNG"
    assert client.get(f"/chart/{a.id}/{'0' * 32}.png").status_code == 403
    assert client.head(url.removeprefix("https://onrecord.example")).status_code == 200
    monkeypatch.setattr(card, "MAX_BYTES", 300)
    ms = teams.messages(a)
    assert len(ms) > 1 and url in card_text(ms[-1]) and url not in card_text(ms[0])
    assert "Unit loss 100 MW" in "".join(card_text(m) for m in ms)


def test_failure_is_said_and_journaled(db, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("model down")
    monkeypatch.setattr(teams, "ask", boom)
    assert teams.reply("Why?", "19:abc", None) == teams.FAILED
    assert db.execute("SELECT 1 FROM journal WHERE kind = 'error' AND text LIKE 'teams answer failed%'").fetchone()
    assert teams.messages(teams.FAILED)[0].text == teams.FAILED
    monkeypatch.setattr(teams, "ask", lambda *a, **k: (_ for _ in ()).throw(teams.llm.LLMBusy("NVIDIA API 429")))
    assert teams.reply("Why?", "19:abc", None) == teams.llm.BUSY  # quota: ask again, not "failed"


def test_welcome_in_the_user_language():
    assert teams.welcome("fr-FR").startswith("**On Record** répond") and "storage" in teams.welcome("fr-FR")
    assert teams.welcome("ja-JP").startswith("**On Record** answers")


def test_push_without_keys_fails_loudly(db):
    with pytest.raises(RuntimeError, match="Teams is not configured"):
        teams.push(db, {"id": "teams:19:abc", "conversation": None}, text="Digest")
