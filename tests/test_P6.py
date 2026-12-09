"""P6: a forecast is shown only if its backtest beats its best naive baseline. The figures of
`proof/outlook_backtest.py` (9 Dec 2026) are on the scoreboard, losers under "What failed", and no forecast of
tomorrow's hours produces a line."""
from pathlib import Path

from fastapi.testclient import TestClient

from onrecord.ask import ask
from onrecord.collect import energycharts
from onrecord.evals import scoreboard
from onrecord.surfaces import web


def test_the_scoreboard_says_what_was_tried_and_what_lost(db, monkeypatch):
    monkeypatch.setenv("QR_SECRET", "s")
    client = TestClient(web.app)
    client.get("/?k=s")
    page = " ".join(client.get("/scoreboard").text.split())
    failed = page.split("What failed")[1].split("A day of operations")[0]
    for s in ("Day-ahead price of tomorrow, forecast before the auction:</b> mean error 42.5 EUR/MWh, against 32.7 "
              "for the price of the same hour today.",
              "Spike risk per hour of tomorrow, without day-ahead prices:</b> 34% of 409 alerts right, against 35% "
              "for the same hour yesterday.",
              "Spike risk per hour of tomorrow, with day-ahead prices:</b> 54% of 409 alerts right, against 35% for "
              "the same hour yesterday (test 2026-01-01 to 2026-12-07, setting chosen on July to December 2025). "
              "Measured only: the product does not compute it, so no line shows it.",
              "Weather as an input of these forecasts:</b> not tested"):
        assert s in failed, s
    b = scoreboard.BACKTESTS  # the page reads the measured figures from one place
    assert (b["hourly"]["right"], b["hourly"]["baseline"], b["price"]["mae"]) == (54, 35, 42.5)


def test_no_line_forecasts_tomorrows_hours(db):
    energycharts.load_fixture(db, Path(__file__).parent / "fixtures/dayahead.json.gz")
    db.commit()
    a = ask("What is coming in the next 36 hours?", conn=db, qtype="figure", given={"metric": "grid_outlook"},
            as_of="2026-11-09T07:30:00Z", brief=True)
    assert a.lines and not [x for x in a.lines if x.kind == "prediction"]  # published prices are facts; nothing else
