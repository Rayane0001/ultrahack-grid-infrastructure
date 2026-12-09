"""Q12: beside a market event, the press stories of its window that name one of its units, a story counted once."""
import shutil

import pytest
from fakes import fake_llm, understood
from test_V6_D6 import fake_extract

from onrecord import db as dbm
from onrecord.ask import ask
from onrecord.facts import events, news, parties

AS_OF = "2026-12-01T00:00:00Z"
ENGIE = "p_engie_electrabel"
T3 = ["Kerncentrale Tihange 3 automatisch stilgevallen", "Arrêt automatique du réacteur de Tihange 3",
      "Tihange 3: Reaktor schaltet sich ab"]
OTHER = "Doel 4 opnieuw op het net"  # same owner, same days, another unit
LATE = "Tihange 3 weer opgestart"  # the unit, but a week after the event


@pytest.fixture
def db(elia_db_path, tmp_path, monkeypatch):
    conn = dbm.connect(shutil.copy(elia_db_path, tmp_path / "q12.db"))
    events.build(conn)
    parties.build(conn)
    fake_extract(monkeypatch, {T3[0]: ([ENGIE], "outage", None), T3[1]: ([ENGIE], "outage", T3[0]),
                               T3[2]: ([ENGIE], "outage", T3[0]), OTHER: ([ENGIE], "outage", None),
                               LATE: ([ENGIE], "outage", None)})
    press = [(T3[0], "2026-11-09T19:40:00Z", "VRT NWS", "nl"), (OTHER, "2026-11-10T07:00:00Z", "VRT NWS", "nl"),
             (T3[1], "2026-11-10T06:30:00Z", "La Libre", "fr"), (T3[2], "2026-11-11T09:00:00Z", "BRF", "de"),
             (LATE, "2026-11-17T09:00:00Z", "VRT NWS", "nl")]
    news.store(conn, [{"title": title, "url": f"https://press.example/{n}", "published": published, "outlet": outlet,
                       "language": lang} for n, (title, published, outlet, lang) in enumerate(press)],
               source="press", live=False)
    conn.commit()
    yield conn
    conn.close()


def q2(db, monkeypatch, lang="en"):
    fake_llm(monkeypatch, {**understood("Q2", topic="price spike", language=lang),
                           "period_from": "2026-11-09T16:00:00Z", "period_to": "2026-11-09T22:00:00Z"})
    return ask("Prices spiked. What happened, and has this happened before?", conn=db, as_of=AS_OF)


def test_one_story_three_outlets_once(db, monkeypatch):
    a = q2(db, monkeypatch)
    press = [x for x in a.lines if "press" in x.text.lower()]
    assert [x.text for x in press] == [f'Press (1 story, 3 outlets): "{T3[0]}" (VRT NWS, 9 November 2026).']
    assert press[0].source.url == "https://press.example/0" and press[0].source.published.startswith("2026-11-09")
    assert OTHER not in str(a.to_dict()) and LATE not in str(a.to_dict())  # another unit; outside the window


def test_no_match_no_line(db, monkeypatch):
    db.execute("DELETE FROM fact WHERE kind = 'news' AND url != 'https://press.example/1'")  # only Doel 4 is left
    db.commit()
    a = q2(db, monkeypatch, "fr")
    assert not [x for x in a.lines if "Presse" in x.text] and a.lines  # no "no press" line either
