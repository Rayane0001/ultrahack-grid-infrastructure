"""S2: a Teams message gets the same answer as the web page, as Markdown with its links; the conversation is the only
thing stored; push fails loudly while Teams is not configured. The Teams SDK itself is not exercised offline."""
import json

import pytest
from fakes import fake_handler, fake_llm, understood

from onrecord.surfaces import teams


def test_reply_is_the_answer_in_markdown(db, monkeypatch):
    rows = fake_handler(monkeypatch, db)
    db.commit()
    fake_llm(monkeypatch, understood(), choose=[rows[0]["id"]])
    out = teams.reply("What tripped last night?", "19:abc", "https://smba.example/emea/")
    assert "**FACT** Unit loss 100 MW" in out and "](https://x/0)" in out
    row = db.execute("SELECT channel, conversation FROM user WHERE id = 'teams:19:abc'").fetchone()
    assert row["channel"] == "teams" and json.loads(row["conversation"]) == {"service_url": "https://smba.example/emea/"}


def test_failure_is_said_and_journaled(db, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("model down")
    monkeypatch.setattr(teams, "ask", boom)
    assert teams.reply("Why?", "19:abc", None) == teams.FAILED
    assert db.execute("SELECT 1 FROM journal WHERE kind = 'error' AND text LIKE 'teams answer failed%'").fetchone()


def test_push_without_keys_fails_loudly(db):
    with pytest.raises(RuntimeError, match="Teams is not configured"):
        teams.push(db, {"id": "teams:19:abc", "conversation": None}, text="Digest")
