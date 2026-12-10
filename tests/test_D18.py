"""D18 balancing capacity auctions (Elia ods207 aFRR, ods206 mFRR): collected once per delivery day, 4-hour block and
direction, answered by code with the query that returns each figure. Before, "aFRR capacity prices" was not covered."""
from urllib.parse import unquote_plus

import pytest

from onrecord.ask import ask
from onrecord.collect import elia
from onrecord.questions import reserves
from tests.fakes import fake_llm, understood

AS_OF = "2026-12-10T12:00:00Z"  # the fixtures hold deliveries from 20 May to 10 December 2026
WEEK = {"period_from": "2026-12-03T00:00:00Z", "period_to": AS_OF}


def asked(conn, monkeypatch, q, qtype="other", **u):
    fake_llm(monkeypatch, {**understood(qtype, **{k: v for k, v in u.items() if k not in WEEK}),
                           **{k: v for k, v in u.items() if k in WEEK}})
    return ask(q, conn=conn, as_of=AS_OF)


def avg(conn, ds, start, end, direction):
    return conn.execute(f"SELECT sum(eur) / sum(mw), max(pmax) FROM elia_{ds} WHERE regulationdirection = ? AND "
                        "datetime >= ? AND datetime < ?", (direction, start, end)).fetchone()


def test_D18_incremental_collection_asks_by_the_apis_delivery_date(elia_db, monkeypatch):
    asked_for = []
    monkeypatch.setattr(elia, "fetch", lambda ds, where=None, client=None: asked_for.append(where) or [])
    elia.collect(elia_db, "ods207", {})
    assert asked_for == ['deliverydate>="2026-12-08T23:00:00Z"']  # the table's `datetime` is not an API field
    per_day = elia_db.execute("SELECT count(*) FROM elia_ods207 WHERE datetime = '2026-12-09T23:00:00Z'").fetchone()
    assert per_day[0] == 12  # six 4-hour blocks, up and down


@pytest.mark.parametrize("q", ["What were aFRR capacity prices this week?", "aFRR capacity price?",
                               "Quels étaient les prix de capacité aFRR cette semaine ?"])
def test_D18_afrr_capacity_prices_are_answered_not_covered(elia_db, monkeypatch, q):
    lang = "fr" if "Quels" in q else "en"
    a = asked(elia_db, monkeypatch, q, language=lang, **WEEK)
    assert a.type == "figure" and [ln.kind for ln in a.lines] == ["fact"] * 3
    assert all("ods207" in ln.source.url and ln.query and ln.source.published for ln in a.lines)
    if lang == "en":
        latest, period, before = (ln.text for ln in a.lines)
        up = avg(elia_db, "ods207", "2026-12-09T23:00:00Z", "2026-12-10T00:00:00Z", "Up")
        assert latest.startswith("aFRR capacity auction of 9 December 2026, for delivery on 10 December 2026: up ")
        assert f"at {up[0]:,.2f} EUR/MW/h on average (highest bid awarded {up[1]:,.2f} EUR/MW/h)" in latest
        week = avg(elia_db, "ods207", "2026-12-02T23:00:00Z", "2026-12-10T23:00:00Z", "Up")
        assert period.startswith(f"aFRR capacity from 3 December 2026 to 10 December 2026 (8 daily auctions): "
                                 f"average price awarded up {week[0]:,.2f} EUR/MW/h, down ")
        assert f"highest bid awarded {week[1]:,.2f} EUR/MW/h (up, " in period
        assert before.startswith("Before, from ") and "average price awarded up " in before
        assert "deliverydate >= date'2026-12-02T23:00:00Z' and deliverydate < date'2026-12-10T00:00:00Z'" in \
            unquote_plus(a.lines[1].query)  # ends with the last delivery counted


def test_D18_mfrr_is_up_only_and_a_month_is_the_belgian_month(elia_db, monkeypatch):
    nov = {"period_from": "2026-11-01T00:00:00Z", "period_to": "2026-11-30T23:59:59Z"}
    a = asked(elia_db, monkeypatch, "mFRR capacity prices in November 2026", qtype="figure", **nov)
    latest, period, before = (ln.text for ln in a.lines)
    assert latest.startswith("mFRR capacity auction of 29 November 2026, for delivery on 30 November 2026: up ")
    assert "down" not in latest
    month = avg(elia_db, "ods206", "2026-10-31T23:00:00Z", "2026-11-30T23:00:00Z", "Up")
    assert period.startswith(f"mFRR capacity from 1 November 2026 to 30 November 2026 (30 daily auctions): average "
                             f"price awarded up {month[0]:,.2f} EUR/MW/h; highest bid awarded {month[1]:,.2f}")


def test_D18_no_auction_stored_says_where_the_record_starts(elia_db, monkeypatch):
    jan = {"period_from": "2026-01-01T00:00:00Z", "period_to": "2026-01-31T23:59:59Z"}
    [line] = asked(elia_db, monkeypatch, "aFRR capacity prices in January 2026", **jan).lines
    assert line.kind == "absence" and "our record of these auctions starts on 20 May 2026" in line.text


def test_D18_batteries_beside_the_price_is_a_reading_never_a_cause(elia_db, monkeypatch):
    a = asked(elia_db, monkeypatch, "Do batteries affect aFRR prices?")
    reading = a.lines[-1]
    assert [ln.kind for ln in a.lines] == ["fact"] * 3 + ["reading"]
    assert reading.text.startswith("Two series side by side, a correlation at most, not a cause: Elia's Production "
                                   "units register lists ")
    assert "in June 2026 and up " in reading.text and "in November 2026" in reading.text
    assert "ods179" in reading.source.url and "Energy Storage" in unquote_plus(reading.query)


@pytest.mark.parametrize("q,expected", [
    ("What were aFRR capacity prices this week?", True), ("Prix des enchères mFRR ?", True),
    ("Was kostet die Regelleistung?", True), ("How much does Elia pay for balancing capacity?", True),
    ("What was the highest aFRR capacity bid awarded in October 2026?", True),  # 100-question run, 10 Dec
    ("Wat was het hoogste toegekende mFRR-capaciteitsbod in september 2026?", True),
    ("aFRR activation energy prices yesterday", False),
    ("What matters for mFRR?", False), ("Why was the imbalance price high?", False),
    ("How much aFRR capacity (upward and downward, MW) does Elia procure for 2026?", True),  # testers, 10 Dec
    ("Les prix c'est bien, mais je cherchais les changements de règles : consultations, aFRR pour les BSP", False),
    ("Si Elia impose aux batteries en aFRR une exigence d'état de charge, comment réagiraient FEBEG et Febeliec ?",
     False), ("Qu'est-ce qui a changé pour le stockage : équilibrage, aFRR/mFRR, accès au réseau ?", False)])
def test_D18_only_capacity_price_questions_are_taken(q, expected):
    assert reserves.asked(q) is expected


NOV = {"period_from": "2026-11-01T00:00:00Z", "period_to": "2026-11-30T23:59:59Z"}


def test_D18_net_position_of_a_month_with_its_gaps_said(elia_db, monkeypatch):
    a = asked(elia_db, monkeypatch, "Did Belgium import or export electricity in November 2026?", **NOV)
    period, share = a.lines
    r = elia_db.execute("SELECT count(implicitnetposition), avg(implicitnetposition), min(implicitnetposition), "
                        "sum(implicitnetposition < 0), count(*) - count(implicitnetposition) FROM elia_ods023 WHERE "
                        "datetime >= '2026-10-31T23:00:00Z' AND datetime < '2026-11-30T23:00:00Z'").fetchone()
    assert a.type == "figure" and r[0] == 2592 and r[4] == 288
    assert period.text.startswith(f"Belgium's day-ahead net position from 1 November 2026, 00:00 (Belgian time) to "
                                  f"30 November 2026, 23:45 (Belgian time) (2,592 quarter-hours; negative is an "
                                  f"import): average {round(r[1]):,} MW, an import; lowest {round(r[2]):,} MW on ")
    assert share.text.startswith(f"Belgium imported in {r[3]:,} of the 2,592 quarter-hours")
    assert share.text.endswith("288 quarter-hours have no value in Elia's data and are not counted.")
    assert "implicitnetposition is not null" in unquote_plus(period.query) and "ods023" in period.source.url


def test_D18_importing_right_now_is_the_week_and_the_current_quarter_hour(elia_db, monkeypatch):
    now = {"period_from": AS_OF, "period_to": AS_OF}  # the model reads "right now" as an instant
    a = asked(elia_db, monkeypatch, "Is Belgium importing right now?", qtype="figure", **now)
    assert [ln.text.split(" ")[0] for ln in a.lines] == ["Belgium's", "Belgium", "Now,"]
    v = elia_db.execute("SELECT implicitnetposition FROM elia_ods023 WHERE datetime = '2026-12-10T12:00:00Z'"
                        ).fetchone()[0]
    assert a.lines[2].text == f"Now, quarter-hour of 10 December 2026, 13:00 (Belgian time): day-ahead net position " \
                              f"{round(v):,} MW, {'an import' if v < 0 else 'an export'}."


@pytest.mark.parametrize("q,expected", [("Is Belgium importing right now?", True), ("Exportations belges ?", True),
                                        ("La Belgique a-t-elle importé ou exporté en août 2025 ?", True),
                                        ("Nettopositie van België deze week", True),
                                        ("Why did imports rise on Monday?", False), ("What is important now?", False)])
def test_D18_only_net_position_questions_are_taken(q, expected):
    from onrecord.questions import netpos

    assert netpos.asked(q) is expected


@pytest.mark.parametrize("q,metric", [("How much battery storage is in Elia's unit register?", "installed_mw"),
                                      ("Combien de batteries sont raccordées au réseau ?", "installed_mw"),
                                      ("Do batteries affect aFRR prices?", "capacity_prices")])
def test_D18_storage_on_the_register_is_counted_not_priced(elia_db, q, metric):  # 100-question run, 10 Dec: "other"
    from onrecord.questions.route import route

    party = "Elia" if metric == "installed_mw" else None  # NVIDIA named Elia, owner of the register
    u = route(elia_db, understood("other", party=party), AS_OF, q)
    assert (u["type"], u["metric"]) == ("figure", metric)
    assert metric != "installed_mw" or u["fuel"] == "Energy Storage"
