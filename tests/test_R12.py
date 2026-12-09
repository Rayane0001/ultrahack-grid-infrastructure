"""R12: the first sentence of every line is plain (no dataset id, no "n/a", no formula); the rest is folded on the
page, so three lines fit a phone."""
import pytest

from onrecord.answer import Answer, Line, Receipt, Searched
from onrecord.ask import _absence
from onrecord.evals.bulk import not_plain
from onrecord.render import LANGS, word
from onrecord.render.text import first_sentence, html_lines

OLD = ["Nothing found in ods134, ods202, ods031, 30 November 2026 to 1 December 2026 (73 documents searched).",
       "Rien trouvé dans Elia registers (ods179, ods196, ods202), du 8 décembre 2025 au 8 décembre 2026.",
       "The shortfall reached 1,440 MW at 20:15; wind n/a, load n/a against forecast.",
       "Unexplained = imbalance − drivers: 451 MW."]


@pytest.mark.parametrize("text", OLD)
def test_the_rule_fails_on_the_old_wording(text):
    assert not_plain(text)


@pytest.mark.parametrize("lang", LANGS)
def test_where_we_looked_comes_after_a_plain_first_sentence(lang):
    line = _absence(Searched(["ods134", "ods202"], "2026-11-30", "2026-12-01", 73), lang).line
    assert not not_plain(line.text) and "ods134, ods202" in line.text  # still said, second sentence


@pytest.mark.parametrize("lang", LANGS)
def test_a_price_event_says_its_main_driver_first_and_nothing_unpublished_as_n_a(lang):
    from onrecord.questions import q2

    payload = {"covered": True, "imbalance": -1440, "at": "2026-11-09T19:15:00Z", "price": 1234.34,
               "price_at": "2026-11-09T18:30:00Z", "direction": "shortfall", "deeper_since": "2024-06-29",
               "drivers": {"outages": -1030, "wind": None, "load": None, "solar": 0}, "unexplained": -451,
               "main_driver": "outages", "quality": "Validated", "price_quality": "Validated"}
    fact = {"id": "f_1", "payload": payload, "source_title": "Elia Open Data", "url": "https://x", "published":
            "2026-11-09T19:30:00Z", "first_seen": "2026-11-09T19:30:00Z", "query": None}
    text = q2.event(fact, lang).line.text
    head, rest = first_sentence(text)
    assert not not_plain(text) and word(lang, "d_outages").lower() in head.lower() and "n/a" not in text and rest


def test_detail_is_folded_on_the_page_quotes_stay_whole():
    long = Line(kind="fact", text="The price rose. Against forecast: wind +93 MW, load -52 MW.")
    quote = Line(kind="quote", text='FEBEG, supports: "It helps. It costs less."')
    a = Answer(type="Q2", language="en", as_of="2026-11-12T12:00:00Z", lines=[long, quote],
               searched=Searched([], "2026-11-12", "2026-11-12", 0), receipt=Receipt())
    out = html_lines(a)
    assert '<span class="text">The price rose.</span><details><summary>' in out and "wind +93 MW" in out
    assert out.count("<details>") == 1  # the quote is shown word for word, never cut
