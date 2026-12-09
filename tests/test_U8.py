"""U8: a digest ends, folded under "More", with the items it checked and left out for the profile, and why."""
from onrecord import ask as askm
from onrecord.render import card, text
from onrecord.surfaces import digest
from tests.fakes import AS_OF, fake_llm, understood
from tests.test_U1_U7_Q1 import Q1, week  # noqa: F401  (fixture)


def test_digest_says_what_it_left_out(week, db):  # noqa: F811
    db.execute("INSERT INTO user (id, channel, profile) VALUES ('mail:a@x', 'mail', 'storage')")
    a = digest.run(db, dict(db.execute("SELECT * FROM user").fetchone()), AS_OF)
    # storage shows the outage and the 60 MW unit; the new BRP and the mFRR story are other products, the 5 MW unit
    # is below its 25 MW rule
    assert a.left_out == ("3 other items checked, left out: 2 about another product, 1 below the rarity thresholds "
                          "of Storage and new entrants.")
    assert all(a.left_out not in ln.text for ln in a.lines)  # never a line of the answer
    assert f'<details class="left-out"><summary>More</summary>{a.left_out}</details>' in text.html_lines(a)
    assert text.plain(a).endswith(f"More: {a.left_out}\n{text.receipt(a)}")
    hidden = [b for c in card.cards(a) for b in c["body"] if b.get("id") == "left-out"]
    assert hidden and hidden[0]["isVisible"] is False


def test_q1_asked_does_not_get_it(week, db, monkeypatch):  # noqa: F811
    fake_llm(monkeypatch, understood("Q1"))
    a = askm.ask(Q1, conn=db, profile="storage", as_of=AS_OF)
    assert a.left_out is None and "left_out" not in a.to_dict() and "More" not in text.plain(a)
