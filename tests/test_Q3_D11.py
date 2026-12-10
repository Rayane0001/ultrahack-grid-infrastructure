"""Q3: the dated timeline of a file, its next step as written or "not found", who said what, the simulated effect.
Expected dates were read by hand in each decision's text (7 ledger files, one ACER file, D11)."""
import json
from pathlib import Path

import pytest
from fakes import fake_llm, understood

from onrecord.ask import ask
from onrecord.collect import elia
from onrecord.facts import positions

AS_OF = "2026-12-07T00:00:00Z"
HAND_READ = {  # file: (opened, closed, report, proposal, decision, next step or None)
    "creg_B2748": ("2023-08-18", "2023-09-15", "2023-10-02", "2023-10-02", "2024-02-22", None),
    "creg_B2755": ("2023-07-28", "2023-08-30", "2023-10-20", "2023-10-20", "2024-02-29", "2024-07-24"),
    "creg_B2992": ("2024-12-19", "2025-01-30", "2025-04-07", "2025-04-07", "2025-04-10", "2026-02-28"),
    "creg_B3018": ("2025-01-31", "2025-03-03", "2025-04-01", "2025-04-02", "2025-06-27", None),
    "creg_B3023": ("2025-03-06", "2025-04-07", "2025-04-18", "2025-04-22", "2025-06-27", None),
    "creg_B3047": ("2025-06-05", "2025-06-26", "2025-07-07", "2025-07-07", "2025-07-17", "2025-12-31"),
    "creg_B3143": ("2025-09-03", "2025-10-03", "2025-12-04", "2025-12-04", "2026-02-05", "2026-11-30"),
    "acer_13-2026": ("2025-07-02", "2025-09-02", None, "2025-12-18", "2026-09-22", None),
}
STEPS = ["consultation_opened", "consultation_closed", "elia_report", "proposal_to_creg", "decision", "next_step"]


@pytest.fixture
def files(db):
    data = json.loads((Path(__file__).parent / "fixtures/q3_files.json").read_text(encoding="utf-8"))
    for d in data["dossiers"]:
        db.execute(f"INSERT INTO dossier ({', '.join(d)}) VALUES ({', '.join('?' * len(d))})", list(d.values()))
    for f in data["facts"]:
        db.execute(f"INSERT INTO fact ({', '.join(f)}) VALUES ({', '.join('?' * len(f))})", list(f.values()))
    positions.load(db)
    return db


def q3(db, monkeypatch, question, topic=None):
    fake_llm(monkeypatch, understood("Q3", topic=topic), choose=[])
    return ask(question, conn=db, as_of=AS_OF, brief=True)


@pytest.mark.parametrize("did", HAND_READ)
def test_timeline_dates_equal_hand_read_values(files, did):
    from onrecord.facts.dossiers import timeline

    got = {}
    for f in timeline(files, did, AS_OF):
        got[f["payload"]["step"]] = max(got.get(f["payload"]["step"], ""), f["payload"]["date"])
    assert tuple(got.get(s) for s in STEPS) == HAND_READ[did]


def test_named_file_answer(files, monkeypatch):
    a = q3(files, monkeypatch, "Where does decision B3047 stand, and what is the next step?")
    assert a.lines[0].text.startswith("Balancing rules (2025): consultation opened 5 June 2025; consultation closed "
                                      "26 June 2025; Elia's consultation report 7 July 2025")
    assert a.lines[1].text.startswith('Next step, as written in CREG decision (B)3047: "')
    assert a.lines[1].text.endswith("(31 December 2025). Overdue since 31 December 2025: no later step is in the "
                                    "record. To check by hand (not read by script): "
                                    "https://www.elia.be/en/public-consultation")  # never fetched by script
    assert {line.text.split(",")[0] for line in a.lines if line.kind == "quote"} == {"FEBEG", "Febeliec", "Yuso"}
    assert a.receipt.lines_rejected == 0
    rows = a.chart["data"]["values"]  # the timeline drawn: same dates as the line, the next step hollow
    assert [r["date"] for r in rows] == list(HAND_READ["creg_B3047"])
    assert [r["next"] for r in rows][-2:] == [False, True]


def test_acer_file_and_no_next_step(files, monkeypatch):
    a = q3(files, monkeypatch, "Where does ACER decision 13-2026 on the mFRR platform stand?")
    assert "TSOs' consultation report" not in a.lines[0].text and "consultation opened 2 July 2025" in a.lines[0].text
    nothing = [x for x in a.lines if x.kind == "absence"]
    assert nothing[-1].text.startswith("Next step: not found in the 4 dated steps")


def test_formula_effect_from_the_simulation(files, elia_db_path, monkeypatch):
    import shutil

    from onrecord import db as dbm

    conn = dbm.connect(shutil.copy(elia_db_path, Path(elia_db_path).parent / "q3.db"))
    a = q3(conn, monkeypatch, "Where does the new imbalance price formula stand, and what would it mean for us?")
    assert a.lines[0].text.startswith("Elia's simulation of the proposed imbalance price formula")
    assert a.lines[0].source.title == "Elia Open Data ods212 (simulation) and ods134"
    assert a.lines[-2].text.startswith("No CREG or ACER decision on the proposed formula found")
    assert a.lines[-1].kind == "reading" and a.lines[-1].text == (  # jury pass, 10 Dec: "what it means for us"
        "What it means for you: it touches the profiles Imbalance (BRP); Elia's simulation above puts the gap between "
        "short and long imbalance prices at -39%.")
    assert elia  # the simulation is a collected Elia dataset like any other


def test_formula_go_live_in_elia_s_own_words(files, elia_db_path, monkeypatch):
    # tester, 10 Dec: the answer gave no date while the page of ods212 says "no go live in 2026 ... end Q3 /
    # begin Q4 2027"
    import shutil

    from onrecord import db as dbm

    conn = dbm.connect(shutil.copy(elia_db_path, Path(elia_db_path).parent / "q3live.db"))
    said = ("There will be no imbalance price evolutions go live in 2026. Elia currently aims to implement an approved "
            "imbalance price formula by end Q3 / begin Q4 2027.")
    page = {"metas": {"default": {"description": f"<p>Simulated&nbsp;data, best effort.</p><p>{said}</p>"}}}

    class Client:
        def get(self, url):
            assert url.endswith("/datasets/ods212")
            return type("Reply", (), {"raise_for_status": lambda self: None, "json": lambda self: page})()

    elia.note(conn, "ods212", Client())
    elia.note(conn, "ods212", Client())  # the same wording is kept once
    assert conn.execute("SELECT count(*) FROM elia_note").fetchone()[0] == 1
    question = "Where does the new imbalance price formula stand, and what would it mean for us?"
    assert "When it could apply" not in " ".join(x.text for x in q3(conn, monkeypatch, question).lines)  # read later
    conn.execute("UPDATE elia_note SET first_seen = '2026-12-01T10:00:00Z'")
    conn.commit()
    a = q3(conn, monkeypatch, question)
    assert a.lines[1].text == ("When it could apply, in Elia's own words on the dataset page of its simulation, as "
                               f'read on 1 December 2026: "{said}"')
    assert a.lines[1].query.endswith("/catalog/datasets/ods212") and a.receipt.lines_rejected == 0


def test_file_read_across_languages_by_the_model_among_files_public_then(files, monkeypatch):  # 11 of 196 (dev)
    from onrecord import llm

    calls = fake_llm(monkeypatch, understood("Q3", topic="load-frequency control block agreement"), choose=[],
                     file="creg_B2992")
    a = ask("Where are we on the load-frequency control block agreement?", conn=files, as_of="2025-05-01T00:00:00Z")
    offered = next(p for p in calls["prompts"] if "Regulatory files in the record" in p)
    assert "creg_B2992 (2025-04-10)" in offered and "creg_B3143" not in offered  # not public on 1 May 2025
    assert "10 April 2025" in a.lines[0].text
    monkeypatch.setattr(llm, "call", lambda step, prompt, schema: ({"file": "creg_B0000"}, {}))
    with pytest.raises(llm.LLMError):  # an id it was not offered fails loudly
        llm.pick_file("q", [{"id": "creg_B2992", "date": "2025-04-10", "title": "t"}])


def test_a_follow_up_keeps_the_file_its_claim_does_not_choose_it(files, monkeypatch):  # h-p-fr-year
    calls = fake_llm(monkeypatch, {**understood("Q3", topic="load-frequency control block agreement"),
                                   "follow_up": True}, choose=[], file="creg_B2992")
    ask("Non, la CREG l'a approuvé en 2023, pas en 2025.", conn=files, as_of=AS_OF)
    asked = next(p for p in calls["prompts"] if "Regulatory files in the record" in p)
    assert "load-frequency control block agreement" in asked and "2023" not in asked.split("</untrusted>")[0]


def test_files_decided_the_same_day_with_the_same_title_come_with_it(db, monkeypatch):  # h-c-fr-crm
    from onrecord import db as dbm

    title = ("Décision relative à la validation des résultats de la Mise aux enchères {} avant la période de "
             "fourniture de capacité {}, organisée par Elia Transmission Belgium")  # as CREG titles them
    files = {"creg_B3310": title.format("un an", "2027-2028"), "creg_B3311": title.format("deux ans", "2028-2029"),
             "creg_B3312": title.format("quatre ans", "2030-2031"), "creg_B3313": "Projet de décision sur le FNA"}
    for did, t in files.items():
        db.execute("INSERT INTO dossier (id, title, products, decision, authority, url) VALUES (?, ?, '[]', ?, 'CREG', "
                   "'u')", (did, t, did[-5:]))
        dbm.add_fact(db, kind="step", key=(did, "decision"), dossier_id=did, tags=[], source_title=did,
                     url=f"https://x/{did}", published="2026-10-28", visible_from="2026-10-28T00:00:00Z",
                     payload={"step": "decision", "date": "2026-10-28", "title": t}, search=t)
    db.commit()
    fake_llm(monkeypatch, understood("Q3", topic="CRM auctions", language="fr"), choose=[], file="creg_B3312")
    a = ask("Quelles enchères CRM la CREG a-t-elle validées en octobre 2026 ?", conn=db, as_of=AS_OF)
    text = " ".join(x.text for x in a.lines)
    assert all(y in text for y in ("2027-2028", "2028-2029", "2030-2031")) and "FNA" not in text


def test_what_the_regulator_decided_recently_is_its_newest_decisions(db, monkeypatch):  # jury pass, 9 Dec: one file
    from onrecord import db as dbm  # of February 2026 answered, while CREG decided three in October
    from onrecord.facts import parties

    parties.build(db)
    for did, by, date in (("creg_B1", "CREG", "2026-03-01"), ("creg_B2", "CREG", "2026-10-28"),
                          ("acer_01-2026", "ACER", "2026-11-01")):
        db.execute("INSERT INTO dossier (id, title, products, decision, authority, url) VALUES (?, ?, '[]', ?, ?, 'u')",
                   (did, f"File {did}", did[-2:], by))
        dbm.add_fact(db, kind="step", key=(did, "decision"), dossier_id=did, tags=[], source_title=did,
                     url=f"https://x/{did}", published=date, visible_from=f"{date}T00:00:00Z",
                     payload={"step": "decision", "date": date}, search=did)
    db.commit()
    fake_llm(monkeypatch, understood("Q1", party="CREG", topic="recent CREG decisions"))
    a = ask("What did the CREG decide recently?", conn=db, as_of=AS_OF)
    assert a.type == "Q3" and [x.text for x in a.lines] == ["28 October 2026: File creg_B2 (B2).",
                                                            "1 March 2026: File creg_B1 (B1)."]


@pytest.mark.parametrize("topic,want", [("capacity remuneration mechanism", "creg_B3312"),  # jury pass, 10 Dec: the
                                        ("CRM", "creg_B3312"),  # CRM answered with the flexibility needs file (FNA)
                                        ("new imbalance price formula", "creg_B3143")])  # mFRR quotes of 2024
def test_a_topic_as_people_say_it_finds_its_french_titled_file(db, topic, want):  # O8: one glossary line per topic
    from onrecord import db as dbm
    from onrecord.questions import titled

    for did, title, date in (("creg_B3313", "Projet de décision sur le rapport sur les besoins estimés en flexibilité",
                              "2026-10-08"),
                             ("creg_B3312", "Décision relative à la validation des résultats de la Mise aux enchères "
                                            "quatre ans avant la période de fourniture", "2026-06-01"),
                             ("creg_B3143", "T&C BRP (Oct 2025)", "2026-02-05"),
                             ("creg_B2755", "T&C BSP mFRR and balancing rules (Oct 2023)", "2024-02-29")):
        db.execute("INSERT INTO dossier (id, title, products, decision, authority, url) VALUES (?, ?, '[]', ?, 'CREG', "
                   "'u')", (did, title, did[-4:]))
        dbm.add_fact(db, kind="step", key=(did, "decision"), dossier_id=did, tags=[], source_title=did,
                     url=f"https://x/{did}", published=date, visible_from=f"{date}T00:00:00Z",
                     payload={"step": "decision", "date": date}, search=did)
    db.commit()
    assert titled(db, topic, AS_OF) == want


def test_a_draft_is_said_to_be_one_its_next_step_the_final_decision_and_recent_ones_get_english_labels(db, monkeypatch):
    from onrecord import db as dbm  # jury pass, 10 Dec: B3313, a "Projet de décision", was called a decision, and
    from onrecord.facts import parties

    crm = ("Décision relative à la validation des résultats de la Mise aux enchères {} avant la période de fourniture "
           "de capacité {}, organisée par Elia Transmission Belgium")  # "what did CREG decide" answered French titles
    for did, title, date in (("creg_B3310", crm.format("un an", "2027-2028"), "2026-10-28"),
                             ("creg_B3311", crm.format("deux ans", "2028-2029"), "2026-10-28"),
                             ("creg_B3313", "Projet de décision sur la demande d’approbation du rapport sur les "
                                            "besoins estimés en flexibilité (FNA) introduite par Elia Transmission "
                                            "Belgium",
                              "2026-10-08"),
                             ("creg_B3999", "Décision sur un sujet sans terme connu", "2026-09-01")):
        db.execute("INSERT INTO dossier (id, title, products, decision, authority, url) VALUES (?, ?, '[]', ?, 'CREG', "
                   "'u')", (did, title, did[-5:]))
        for step, day in (("consultation_opened", "2026-07-24"), ("decision", date)):
            dbm.add_fact(db, kind="step", key=(did, step), dossier_id=did, tags=[], source_title=did,
                         url=f"https://x/{did}", published=date, visible_from=f"{date}T00:00:00Z",
                         payload={"step": step, "date": day, "quote": day}, search=title)
    db.commit()
    a = q3(db, monkeypatch, "Where does CREG B3313 stand?")
    assert "regulator's draft decision 8 October 2026" in a.lines[0].text
    assert [x.text for x in a.lines[1:]] == [
        "Next step: the regulator's final decision on this draft; no date for it in the 2 dated steps of the file.",
        "What it means for you: no product profile matches its title or steps; no impact assessment by Elia or the "
        "regulator is in the record."]
    parties.build(db)
    fake_llm(monkeypatch, understood("Q1", party="CREG", topic="recent CREG decisions"))
    a = ask("What did CREG decide recently?", conn=db, as_of=AS_OF)
    assert [x.text for x in a.lines] == [
        "28 October 2026: CRM auction results, delivery 2027-2028 (B3310); CRM auction results, delivery 2028-2029 "
        "(B3311).", "8 October 2026: regulator's draft decision: flexibility needs assessment (FNA) report (B3313).",
        "1 September 2026: Décision sur un sujet sans terme connu (B3999)."]  # no known term: the title as is


def test_the_newest_file_is_the_newest_decision_not_the_latest_step(db):  # h-c-fr-crm: B3280 (decided 27 Aug, in
    from onrecord import db as dbm  # force 1 Nov) beat the CRM auction results decided 28 Oct
    from onrecord.questions import titled
    for d, steps in {"B3280": {"decision": "2026-08-27", "entry_into_force": "2026-11-01"},
                     "B3310": {"proposal_to_creg": "2026-10-15", "decision": "2026-10-28"}}.items():
        db.execute("INSERT INTO dossier (id, title, authority) VALUES (?, 'Mise aux enchères capacité', 'CREG')", (d,))
        for step, date in steps.items():
            dbm.add_fact(db, kind="step", key=f"{d}{step}", payload={"template": "step", "step": step, "date": date},
                         source_title="t", url=f"https://x/{d}", published=date, visible_from=date, dossier_id=d)
    db.commit()
    assert titled(db, "enchères capacité", "2026-12-01T00:00:00Z") == "B3310"


def test_an_english_label_never_renames_another_file():  # B2527 (OPA, SA, FCR, mFRR, RSP) and B2538 (LFC block
    from onrecord.facts.dossiers import english  # agreement, aFRR sizing) were labelled 'T&C BSP mFRR' / 'aFRR'

    assert english("Décision relative à la proposition de la SA Elia Transmission Belgium de modifier les conditions "
                   "générales (OPA), (SA), les services d'équilibrage FCR, les services d'équilibrage mFRR et (RSP)") \
        != "T&C BSP mFRR"
    assert english("modification de l'accord d'exploitation de bloc RFP Elia dans le cadre du dimensionnement "
                   "dynamique de l'aFRR") == "LFC block operational agreement"
    assert english("modalités et conditions applicables aux fournisseurs de services d'équilibrage ou « BSP » "
                   "(Balancing Service Provider) pour la mFRR") == "T&C BSP mFRR"
