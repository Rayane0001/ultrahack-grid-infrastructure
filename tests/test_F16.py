"""F16: the meeting card: a company brief's first lines in the brief's example order, then the rest, each line with its
link and date, no person; on the page, and by "send me the card" in Teams or email."""
from fakes import AS_OF, SEARCHED, fake_llm, understood
from fastapi.testclient import TestClient

from onrecord import ask as askm
from onrecord import db as dbm
from onrecord.answer import Line
from onrecord.questions import Candidates, Item, item
from onrecord.render.text import note
from onrecord.surfaces import web


def brief(db, monkeypatch):
    db.execute("INSERT INTO party (id, name, type) VALUES ('luminus', 'Luminus', 'producer')")
    rows = []
    for i, kind in enumerate(["news", "news", "change", "news"]):
        fid = dbm.add_fact(db, kind=kind, source_title=f"Source {i}", url=f"https://x/{i}",
                           published=f"2026-10-0{i + 1}T08:00:00Z", visible_from="2026-10-01T08:00:00Z", payload={},
                           key=i, party_id="luminus")
        rows.append(dbm.visible(db, AS_OF, "id = ?", (fid,))[0])
    db.commit()
    texts = ["Luminus said it wants faster connections.", "Luminus commissioned a battery.",
             "Luminus registered a new unit.", "Luminus sold a wind farm."]
    seen = []

    def search(conn, u, as_of, profile):
        seen.append(u)
        kinds = ["reading", "fact", "fact", "fact"]  # a reading first: the card puts what matters before it
        items = [item(f, x, [], kind=k) for f, x, k in zip(rows, texts, kinds, strict=True)]
        nothing = Item(Line(kind="absence", text="No public statement on congestion found this year."), [], [])
        return Candidates(items, SEARCHED, extra=[nothing], ordered=True)

    monkeypatch.setattr(askm, "handler", lambda qtype: search)
    return seen


def test_card_puts_what_matters_first_then_the_brief_with_links_and_dates(db, monkeypatch):
    seen = brief(db, monkeypatch)
    fake_llm(monkeypatch, understood("Q4", party="Luminus"))
    first = askm.ask("I meet Luminus on Thursday. What should I know?", conn=db, user="mail:a@b.c", channel="mail",
                     as_of=AS_OF)
    assert [x.kind for x in first.lines] == ["reading", "fact", "fact", "absence"]
    card = askm.ask("send me the card", conn=db, user="mail:a@b.c", channel="mail", as_of=AS_OF)
    assert seen[-1]["party"] == "Luminus" and seen[-1]["type"] == "Q4"  # the brief, rebuilt without the model
    kinds = [x.kind for x in card.lines]
    assert kinds[:4] == ["fact", "fact", "reading", "absence"]  # what matters, the positions, what was not found
    assert [x.text for x in card.lines[4:]] == ["Luminus sold a wind farm."]  # then the rest of the brief, once
    assert card.notice.startswith("Meeting card: Luminus, as of 12 November 2026.")
    text, html = note(card)
    for x in card.lines:
        if x.source:
            assert x.source.url in text and x.source.url in html  # every sourced line: its link and date
    assert "1 October 2026" in text and "3 October 2026" in text


def test_card_on_the_page_and_none_without_a_company(db, monkeypatch):
    brief(db, monkeypatch)
    fake_llm(monkeypatch, understood("Q4", party="Luminus"))
    first = askm.ask("Brief me on Luminus", conn=db, as_of=AS_OF)
    db.commit()
    web.app.dependency_overrides[web.visitor] = lambda: "u1"
    try:
        r = TestClient(web.app).get(f"/card/{first.id}")
        assert r.status_code == 200 and "Meeting card: Luminus" in r.text and "https://x/1" in r.text
        assert TestClient(web.app).get("/card/999999").status_code == 404
    finally:
        web.app.dependency_overrides.clear()
    alone = askm.ask("send me the card", conn=db, user="teams:new", channel="teams", as_of=AS_OF)
    assert alone.lines == [] and alone.notice.startswith("The meeting card is made from a company brief")
