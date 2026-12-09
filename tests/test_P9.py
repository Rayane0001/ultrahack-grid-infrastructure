"""P9: tomorrow's risky hours, the P6 winner computed live. Features built from stored rows equal the backtest's own
for the same day; nothing is decided before 18:30 Belgian time or before tomorrow's prices are stored; the day view
shows it as a prediction right after the Belgian prices; a graded hour counts in the live rate."""
from datetime import date, timedelta

import numpy as np

from onrecord.ask import ask
from onrecord.collect import elia, energycharts, sources
from onrecord.facts import alerts, risky_hours
from onrecord.facts.events import iso

DAY = date(2026, 11, 10)  # D+1; D is 9 Nov, 19:00 Belgian time is 18:00 UTC
AS_OF, FORECAST_SEEN = "2026-11-09T18:00:00Z", "2026-11-09T17:20:00Z"
NOTICES = [  # (lost MW, published, start, end): one known before as_of, one published after it
    (400.0, "2026-11-09T09:00:00Z", "2026-11-10T03:00:00Z", "2026-11-10T09:00:00Z"),
    (500.0, "2026-11-09T19:00:00Z", "2026-11-10T05:00:00Z", "2026-11-10T07:00:00Z")]


class Ramp:
    """A model whose risk rises over the day: the last 3 hours of a 24-hour day are at or above 0.9."""
    def predict_proba(self, X):
        r = np.linspace(0, 1, len(X))
        return np.column_stack([1 - r, r])


FAKE = {"model": Ramp(), "threshold": 281.0, "cutoff": 0.9, "alerts": 407, "right": 208, "baseline": 143,
        "test_from": "2026-01-01", "test_to": "2026-12-06"}


def store(db, prices=True):
    """Eight days of random stored inputs before DAY, and DAY's day-ahead values; returns them as the backtest's
    arrays (a, out, hourly price)."""
    sm = risky_hours.backtest().sm
    start, end = risky_hours.bounds(DAY)
    size, first, known = sm.idx(iso(end)), sm.idx(iso(start)) - 8 * 96, sm.idx(AS_OF)
    rng = np.random.default_rng(0)
    a = {k: np.full(size, np.nan) for k in alerts.KEYS}
    for ds in ("ods162", "ods086", "ods002", "ods210", "ods086_da", "ods002_da", "ods210_da", "ods202"):
        elia.table(db, ds)
    energycharts.table(db)
    price = np.full(size, np.nan)
    for q in range(first, size):
        t = iso(sm.T0 + timedelta(minutes=15 * q))
        if q < known:  # measured, public as it happens
            a["imb_m"][q], a["imb_f"][q] = rng.uniform(-100, 400), rng.uniform(-500, 500)
            db.execute("INSERT INTO elia_ods162 (datetime, imbalanceprice, systemimbalance, first_seen, visible_from) "
                       "VALUES (?,?,?,?,?)", (t, a["imb_m"][q], a["imb_f"][q], t, t))
            for name, ds in (("wind", "ods086"), ("load", "ods002"), ("solar", "ods210")):
                a[f"{name}_m"][q], a[f"{name}_f"][q] = rng.uniform(0, 9000), rng.uniform(0, 9000)
                db.execute(f"INSERT INTO elia_{ds} (datetime, measured, mostrecentforecast, first_seen, visible_from) "
                           "VALUES (?,?,?,?,?)", (t, a[f"{name}_m"][q], a[f"{name}_f"][q], t, t))
        for name, ds in (("wind", "ods086_da"), ("load", "ods002_da"), ("solar", "ods210_da")):
            a[f"{name}_d"][q] = rng.uniform(0, 9000)
            db.execute(f"INSERT INTO elia_{ds} (datetime, dayaheadforecast, first_seen, visible_from) VALUES (?,?,?,?)",
                       (t, a[f"{name}_d"][q], FORECAST_SEEN, FORECAST_SEEN))
        if prices or q < sm.idx(iso(start)):
            price[q] = rng.uniform(50, 300)
            published = energycharts.published(sm.T0 + timedelta(minutes=15 * q))
            db.execute("INSERT INTO dayahead VALUES ('BE', ?, ?, ?, ?)", (t, price[q], published, published))
    out = np.zeros(size)
    for i, (lost, pub, s, e) in enumerate(NOTICES):
        db.execute("INSERT INTO elia_ods202 (mrid, version, type, technicalpmax, availablepowerduringoutage, "
                   "lastupdated, startdatetime, enddatetime, productionunitname, first_seen, visible_from) VALUES "
                   "(?, 1, 'Forced', ?, 0, ?, ?, ?, 'Unit', ?, ?)", (f"m{i}", lost, pub, s, e, pub, pub))
        out[sm.idx(pub)] += lost if pub <= AS_OF else 0
    db.commit()
    with np.errstate(invalid="ignore"):
        return a, out, price.reshape(-1, 4).mean(axis=1)  # an hour with no price stays NaN


def test_features_from_stored_rows_equal_the_backtests(db, monkeypatch):
    a, out, price = store(db)
    ob = risky_hours.backtest()
    c = ob.clock(len(price))
    d = c["days"].index(DAY)
    known = [{"technicalpmax": lost, "availablepowerduringoutage": 0, "lastupdated": pub, "startdatetime": s,
              "enddatetime": e} for lost, pub, s, e in NOTICES if pub <= AS_OF]
    monkeypatch.setattr(ob.sm, "export", lambda *_, **__: known)  # the CSV cache, holding what was public
    names, X, _, _ = ob.spike_frame(a, out, c, 281.0, price, days=[d])
    expected = X[c["day"] == d]
    hours, got = risky_hours.features(db, DAY, AS_OF, 281.0)
    assert len(hours) == 24 and hours[0] == "2026-11-09T23:00:00Z"
    assert ((got == expected) | (np.isnan(got) & np.isnan(expected))).all()
    assert got[:, names.index("forced-outage MW known for the hour")].max() == 400  # the later notice is not known


def test_decided_once_after_1830_and_only_with_tomorrows_prices(db, monkeypatch):
    monkeypatch.setattr(risky_hours, "model", lambda: FAKE)
    store(db, prices=False)
    assert risky_hours.decide(db, "2026-11-09T17:00:00Z") is None  # 18:00 Belgian time
    assert risky_hours.decide(db, AS_OF) is None  # tomorrow's prices not stored
    assert not db.execute("SELECT count(*) FROM risky_hour").fetchone()[0]
    store_prices(db)
    rows = risky_hours.decide(db, AS_OF)
    assert [r[0] for r in rows if r[3]] == ["2026-11-10T20:00:00Z", "2026-11-10T21:00:00Z", "2026-11-10T22:00:00Z"]
    assert risky_hours.decide(db, "2026-11-09T20:00:00Z") is None  # once a day


def store_prices(db):
    start, end = risky_hours.bounds(DAY)
    t = start
    while t < end:
        db.execute("INSERT INTO dayahead VALUES ('BE', ?, 120, ?, ?)", (iso(t), AS_OF, AS_OF))
        t += timedelta(minutes=15)
    db.commit()


def test_the_day_view_shows_it_second_then_its_live_rate(db, monkeypatch):
    monkeypatch.setattr(risky_hours, "model", lambda: FAKE)
    store(db)
    risky_hours.decide(db, AS_OF)
    later = "2026-11-09T18:05:00Z"
    a = ask("What is coming tomorrow?", conn=db, qtype="figure", as_of=later, given={
        "metric": "grid_outlook", "period_from": "2026-11-09T23:00:00Z", "period_to": "2026-11-10T22:59:00Z"})
    assert a.lines[0].text.startswith("Day-ahead price, Belgium")
    p = a.lines[1]
    assert p.kind == "prediction" and p.text == (
        "Prediction, decided 9 November 2026, 19:00 (Belgian time): the hours of 10 November 2026 most at risk of an "
        "imbalance price at or above 281.00 EUR/MWh: 21:00–00:00 (Belgian time). Tested on 1 January 2026 to 6 "
        "December 2026, unseen in training: 51% of its 407 alerts right, against 35% for the same hour yesterday.")
    assert p.source.url.endswith("/scoreboard") and p.source.published == AS_OF
    for k, q in enumerate(("20:00", "20:15", "20:30", "20:45")):  # the first flagged hour: a spike at 20:15 UTC
        db.execute("INSERT INTO elia_ods162 (datetime, imbalanceprice, first_seen, visible_from) VALUES (?,?,?,?)",
                   (f"2026-11-10T{q}:00Z", 300.0 if k == 1 else 100.0, "2026-11-10T21:05:00Z", "2026-11-10T21:05:00Z"))
    db.commit()
    assert risky_hours.grade(db, "2026-11-10T21:10:00Z") >= 1
    assert risky_hours.live(db) == {"graded": 1, "right": 1, "since": "2026-11-10"}
    a = ask("What is coming tonight?", conn=db, qtype="figure", as_of="2026-11-10T21:10:00Z", given={
        "metric": "grid_outlook", "period_from": "2026-11-10T21:10:00Z", "period_to": "2026-11-10T22:59:00Z"})
    assert [x for x in a.lines if x.kind == "prediction"][0].text.endswith(
        "Live since 10 November 2026: 1 of 1 flagged hours graded right.")


def test_not_decided_yet_is_said_after_the_facts(db):
    store(db)
    a = ask("What is coming tomorrow?", conn=db, qtype="figure", as_of=AS_OF, brief=True, given={
        "metric": "grid_outlook", "period_from": "2026-11-09T23:00:00Z", "period_to": "2026-11-10T22:59:00Z"})
    kinds = [(x.kind, x.text.startswith("Tomorrow's risky hours are not predicted yet")) for x in a.lines]
    assert ("absence", True) in kinds and kinds.index(("absence", True)) > max(
        i for i, k in enumerate(kinds) if k[0] == "fact")  # never in place of a fact line


def test_tomorrows_prices_are_collected_hourly():
    assert sources()["energycharts"]["cadence"] == "hourly"  # published about 13:00, needed by 18:30
