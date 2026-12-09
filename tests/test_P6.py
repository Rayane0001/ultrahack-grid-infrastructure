"""P6: a forecast is shown only if its backtest beats its best naive baseline. The figures of
`proof/outlook_backtest.py` (9 Dec 2026) are on the scoreboard, losers under "What failed"; a published price is a
fact, and no prediction line comes without a stored forecast (the winner's, P9)."""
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
    for s in ("Day-ahead price of tomorrow, forecast before the auction:</b> mean error 42.3 EUR/MWh, against 32.6 "
              "for the price of the same hour today.",
              "Spike risk per hour of tomorrow, without day-ahead prices:</b> 32% of 407 alerts right, against 35% "
              "for the same hour yesterday.",
              "Weather as an input of these forecasts:</b> not tested"):
        assert s in failed, s
    assert "with day-ahead prices" not in failed  # the winner runs in the product (P9), with its live record
    assert ("Tomorrow's risky hours (decided after 18:30 for the next day):</b> Live: no flagged hour graded yet. On "
            "the 2026-01-01 to 2026-12-06 test (trained to 31 December 2025, setting chosen on July to December "
            "2025): 51% of 407 alerts right, against 35% for the same hour yesterday.") in page
    b = scoreboard.BACKTESTS  # the page reads the measured figures from one place
    assert (b["hourly"]["right"], b["hourly"]["baseline"], b["price"]["mae"]) == (51, 35, 42.3)


def test_no_line_forecasts_tomorrows_hours(db):
    energycharts.load_fixture(db, Path(__file__).parent / "fixtures/dayahead.json.gz")
    db.commit()
    a = ask("What is coming in the next 36 hours?", conn=db, qtype="figure", given={"metric": "grid_outlook"},
            as_of="2026-11-09T07:30:00Z", brief=True)
    assert a.lines and not [x for x in a.lines if x.kind == "prediction"]  # published prices are facts; nothing else
