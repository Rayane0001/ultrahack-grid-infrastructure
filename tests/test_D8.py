"""D8: an unknown organisation is looked up when asked (registers by name, press), stored, then answered; the notice
says what was just added. Nothing found leaves no party behind."""
import re

from fakes import fake_llm, understood

from onrecord import db as dbm
from onrecord.ask import ask
from onrecord.collect import gdelt, ondemand
from onrecord.facts import news
from onrecord.questions import q4 as q4m

NOW = dbm.now()
ARTICLE = {"title": "Zephyr Storage bouwt batterij in Bergen", "url": "https://press.example/zephyr",
           "published": "2026-11-20T08:00:00Z", "outlet": "press.example", "language": "nl"}


def unit(db):
    dbm.add_fact(db, kind="change", key="z1", source_title="Elia Open Data ods179", url="https://x/ods179",
                 published="2026-11-24T23:00:00Z", visible_from="2026-11-24T23:00:00Z", search="new unit",
                 payload={"template": "change", "change": "new_unit", "name": "Zephyr Storage Mons BESS", "mw": 40,
                          "fuel": "Energy Storage", "day": "2026-11-24"})
    db.commit()


def press(monkeypatch, articles):
    monkeypatch.setattr(gdelt, "search", lambda q, *a, **k: articles if '"Zephyr Storage"' in q else [])

    def classify(step, prompt, schema):
        heads = re.findall(r"^\[(\d+)\] \S+ [^:]+: (.*)$", prompt, re.M)
        return {"items": [{"n": int(n), "relevant": True, "parties": ["p_zephyr_storage"], "kind": "company",
                           "dossier": None, "same_as": None, "english": t} for n, t in heads]}
    monkeypatch.setattr(news.llm, "extract", classify)


def q4(db, monkeypatch, party="Zephyr Storage"):
    fake_llm(monkeypatch, understood("Q4", party=party), choose=[])
    return ask(f"I meet {party} on Thursday. What should I know?", conn=db, as_of=NOW)


def test_unknown_company_collected_then_answered(db, monkeypatch):
    unit(db)
    press(monkeypatch, [ARTICLE])
    monkeypatch.setattr(q4m, "units", lambda *a: (None, []))  # the full unit register is tested in Q4
    a = q4(db, monkeypatch)
    text = " ".join(x.text for x in a.lines)
    assert "Zephyr Storage Mons BESS" in text and "Zephyr Storage bouwt batterij in Bergen" in text
    assert "Collected just now for Zephyr Storage: 1 entries in Elia's registers, 1 press articles" in a.notice
    assert all(x.source and x.source.url for x in a.lines if x.kind == "fact")


def test_nothing_found_leaves_no_party(db, monkeypatch):
    press(monkeypatch, [])
    a = q4(db, monkeypatch, "Zorglub Energy")
    assert [x.kind for x in a.lines] == ["absence"] and "0 press articles" in a.notice
    assert not db.execute("SELECT 1 FROM party WHERE name = 'Zorglub Energy'").fetchone()


def test_press_failure_is_said(db, monkeypatch):
    unit(db)

    def refused(*a, **k):
        raise RuntimeError("GDELT refused the query")
    monkeypatch.setattr(gdelt, "search", refused)
    got = ondemand.organisation(db, "Zephyr Storage")
    assert got["units"] == 1 and got["party"] and "refused" in got["error"]


def test_a_person_is_never_looked_up(db, monkeypatch):
    monkeypatch.setattr(gdelt, "search", lambda *a, **k: 1 / 0)
    assert ondemand.organisation(db, "Jean Dupont")["party"] is None
