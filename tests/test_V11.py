"""V11: a line says its source's age in words; past its kind's limit, that the source is old."""
from fakes import AS_OF, SEARCHED, fake_llm, understood

from onrecord import ask as askm
from onrecord import db as dbm
from onrecord.facts import positions
from onrecord.questions import Candidates, item
from onrecord.render.text import plain

LETTER = "FEBEG fully supports the proposal to lower the total costs of balancing for all market parties."


def fact(db, kind, published, **payload):
    fid = dbm.add_fact(db, kind=kind, source_title=f"{kind} source", url=f"https://x/{kind}", published=published,
                       visible_from=published, payload=payload, key=(kind, published))
    return dbm.visible(db, AS_OF, "id = ?", (fid,))[0]


def test_old_press_is_marked_a_quote_of_the_same_age_is_not_fresh_and_market_data_show_no_age(db, monkeypatch):
    positions.add_doc(db, "d1", "creg", "https://x/quote", "FEBEG response letter", "2026-03-10", LETTER)
    rows = [fact(db, "news", "2026-03-10"), fact(db, "quote", "2026-03-10", quote="lower the total costs of balancing",
                                                 doc_id="d1", party="FEBEG"),
            fact(db, "news", "2026-11-01"), fact(db, "measure", "2024-06-01T10:00:00Z", mw=1)]
    db.commit()
    texts = ["Press: a battery was announced.", 'FEBEG: "lower the total costs of balancing"',
             "Press: a plant was sold.", "A unit was lost."]
    kinds = ["fact", "quote", "fact", "fact"]

    def search(conn, u, as_of, profile):
        return Candidates([item(f, x, [], kind=k) for f, x, k in zip(rows, texts, kinds, strict=True)], SEARCHED,
                          ordered=True, limit=4)

    monkeypatch.setattr(askm, "handler", lambda qtype: search)
    fake_llm(monkeypatch, understood("Q4", party="FEBEG"))
    a = askm.ask("Tell me about FEBEG", conn=db, as_of=AS_OF)
    press, quote, fresh, data = a.lines
    assert (press.age_months, press.old) == (8, True) and (quote.age_months, quote.old) == (8, False)
    assert fresh.age_months is None and data.age_months is None  # under a month; market data: its date is its moment
    out = plain(a)
    assert "old source · published 8 months ago" in out and out.count("published 8 months ago") == 2
    assert out.count("old source") == 1


def test_age_in_words_per_language():
    from onrecord.answer import Line
    from onrecord.render.text import age

    line = Line(kind="fact", text="x", age_months=30, old=True)
    assert age(line, "fr") == "source ancienne · publié il y a 2 ans"
    assert age(Line(kind="fact", text="x", age_months=1), "de") == "vor 1 Monat veröffentlicht"
    assert age(Line(kind="fact", text="x", age_months=14), "nl") == "14 maanden geleden gepubliceerd"


def test_on_the_page_the_age_joins_the_date_and_only_an_old_source_gets_a_box():  # 360 px: one row less per line
    from onrecord.answer import Answer, Line, Receipt, Source
    from onrecord.render.text import html_lines

    src = Source(title="CREG", url="https://x", published="2026-02-05", first_seen="2026-02-05")
    lines = [Line(kind="quote", text="a", source=src, age_months=10), Line(kind="fact", text="b", source=src,
                                                                            age_months=30, old=True)]
    out = html_lines(Answer(type="Q5", language="en", as_of=AS_OF, lines=lines, searched=SEARCHED,
                            receipt=Receipt()))
    assert "published 5 February 2026 · 10 months ago</div>" in out
    assert out.count('class="flag"') == 1 and "old source · published 2 years ago" in out
