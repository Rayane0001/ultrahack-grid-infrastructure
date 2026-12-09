"""F17: the rows behind a figure, as Elia's own CSV export of the line's query; the positions as a Markdown table that
keeps each quote word for word, with its link and date."""
from urllib.parse import parse_qsl, urlsplit

import pytest

from onrecord.answer import Answer, Line, Receipt, Searched, Source
from onrecord.render import t, word
from onrecord.render.card import row
from onrecord.render.text import html_lines, rows_csv, sides

QUERY = ("https://opendata.elia.be/api/explore/v2.1/catalog/datasets/ods134/records?where=datetime%3Ddate%27"
         "2024-05-22T10%3A30%3A00Z%27&select=datetime%2Csystemimbalance%2Cimbalanceprice&group_by=x&limit=20")


def test_the_csv_is_the_same_query_every_row():
    csv = rows_csv(QUERY)
    a, b = urlsplit(QUERY), urlsplit(csv)
    assert b.path == a.path.replace("/records", "/exports/csv")  # Elia's export of the same dataset
    assert dict(parse_qsl(b.query)) == {k: v for k, v in parse_qsl(a.query) if k != "limit"}  # same rows, all of them
    assert rows_csv("https://opendata.elia.be/explore/dataset/ods202/") is None  # a page, not a query
    assert rows_csv("https://www.creg.be/b3047") is None and rows_csv(None) is None


def test_the_csv_link_is_under_the_line_on_the_page_and_in_teams():
    src = Source("Elia Open Data", "https://opendata.elia.be/explore/dataset/ods134/", "2024-05-22", "2024-05-22")
    line = Line(kind="fact", text="The price reached 399.70 EUR/MWh.", source=src, query=QUERY)
    a = Answer(type="Q2", language="en", as_of="2026-11-12T12:00:00Z", lines=[line],
               searched=Searched([], "2026-11-12", "2026-11-12", 0), receipt=Receipt())
    assert rows_csv(QUERY).replace("&", "&amp;") + '">rows (CSV)</a>' in html_lines(a)
    assert f"[rows (CSV)]({rows_csv(QUERY)})" in str(row(line, "en"))


QUOTES = ['the cost | for small assets "must fall"', "nous demandons un report d'un an"]


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_the_positions_table_keeps_each_quote_word_for_word(lang):
    lines = []
    for i, (party, stance, quote) in enumerate([("FEBEG", "supports", QUOTES[0]), ("Febeliec", "opposes", QUOTES[1])]):
        text = t(lang, "quote_line", party=party, stance=word(lang, f"st_{stance}"), quote=quote)[0]
        lines.append(Line(kind="quote", text=text, source=Source(f"{party} letter", f"https://www.creg.be/{i}",
                                                                 "2025-07-17", "2025-07-17")))
    a = Answer(type="Q5", language=lang, as_of="2026-11-12T12:00:00Z",
               lines=[Line(kind="tally", text="Supports: FEBEG."), *lines],
               searched=Searched([], "2026-11-12", "2026-11-12", 0), receipt=Receipt())
    head, sep, *rows = sides(a).splitlines()
    assert head == word(lang, "sides_head") and sep.count("|") == head.count("|") and len(rows) == 2
    cells = [[c.strip() for c in r.replace("\\|", "\0").split("|")[1:-1]] for r in rows]
    assert [c[2].replace("\0", "|") for c in cells] == QUOTES  # word for word, the pipe escaped for Markdown only
    assert cells[0][0] == "FEBEG" and cells[0][1] == word(lang, "st_supports")
    assert cells[1][3] == "[Febeliec letter](https://www.creg.be/1)" and "2025" in cells[1][4]
