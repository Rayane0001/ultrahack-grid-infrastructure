"""F12: "are you sure?" after an answer: each line with how it was made and its check redone now."""
import httpx
from fakes import AS_OF, SEARCHED, fake_llm, understood

from onrecord import ask as askm
from onrecord import db as dbm
from onrecord.facts import positions
from onrecord.questions import Candidates, item, proof
from onrecord.render import mw, t

LETTER = "FEBEG fully supports the proposal to lower the total costs of balancing for all market parties."
QUERY = "https://opendata.elia.be/api/explore/v2.1/catalog/datasets/ods202/records?where=x"


def facts(db):
    positions.add_doc(db, "d1", "creg", "https://www.creg.be/b3047", "FEBEG response letter", "2025-07-17", LETTER)
    out = dbm.add_fact(db, kind="measure", source_title="Elia Open Data ods202", url="https://x/ods202",
                       published="2026-11-09T17:56:00Z", visible_from="2026-11-09T17:56:00Z", payload={"mw": 1030},
                       key="o1", query=QUERY)
    quote = dbm.add_fact(db, kind="quote", source_title="FEBEG response letter", url="https://www.creg.be/b3047",
                         published="2025-07-17", visible_from="2025-07-17", key="q1",
                         payload={"quote": "lower the total costs of balancing", "doc_id": "d1", "party": "FEBEG"})
    db.commit()
    return [dbm.visible(db, AS_OF, "id = ?", (f,))[0] for f in (out, quote)]


def test_are_you_sure_redoes_each_check(db, monkeypatch):
    rows, real = facts(db), askm.handler

    def q2(conn, u, as_of, profile):
        text, allowed = t("en", "stale", source=f"TIHANGE 3 lost {mw(1030, 'en')}", since="now")
        return Candidates([item(rows[0], text, allowed), item(rows[1], 'FEBEG, supports: "lower the total costs of '
                                                           'balancing"', [], kind="quote")], SEARCHED, ordered=True)

    monkeypatch.setattr(askm, "handler", lambda qtype: q2 if qtype == "Q2" else real(qtype))
    calls = fake_llm(monkeypatch, understood("Q2"), *[understood("proof")] * 3)
    monkeypatch.setattr(proof, "rerun", lambda url: [1, -1029.6, 2026.0])
    first = askm.ask("Why was the price high on 9 November?", conn=db, user="web:u1", channel="web", as_of=AS_OF)
    sure = askm.ask("Are you sure these are real facts?", conn=db, user="web:u1", channel="web", as_of=AS_OF)
    assert sure.type == "proof" and calls["choose"] == 0 and sure.receipt.lines_rejected == 0
    assert sure.notice.startswith(f"How the {len(first.lines)} lines of the answer")
    out, quote = sure.lines
    assert out.text.startswith("«TIHANGE 3 lost 1,030 MW not up to date since now.»")  # the whole line
    assert "queried again just now. Its reply holds, as is: 1,030 MW (1 of the line's 1 quantities)" in out.text
    assert out.query == QUERY and out.source.title == "Elia Open Data ods202"  # the same link, one tap away
    assert "found word for word" in quote.text and "NOT" not in quote.text
    db.execute("UPDATE doc SET text = 'rewritten letter' WHERE id = 'd1'")  # the stored copy no longer holds it
    db.commit()
    again = askm.ask("Are you sure?", conn=db, user="web:u1", channel="web", as_of=AS_OF)
    assert "NOT found word for word" in again.lines[1].text  # said, not hidden; same answer checked twice

    def down(url):
        raise httpx.ConnectTimeout("timed out")

    monkeypatch.setattr(proof, "rerun", down)
    lost = askm.ask("Are you sure?", conn=db, user="web:u1", channel="web", as_of=AS_OF).lines[0].text
    assert "does not answer right now" in lost
    assert "ConnectTimeout" in db.execute("SELECT text FROM journal WHERE kind = 'error'").fetchone()[0]  # why, kept


def test_a_figure_is_in_the_reply_at_the_decimals_shown():
    assert proof.in_reply("1,440", [-1439.866], "en") and proof.in_reply("1.234,34", [1234.34], "de")
    assert proof.in_reply("15\u202f000,00", [-15000.0], "fr") and not proof.in_reply("1,441", [-1439.866], "en")


def test_a_value_found_keeps_its_minus_sign():
    assert proof.with_unit("1,000.00", "lowest -1,000.00 EUR/MWh on 4 December") == "-1,000.00 EUR/MWh"


def test_every_kind_of_line_gets_a_check(db):
    from onrecord.answer import Line, Source

    src = Source("CREG decision (B)3143", "https://www.creg.be/b3143", "2026-02-05", "2026-02-05")
    lines = [Line(kind="tally", text="On T&C BRP: oppose: FEBEG.", source=src), Line(kind="fact", text="Counted."),
             Line(kind="absence", text="Nothing found.")]
    texts = [proof.check(db, line, "en").line.text for line in lines]
    assert "Read by code from CREG decision (B)3143" in texts[0] and "figures" not in texts[0]
    assert "no single source" in texts[1] and "Nothing found, said as such" in texts[2]


def test_nothing_to_check(db, monkeypatch):
    db.executemany("INSERT INTO eval_run (at, measures, failures) VALUES (?, ?, '[]')",
                   [("2026-11-11T01:03:01Z", '{"questions": 42, "wrong": 12}'),
                    ("2026-12-08T01:03:01Z", '{"questions": 42, "wrong": 1}')])  # after AS_OF: not known then
    db.commit()
    fake_llm(monkeypatch, understood("proof"))
    a = askm.ask("How often are you wrong?", conn=db, user="web:new", channel="web", as_of=AS_OF)
    assert "wrong on 12 of 42 held-out questions" in a.lines[0].text  # the measured figure first, not "ask first"
    assert a.lines[0].source.url.endswith("/scoreboard")
    assert a.lines[1].kind == "absence" and a.lines[1].text.startswith("Ask a question first")
    assert "No earlier answer" in a.notice and "word for word" in a.notice  # "are you a ChatGPT wrapper?": the method
    assert "scoreboard" in a.notice
