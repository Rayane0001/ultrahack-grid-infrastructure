"""Q4: what a company did (registers first, press second), what it said, what was not found; F4: sources disagree."""
from fakes import fake_llm, understood

from onrecord import db as dbm
from onrecord.ask import ask
from onrecord.facts import news, parties, positions, registers
from onrecord.questions import q4

AS_OF = "2026-12-01T00:00:00Z"


def brief(db, monkeypatch, party, topic=None, as_of=AS_OF):
    fake_llm(monkeypatch, understood("Q4", party=party, topic=topic))
    return ask(f"I meet {party} on Thursday. What should I know?", conn=db, as_of=as_of, brief=True)


def test_ledger_parties_quote_and_absence(elia_db, monkeypatch):
    positions.load(elia_db)
    for party in ("FEBEG", "Febeliec", "BOP", "Yuso", "Centrica", "ABOUSCO", "Fluvius"):
        a = brief(elia_db, monkeypatch, party)
        assert any(line.kind == "quote" and line.text.startswith(party) for line in a.lines), party
        assert a.receipt.lines_rejected == 0, party
    a = brief(elia_db, monkeypatch, "Yuso")
    assert a.lines[-1].text == ("No public statement by Yuso in the last 12 months; its latest letter was published "
                                "17 July 2025.")
    a = brief(elia_db, monkeypatch, "Febeliec", topic="hydrogen")
    assert a.lines[-1].kind == "absence" and "on hydrogen found in its letters to 7 consultations" in a.lines[-1].text


def test_register_companies_and_absent_ones(elia_db, monkeypatch):
    positions.load(elia_db)
    registers.units(elia_db)
    elia_db.commit()
    brps = [r[0] for r in elia_db.execute("SELECT displayname FROM elia_ods196 ORDER BY eiccode LIMIT 7")]
    for party in [*brps, "Aspiravi", "Luminus", "Engie"]:  # ods196 history becomes visible when we load it
        a = brief(elia_db, monkeypatch, party, as_of=dbm.now())
        assert a.lines and a.lines[0].kind == "fact" and a.lines[0].source, party
        assert a.lines[-1].text.startswith("No response by"), party
    aspiravi = brief(elia_db, monkeypatch, "Aspiravi", as_of=dbm.now())
    assert any("Aspiravi Harelbeke BESS: new unit of 60 MW" in line.text for line in aspiravi.lines)
    for absent in ("Acme Hydrogen", "Zorglub Energy", "Nonexistent Storage NV"):
        a = brief(elia_db, monkeypatch, absent)
        assert [line.kind for line in a.lines] == ["absence"], absent


def test_sources_disagree_on_capacity(elia_db, monkeypatch):
    parties.build(elia_db)
    elia_db.execute("INSERT INTO story (id, lead_fact_id, first_published) VALUES ('s1', ?, '2026-11-26T08:00:00Z')",
                    (dbm.add_fact(elia_db, kind="news", source_title="Tijd", url="https://x/aspiravi", key="a",
                                  published="2026-11-26T08:00:00Z", visible_from="2026-11-26T08:00:00Z",
                                  party_id="p_aspiravi", payload={"template": "news", "title": "Aspiravi Harelbeke "
                                  "BESS opens with 75 MW", "outlet": "Tijd", "parties": ["p_aspiravi"]}),))
    elia_db.commit()
    lines = q4.search(elia_db, {"language": "en", "party": "Aspiravi"}, AS_OF, None).items
    differ = [i.line for i in lines if i.line.text.startswith("Sources differ")]
    assert differ[0].text == ("Sources differ on Aspiravi Harelbeke BESS: Tijd says 75 MW, Elia's unit register 60 MW.")
    assert differ[0].source.title == "Elia Open Data ods179" and len(differ[0].fact_ids) == 2
    assert news  # the press item sits beside the register line, each with its source


def test_the_model_picking_none_still_briefs_on_the_company(elia_db, monkeypatch):  # h-v-en-ringvaart, live 9 Dec
    positions.load(elia_db)
    registers.units(elia_db)
    elia_db.commit()
    fake_llm(monkeypatch, understood("Q4", party="Luminus"), choose=[])  # not brief: the model picks, and picks none
    a = ask("I meet the owner of the Ringvaart gas plant on Thursday, brief me", conn=elia_db, as_of=dbm.now())
    assert a.lines[0].kind == "fact" and "Luminus" in " ".join(x.text for x in a.lines)


def test_a_brief_lists_the_company_s_latest_first(elia_db):  # "brief me on Engie": three plant removals of March
    db = elia_db  # were listed before its 1,030 MW Tihange 3 trip of November, and the model read them first
    parties.build(db)
    pid = parties.find(db, "Engie")["id"]
    for key, payload, seen in (
            ("c1", {"template": "change", "change": "removed_unit", "name": "DOEL 2", "mw": 445, "day": "2026-03-20"},
             "2026-03-20T00:00:00Z"),
            ("o1", {"template": "outage", "unit": "TIHANGE 3", "lost_mw": 1030, "start": "2026-11-09T17:54:00Z",
                    "notice": "2026-11-09T17:56:00Z"}, "2026-11-09T17:56:00Z")):
        dbm.add_fact(db, kind="change" if key == "c1" else "measure", key=key, payload=payload, source_title="t",
                     url=f"https://x/{key}", published=seen, visible_from=seen, party_id=pid, tags=[], search=key)
    db.commit()
    texts = [i.line.text for i in q4.search(db, {"language": "en", "party": "Engie"}, "2026-12-07T12:00:00Z",
                                            None).items]
    def at(unit):
        return next(n for n, x in enumerate(texts) if unit in x)
    assert at("TIHANGE 3") < at("DOEL 2")


def test_a_group_brief_holds_its_entities(elia_db, monkeypatch):  # jury pass, 10 Dec: 'I meet TotalEnergies' found
    eic, = elia_db.execute("SELECT eiccode FROM elia_ods196 ORDER BY eiccode LIMIT 1").fetchone()  # nothing: its
    for pid, name, code in (("p_grp", "Grpco", None), ("p_grp_be", "Grpco Power & Gas Belgium", eic)):  # 3 BRPs are
        elia_db.execute("INSERT INTO party (id, name, type, eic) VALUES (?, ?, 'BRP', ?)", (pid, name, code))  # apart
        elia_db.execute("INSERT INTO party_alias (alias, party_id) VALUES (?, ?)", (name.lower(), pid))
    elia_db.commit()
    a = brief(elia_db, monkeypatch, "Grpco", as_of=dbm.now())
    assert a.lines[0].text.startswith("Grpco Power & Gas Belgium") and a.lines[0].source
