"""S2: a Teams message gets the same answer as the web page, as Markdown with its links, a chart when there is one and
Teams' thumbs feeding the ratings; the conversation is the only thing stored; push fails loudly without keys. The
Teams service itself is checked end to end by hand (README), not offline."""
import json

import pytest
from fakes import fake_handler, fake_llm, understood

from onrecord.surfaces import teams


def answered(db, monkeypatch):
    rows = fake_handler(monkeypatch, db)
    db.commit()
    fake_llm(monkeypatch, understood(), choose=[rows[0]["id"]])
    return teams.reply("What tripped last night?", "19:abc", "https://smba.example/emea/")


def test_reply_is_the_answer_in_markdown(db, monkeypatch):
    a = answered(db, monkeypatch)
    [m] = teams.messages(a)
    assert "**FACT** Unit loss 100 MW" in m.text and "](https://x/0)" in m.text and "<sub>" not in m.text
    assert m.channel_data.feedback_loop.type == "default"  # thumbs up/down under the answer
    row = db.execute("SELECT channel, conversation FROM user WHERE id = 'teams:19:abc'").fetchone()
    assert row["channel"] == "teams" and json.loads(row["conversation"]) == {"service_url": "https://smba.example/emea/"}


def test_thumbs_become_ratings(db, monkeypatch):
    a = answered(db, monkeypatch)
    teams.sent("msg-1", a.id)
    assert teams.rate("msg-1", "like") and not teams.rate("msg-2", "like") and not teams.rate("msg-1", "laugh")
    assert db.execute("SELECT rating FROM answer_log WHERE id = ?", (a.id,)).fetchone()[0] == "useful"


def test_chart_inline_and_long_answers_split(db, monkeypatch):
    a = answered(db, monkeypatch)
    a.chart = {"mark": "point", "data": {"values": [{"x": 1}]}, "encoding": {"x": {"field": "x"}}}
    assert teams.messages(a)[-1].attachments[0].content_url.startswith("data:image/png;base64,")
    monkeypatch.setattr(teams, "MAX_CHARS", 120)
    ms = teams.messages(a)
    assert len(ms) > 1 and all(len(m.text) <= 400 for m in ms) and ms[-1].attachments and not ms[0].attachments
    assert "Unit loss 100 MW" in "".join(m.text for m in ms)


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
