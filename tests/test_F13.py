"""F13: "our analysis", only when asked. Free reasoning under the sourced lines and apart from them; the facts in it
stay locked: a sentence with a figure, an organisation or a person the record does not hold is deleted and counted."""
import yaml
from fakes import AS_OF, SEARCHED, understood

from onrecord import ask as askm
from onrecord import db as dbm
from onrecord import llm
from onrecord.evals import run as evals
from onrecord.facts import positions
from onrecord.questions import Candidates, item
from onrecord.render import mw, t
from onrecord.render.card import cards
from onrecord.render.text import html_lines, markdown, plain

LETTER = ("FEBEG fully supports the proposal to lower the total costs of balancing for all market parties. "
          "FEBEG asks Elia to publish the activation data before the change enters into force.")
POINTS = [{"kind": "why", "text": "A federation of generators gains when balancing costs fall for its members.",
           "based_on": ["Q"]},
          {"kind": "ask", "text": "Ask which activation data they miss today.", "based_on": []}]


def setup(db, monkeypatch, points=POINTS, position="Go to the meeting expecting support, with a data request."):
    positions.add_doc(db, "d1", "creg", "https://www.creg.be/b3047", "FEBEG response letter", "2025-07-17", LETTER)
    db.execute("INSERT INTO party (id, name, type) VALUES ('p_febeg', 'FEBEG', 'federation')")
    db.execute("INSERT INTO party_alias (alias, party_id) VALUES ('febeg', 'p_febeg')")
    quote = {"doc_id": "d1", "party": "FEBEG", "stance": "supports", "claim": "FEBEG supports it.", "language": "en"}
    ids = [dbm.add_fact(db, kind="measure", source_title="Elia Open Data ods202", url="https://x/ods202",
                        published="2026-11-09T17:56:00Z", visible_from="2026-11-09T17:56:00Z",
                        payload={"mw": 1030}, key="o1"),
           *(dbm.add_fact(db, kind="quote", source_title="FEBEG response letter", url="https://www.creg.be/b3047",
                          published="2025-07-17", visible_from="2025-07-17", key=k, party_id="p_febeg",
                          payload={**quote, "quote": q})
             for k, q in (("q1", "lower the total costs of balancing"), ("q2", "publish the activation data")))]
    db.commit()
    out, shown, hidden = (dbm.visible(db, AS_OF, "id = ?", (i,))[0] for i in ids)
    calls = {"advise": 0, "prompts": []}

    def q4(conn, u, as_of, profile):  # the question finds two lines; the party's other quote is only in the record
        text, allowed = t("en", "stale", source=f"TIHANGE 3 lost {mw(1030, 'en')}", since="now")
        return Candidates([item(out, text, allowed), item(shown, 'FEBEG, supports: "lower the total costs of '
                                                          'balancing"', [], kind="quote")], SEARCHED, ordered=True)

    def call(step, prompt, schema):
        meta = {"provider": "fake", "model": "fake-model", "seconds": 0, "input_tokens": 10, "output_tokens": 5}
        if step == "understand":
            return understood("Q4", party="FEBEG"), meta
        assert step == "advise", step
        calls["advise"] += 1
        calls["prompts"].append(prompt)
        swap = {"Q": shown["id"], "H": hidden["id"], "O": out["id"], "T": "trend_days"}
        return {"position": position, "confidence": "medium", "least_sure": "Whether the data request is still open.",
                "points": [{**p, "based_on": [swap[k] for k in p["based_on"]]} for p in points]}, meta

    monkeypatch.setattr(askm, "handler", lambda qtype: q4)
    monkeypatch.setattr(llm, "call", call)
    return calls, hidden


def ask(db, question):
    return askm.ask(question, conn=db, user="web:u1", channel="web", as_of=AS_OF)


def test_analysis_asked_after_an_answer(db, monkeypatch):
    calls, hidden = setup(db, monkeypatch)
    first = ask(db, "I meet FEBEG on Thursday. What should I know?")
    assert first.analysis is None and calls["advise"] == 0  # a plain question: no extra model call
    assert 'Write "analysis"' in plain(first) and cards(first)[-1]["actions"][-1]["title"] == "Our analysis"
    a = ask(db, "What do you advise?")
    x = a.analysis
    assert calls["advise"] == 1 and a.type == "Q4" and not a.lines  # the lines were shown with the first answer
    assert a.notice == "Our analysis of your question: «I meet FEBEG on Thursday. What should I know?»"
    assert hidden["payload"]["quote"] in calls["prompts"][0]  # every quote of the party, not only the lines shown
    assert "1,030 MW" in calls["prompts"][0] and "What do you advise?" in calls["prompts"][0]
    assert "[quote · FEBEG response letter · 17 July 2025]" in calls["prompts"][0]  # each line with source and date
    assert x["position"].startswith("Go to the meeting") and x["confidence"] == "medium" and x["deleted"] == 0
    why, question = x["points"]
    assert why["basis"] == [{"kind": "quote", "text": 'FEBEG, supports: "lower the total costs of balancing"',
                             "fact_ids": why["basis"][0]["fact_ids"], "title": "FEBEG response letter",
                             "url": "https://www.creg.be/b3047", "published": "2025-07-17"}]
    assert question["kind"] == "ask" and question["basis"] == []
    text, page = plain(a), html_lines(a)
    assert "OUR ANALYSIS" in text and "fake-model" in text and "not measured" in text  # said to be ours
    assert "rests on: QUOTE" in text and "17 July 2025" in text and "(own reasoning, no line of the record)" in text
    assert "Confidence: medium. Least sure of: Whether the data request is still open." in text
    assert '<section class="analysis">' in page and 'href="https://www.creg.be/b3047"' in page
    assert "**OUR ANALYSIS**" in markdown(a) and "OUR ANALYSIS" in str(cards(a))
    assert 'Write "analysis"' not in text  # not offered twice
    assert askm.ask("yes", conn=db, user="web:u1", channel="web", as_of=AS_OF).lines  # the brief is still one word away


def test_facts_stay_locked(db, monkeypatch):
    points = [{"kind": "why", "based_on": ["O"],  # the model writes no quantity, not even one the record holds
               "text": "Costs fell by 70% last year. The 1,030 MW loss shows it. Their letter of 2025 says so, and "
                       "nothing of 17 July 2025 contradicts it. The decision of 3 March 2025 confirms it."},
              {"kind": "risk", "text": "Zenobe will oppose this.", "based_on": []},  # a party the record does not name
              {"kind": "risk", "text": "A change like this failed at Powerco.", "based_on": []},  # in no table
              {"kind": "watch", "based_on": [],
               "text": "Mr Dupont decides for them. Decision (B)2899 settles it, as ods202 shows."},
              {"kind": "ask", "text": "Ask how they hedge an outage.", "based_on": []}]
    calls, _ = setup(db, monkeypatch, points)
    db.execute("INSERT INTO party (id, name, type) VALUES ('p_zenobe', 'Zenobe', 'BSP')")
    db.commit()
    ask(db, "I meet FEBEG on Thursday. What should I know?")
    a = ask(db, "your analysis?")
    x = a.analysis
    assert [p["kind"] for p in x["points"]] == ["why", "ask"]
    assert x["points"][0]["text"] == "Their letter of 2025 says so, and nothing of 17 July 2025 contradicts it."
    assert x["points"][0]["basis"][0]["text"].startswith("TIHANGE 3 lost 1,030 MW")  # the quantity: on its line
    assert x["deleted"] == 7 == a.receipt.lines_rejected  # ods202 is in the record, decision (B)2899 is not
    assert not any(w in plain(a) for w in ("70%", "3 March", "Zenobe", "Powerco", "Dupont"))
    reasons = [r[0] for r in db.execute("SELECT data FROM journal WHERE kind = 'rejected' ORDER BY id")]
    assert "figure written by the model: 70" in reasons[0] and "figure written by the model: 1,030" in reasons[1]
    assert "date not in the record: 3 March 2025" in reasons[2] and "name not in the record: Zenobe" in reasons[3]
    assert "name not in the record: Powerco" in reasons[4] and "names a person" in reasons[5]
    assert "identifier not in the record: 2899" in reasons[6] and "202" not in reasons[6]


def test_a_position_made_of_invented_facts_drops_the_analysis(db, monkeypatch):
    calls, _ = setup(db, monkeypatch, position="Expect a 40% price cut.")
    ask(db, "I meet FEBEG on Thursday. What should I know?")
    a = ask(db, "analysis")
    assert a.analysis is None and "OUR ANALYSIS" not in plain(a)
    assert calls["advise"] == 2 == a.receipt.lines_rejected  # asked once more, told what was deleted and why
    assert "- Expect a 40% price cut. (figure written by the model: 40)" in calls["prompts"][1]
    assert a.notice.endswith("Nothing is shown in its place.")


def test_a_what_if_gets_lines_and_analysis_in_one_answer(db, monkeypatch):
    calls, _ = setup(db, monkeypatch)
    a = ask(db, "Should we publish the activation data before the change?")
    assert calls["advise"] == 1 and len(a.lines) == 2 and a.analysis["points"]
    assert "Should we publish" in calls["prompts"][0] and plain(a).index("FACT") < plain(a).index("OUR ANALYSIS")


def test_nothing_found_means_no_analysis(db, monkeypatch):
    calls, _ = setup(db, monkeypatch)
    monkeypatch.setattr(askm, "handler", lambda qtype: lambda conn, u, as_of, profile: Candidates([], SEARCHED))
    monkeypatch.setattr(llm, "understand", lambda q, as_of, prev=None: {**understood("other"), "_meta": {}})
    a = ask(db, "Should we buy bitcoin?")
    assert calls["advise"] == 0 and a.analysis is None and [x.kind for x in a.lines] == ["absence"]


def test_no_question_of_the_fixed_set_asks_for_it():
    """The nightly run measures the sourced lines and their speed: none of its questions may start the analysis."""
    questions = yaml.safe_load(evals.QUESTIONS.read_text(encoding="utf-8"))
    assert not [q["q"] for q in questions if askm.ADVICE.search(q["q"])]


def test_a_trend_rests_on_a_line_counted_by_code(db, monkeypatch):  # live, 10 Dec: "surplus days fell each year"
    points = [{"kind": "watch", "based_on": ["Q"],
               "text": "Surplus days have fallen each year. The gap is widening. They will ask."},
              {"kind": "watch", "based_on": ["T"], "text": "Shortfall days are rising."}]
    setup(db, monkeypatch, points, position="Expect support. Opposition is growing.")
    db.execute("INSERT INTO event (id, day, direction, at, imbalance, drivers, visible_from) VALUES "
               "('e1', '2026-11-09', 'shortfall', '2026-11-09T17:00:00Z', 900, '[]', '2026-11-09T18:00:00Z')")
    db.commit()
    ask(db, "I meet FEBEG on Thursday. What should I know?")
    x = ask(db, "analysis").analysis
    assert x["position"] == "Expect support." and [p["text"] for p in x["points"]] == [
        "They will ask.", "Shortfall days are rising."]
    reasons = [r[0] for r in db.execute("SELECT data FROM journal WHERE kind = 'rejected' ORDER BY id")]
    assert "trend not on a line counted by code: growing" in reasons[0]
    assert "trend not on a line counted by code: have fallen" in reasons[1] and "widening" in reasons[2]
