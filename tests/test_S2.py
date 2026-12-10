"""S2: a Teams message gets the same answer as the web page, as an Adaptive Card with its links, a chart when there is
one and Teams' thumbs feeding the ratings; while it works, the running step is shown; the conversation is the only
thing stored; push fails loudly without keys. The Teams service itself is checked end to end by hand (README), not
offline."""
import asyncio
import json
import time
from types import SimpleNamespace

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


def test_a_line_without_source_leaves_no_empty_column():
    from onrecord.answer import Answer, Line, Receipt, Searched
    from onrecord.render import card

    a = Answer("Q1", "en", "2026-12-08T16:35:00Z", [Line(kind="absence", text="Nothing new.")],
               Searched([], "2026-12-01", "2026-12-08", 0), Receipt(), notice="No profile set.")

    def empty(node):  # Teams shows "card unsupported" for the whole card when one container is empty
        if isinstance(node, dict):
            return any(k in ("items", "columns", "body") and v == [] or empty(v) for k, v in node.items())
        return isinstance(node, list) and any(empty(x) for x in node)

    [c] = card.cards(a)
    assert not empty(c) and "Nothing new." in json.dumps(c)
    assert c["fallbackText"] == "No profile set.\nNOT FOUND: Nothing new."  # where Teams cannot show the card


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


class Stream:
    """Stand-in for the SDK's HttpStream: status lines, then one last message."""
    def __init__(self, refused=False):
        self.status, self.last, self.refused = [], None, refused

    def update(self, text):
        self.status.append(text)

    def emit(self, message):
        self.last = message

    async def close(self):
        if self.refused:
            raise RuntimeError("403 ContentStreamNotAllowed")
        return SimpleNamespace(id="stream-1")


def asked(db, monkeypatch, stream):
    a = answered(db, monkeypatch)

    def reply(text, conversation, service_url, progress):
        for step in ("understand", "search", "choose", "verify", "analysis"):  # every step ask() reports
            progress(step)
            time.sleep(0.05)
        return a
    monkeypatch.setattr(teams, "reply", reply)
    monkeypatch.setattr(teams, "STATUS_EVERY", 0.01)
    plain = []

    async def send(m):
        plain.append(m)
        return SimpleNamespace(id="plain-1")
    activity = SimpleNamespace(conversation=SimpleNamespace(id="19:abc"), service_url=None, locale="fr-BE")
    asyncio.run(teams.answer(SimpleNamespace(activity=activity, send=send), "Why?", stream))
    return a, plain


def test_running_step_is_shown_then_the_card_ends_the_stream(db, monkeypatch):
    stream = Stream()
    a, plain = asked(db, monkeypatch, stream)
    assert stream.status == [teams.word("fr", f"doing_{s}") for s in ("understand", "search", "choose", "verify")]
    assert "Unit loss 100 MW" in card_text(stream.last) and not plain
    assert db.execute("SELECT answer_id FROM teams_sent WHERE activity_id = 'stream-1'").fetchone()[0] == a.id


def test_answer_still_arrives_when_teams_refuses_the_stream(db, monkeypatch):
    a, plain = asked(db, monkeypatch, Stream(refused=True))
    assert "Unit loss 100 MW" in card_text(plain[0])
    assert db.execute("SELECT answer_id FROM teams_sent WHERE activity_id = 'plain-1'").fetchone()[0] == a.id
    assert db.execute("SELECT 1 FROM journal WHERE kind = 'error' AND text LIKE 'teams status lines%'").fetchone()


def test_welcome_in_the_user_language():
    assert teams.welcome("fr-FR").startswith("**On Record** répond") and "storage" in teams.welcome("fr-FR")
    assert teams.welcome("ja-JP").startswith("**On Record** answers")


def test_push_without_keys_fails_loudly(db):
    with pytest.raises(RuntimeError, match="Teams is not configured"):
        teams.push(db, {"id": "teams:19:abc", "conversation": None}, text="Digest")


def test_follow_up_buttons_per_answer_type():  # F12 under every answer, Q7 under a price event, Q5 under a file
    from onrecord.answer import Answer, Line, Receipt, Searched
    from onrecord.render import card

    def buttons(kind, lines, lang="en", brief=False):
        a = Answer(kind, lang, "2026-12-08T16:35:00Z", lines, Searched([], "2026-12-01", "2026-12-08", 0), Receipt(),
                   brief_available=brief)
        c = card.cards(a)[-1]
        sent = [b["data"]["msteams"] for b in c.get("actions", [])]
        assert all(m["type"] == "messageBack" and m["text"] in (b["title"], "yes") and m["displayText"] == b["title"]
                   for m, b in zip(sent, c.get("actions", []), strict=True))  # the chat shows the button's words
        return [b["title"] for b in c.get("actions", [])]

    fact, quote = Line(kind="fact", text="A fact."), Line(kind="quote", text="A quote.")
    assert buttons("Q2", [fact], brief=True) == ["Full brief", "Are you sure?", "Is there a spike risk now?"]
    assert buttons("Q3", [fact, quote]) == ["Are you sure?", "Who supports it and who opposes it?", "Our analysis"]
    assert buttons("Q3", [fact]) == ["Are you sure?", "Our analysis"]  # no letter in the record: no such question
    assert buttons("Q1", [fact], lang="fr") == ["Vous êtes sûr ?", "Notre analyse"]
    assert buttons("digest", []) == [] and buttons("proof", [fact]) == []
    assert "Receipt" not in json.dumps(card.cards(Answer("digest", "en", "2026-12-08T16:35:00Z", [], Searched(
        [], "2026-12-08", "2026-12-08", 0), Receipt(), notice="Digest: every morning."))[0])  # a command, not an answer


def test_every_step_ask_reports_has_a_status():  # 'our analysis' on Teams: KeyError('analysis'), answer lost (10 Dec)
    import re
    from pathlib import Path

    assert set(re.findall(r'\bstep\("(\w+)"', Path("onrecord/ask.py").read_text())) <= set(teams.NEXT)


def test_explain_this_error_says_what_failed(db, monkeypatch):  # it answered "not covered" (Teams, 10 Dec 2026)
    real = teams.ask
    monkeypatch.setattr(teams, "ask", lambda *a, **k: (_ for _ in ()).throw(KeyError("analysis")))
    assert teams.reply("Our analysis?", "19:abc", None) == teams.FAILED
    monkeypatch.setattr(teams, "ask", real)
    a = teams.reply("explain this error", "19:abc", None)
    assert a.type == "proof" and "failed in our code" in a.lines[0].text and "KeyError('analysis')" in a.lines[0].text
    assert a.lines[0].source.url.endswith("/journal")
    fake_llm(monkeypatch, understood("other", topic="error"))  # another conversation's failure is not theirs
    assert teams.reply("explain this error", "19:other", None).type != "proof"


def test_a_profile_set_in_one_channel_thread_holds_in_the_next(db, monkeypatch):  # testers, 10 Dec: 'profile
    from onrecord import ask as askm  # storage' was forgotten in the next thread of the same channel

    chan = "teams:19:x@thread.tacv2"
    askm.ask("profile storage", conn=db, user=f"{chan};messageid=1", channel="teams")
    rows = fake_handler(monkeypatch, db)
    db.commit()
    seen = []
    monkeypatch.setattr(askm, "_channel_profile", lambda conn, uid, f=askm._channel_profile: seen.append(
        f(conn, uid)) or seen[-1])
    fake_llm(monkeypatch, understood(), choose=[rows[0]["id"]])
    askm.ask("What tripped last night?", conn=db, user=f"{chan};messageid=2", channel="teams")
    assert seen == ["storage"]
