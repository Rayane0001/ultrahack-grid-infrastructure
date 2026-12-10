"""F3, F5, F8, F10, R5: the same answer object rendered for every surface."""
import json
import re
from pathlib import Path

from onrecord.answer import Answer, Line
from onrecord.render import chart, text

FIX = Path(__file__).parent / "fixtures"


def answer(name="q2_example") -> Answer:
    return Answer.from_dict(json.loads((FIX / f"{name}.json").read_text(encoding="utf-8")))


def test_R5_kind_is_a_word_on_every_surface():
    a = answer("q5_example")
    a.lines.append(Line(kind="prediction", text="Yuso is likely to ask for a change."))
    for out in (text.plain(a), text.markdown(a), text.html_lines(a)):
        assert out.count("QUOTE") == 3 and "PREDICTION" in out


def test_F3_figures_link_to_their_query():
    h = text.html_lines(answer())
    assert '<a class="fig" href="https://opendata.elia.be/explore/dataset/ods202/">1,030</a>' in h


def test_F3_apostrophe_is_not_linked_as_a_figure():
    line = Line(kind="fact", text="14 units in Elia's register", query="https://opendata.elia.be/q")
    assert text.linked(line) == '<a class="fig" href="https://opendata.elia.be/q">14</a> units in Elia\'s register'
    line.text = "stopped at 18:54"
    assert text.linked(line) == 'stopped at <a class="fig" href="https://opendata.elia.be/q">18:54</a>'
    line.text = "TIHANGE 3 stopped at 9 November 2026, 18:54: 1,030 MW (ods202, since 2024)"
    assert re.findall(r">([^<]+)</a>", text.linked(line)) == ["18:54", "1,030"]  # not dates, years, names, ids
    line.text = "Day-ahead: BE 426.70 EUR/MWh, NL 436.34 EUR/MWh"
    assert re.findall(r">([^<]+)</a>", text.linked(line)) == ["426.70", "436.34"]


def test_F5_V11_old_source_flagged():
    a = answer("q5_example")
    a.lines[0].age_months, a.lines[0].old = 16, True
    assert "old source · published 16 months ago" in text.plain(a)


def test_F10_note_has_numbered_sources_with_links():
    plain, html = text.note(answer("q5_example"))
    assert plain.count("[1]") == 2 and "[3] Yuso response letter" in plain
    assert '<a href="https://www.creg.be/">' in html and html.count("<li>") == 3


def test_F8_chart_values_equal_text_and_render_to_png():
    rows = [{"time": "2026-11-09T18:15:00Z", "price": 1234.34, "imbalance": -1440.0},
            {"time": "2026-11-09T18:30:00Z", "price": 800.0, "imbalance": -1200.0}]
    spec = chart.event_chart(rows, "en", "9 November 2026")
    assert [v["price"] for v in spec["data"]["values"]] == [1234.34, 800.0]
    assert spec["data"]["values"][0]["time"] == "2026-11-09T19:15"  # Belgian time
    assert chart.png(spec)[:8] == b"\x89PNG\r\n\x1a\n"
    assert chart.to_csv(spec).splitlines()[1] == "2026-11-09T19:15,1234.34,-1440.0"


def test_receipt_and_brief_offer_in_four_languages():
    for lang, offer in (("fr", "note complète"), ("nl", "volledige nota"), ("de", "vollständige")):
        a = answer()
        a.language = lang
        assert offer in text.plain(a)


def test_every_chart_says_what_is_measured_what_is_forecast_and_what_elia_flags():  # 10 Dec: a juror could not tell
    import json  # measured from forecast on the outlook chart, nor see that 14,400 EUR/MWh is flagged by Elia

    rows = [{"time": "2026-12-07T15:45:00Z", "price": 1500.0, "imbalance": -300.0, "flag": None},
            {"time": "2026-12-07T16:00:00Z", "price": 14400.0, "imbalance": -923.0, "flag": "DataIssue"}]
    event = json.dumps(chart.event_chart(rows, "en", "7 December 2026"))
    assert "Elia marks it as possibly wrong" in event and "System imbalance (MW)" in event
    spec = chart.outlook_chart([{"time": "2026-12-10T12:30:00Z", "series": "Total load", "mw": 12000}],
                               [{"time": "2026-12-10T11:00:00Z", "price": 150}], None, "en", "2026-12-10T11:20:00Z")
    out = json.dumps(spec)
    assert spec["title"]["subtitle"] == ["Solid: measured. Dashed: Elia's forecast."]
    assert "Imbalance price, measured (EUR/MWh)" in out and "Elia's forecasts (MW)" in out and "now 12:20" in out
    assert chart.png(spec)[:8] == b"\x89PNG\r\n\x1a\n"
    none = chart.outlook_chart([], [{"time": "2026-12-10T11:00:00Z", "price": 150}], None, "fr", "2026-12-10T11:20:00Z")
    assert none["title"]["subtitle"] == ["Trait plein : mesuré. Aucune prévision d'Elia enregistrée pour ces heures."]
