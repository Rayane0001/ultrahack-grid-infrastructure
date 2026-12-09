"""M10: the outlook questions (Q8 to Q10) say the same facts in the four languages, and the bulk run holds two
families whose expected values come from the raw rows: the day-ahead price range of the window asked, and the trap
of a period beyond the horizon."""
import re
from pathlib import Path

from test_Q8 import feeds

from onrecord.ask import ask
from onrecord.collect import energycharts
from onrecord.evals import bulk
from onrecord.render import LANGS, eur

AS_OF = "2026-11-09T07:30:00Z"  # the recorded day-ahead prices run from 9 November 2026
VIEWS = [("What is critical right now?", "figure", {"metric": "critical_now"}, "2026-12-09T17:00:00Z"),
         ("What is coming in the next 36 hours?", "figure", {"metric": "grid_outlook"}, AS_OF),
         ("What changed in the last hour?", "Q1", {"period_from": "2026-12-09T16:00:00Z",
                                                   "period_to": "2026-12-09T17:00:00Z"}, "2026-12-09T17:00:00Z")]


def figures(text: str) -> list[str]:
    """The digits of a line, whatever the language writes around them (1,234.5 or 1 234,5 or 1.234,5)."""
    return sorted(re.sub(r"\D", "", x) for x in re.findall(r"\d[\d., \xa0 ]*", text))


def test_the_same_question_in_four_languages_gives_the_same_facts(db):
    feeds(db)
    energycharts.load_fixture(db, Path(__file__).parent / "fixtures/dayahead.json.gz")
    db.commit()
    for question, qtype, given, as_of in VIEWS:
        said = {lang: ask(question, conn=db, qtype=qtype, given=given, as_of=as_of, language=lang, profile="reserves",
                          brief=True).lines for lang in LANGS}
        en = said["en"]
        assert [x for x in en if x.kind == "fact"], question  # the comparison is about something
        for lang in LANGS[1:]:
            assert [x.kind for x in said[lang]] == [x.kind for x in en], (question, lang)
            assert [x.source and x.source.url for x in said[lang]] == [x.source and x.source.url for x in en]
            assert [figures(x.text) for x in said[lang]] == [figures(x.text) for x in en], (question, lang)
            assert said[lang][0].text != en[0].text  # and it is said in that language


def test_bulk_reads_the_price_range_from_the_raw_rows(db):
    energycharts.load_fixture(db, Path(__file__).parent / "fixtures/dayahead.json.gz")
    db.commit()
    cases = [c for c in bulk.cases(db, "2026-11-10T12:00:00Z") if c["family"].startswith(("out-", "trap-beyond"))]
    prices = [c for c in cases if c["family"] == "out-prices"]
    traps = [c for c in cases if c["family"] == "trap-beyond-horizon"]
    assert prices and len(traps) == 8 and {c["lang"] for c in traps} == set(LANGS)
    lo, hi = db.execute("SELECT min(price), max(price) FROM dayahead WHERE zone = 'BE' AND datetime >= ? AND datetime "
                        "< ? AND visible_from <= ?", (*prices[0]["span"],
                                                     prices[0]["as_of"])).fetchone()
    assert prices[0]["expect"] == [eur(lo, prices[0]["lang"]), eur(hi, prices[0]["lang"])]
    by, failures = bulk.measure(db, [(c, False) for c in cases])
    assert not failures and by["out-prices"]["n"] == len(prices) and by["trap-beyond-horizon"]["wrong"] == 0
    # a wrong expected value is caught: the check reads the answer, not the query that made it
    broken = prices[0] | {"expect": ["12,345.67 EUR/MWh"]}
    assert bulk.measure(db, [(broken, False)])[1][0]["wrong"] == ["missing '12,345.67 EUR/MWh'"]
