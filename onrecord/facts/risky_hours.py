"""P9: tomorrow's risky hours, the one forecast of P6 that beat its baselines, computed live.

proof/outlook_backtest.py's features, setting and split, reused as they are: trained to 31 Dec 2025, an hour of
tomorrow is flagged when riskier than the 5% riskiest hours of the 2026 test. Decided once a day after 18:30 Belgian
time, only when tomorrow's day-ahead prices and Elia's day-ahead forecasts are stored; graded once each hour's
imbalance price is published."""
import pickle
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from onrecord import db as dbm
from onrecord.facts import alerts
from onrecord.facts.events import iso, ts

BRU = ZoneInfo("Europe/Brussels")
MODEL = Path("data/risky_hours.pkl")
DECIDE = time(18, 30)  # the backtest's decision instant, Belgian time


def backtest():
    alerts.proof()  # puts proof/ on the path
    import outlook_backtest  # the measured script, reused as is

    return outlook_backtest


def train(cache: str = "data/elia_cache", db: str = "data/onrecord.db") -> dict:
    """The backtest's chosen run (with day-ahead prices, shallow setting), kept with its alert level and its measured
    figures; fails if it does not beat "same hour yesterday" (P6)."""
    from sklearn.ensemble import HistGradientBoostingClassifier

    ob = backtest()
    sm = ob.sm
    sm.CACHE, ob.DB = cache, db
    n, a, out = sm.load()
    hours = n // 4
    c, (price, _) = ob.clock(hours), ob.dayahead(hours)
    split = sm.idx(sm.SPLIT.isoformat()) // 4
    thr = float(np.nanpercentile(a["imb_m"][:split * 4], 95))
    names, X, pers, kq_day = ob.spike_frame(a, out, c, thr, price)
    peak, t = ob.hourly(a["imb_m"], hours, np.nanmax), np.arange(hours)
    y = peak >= thr
    ok = ~np.isnan(peak) & ~np.isnan(X[:, names.index("day-ahead load")]) & (kq_day[c["day"]] > 96) & ~np.isnan(price)
    tr, te = ok & (t < split), ok & (t >= split)  # spike_test()'s lines
    model = HistGradientBoostingClassifier(**ob.SHALLOW).fit(X[tr], y[tr])
    p = model.predict_proba(X[te])[:, 1]
    k = max(1, int(ob.BUDGET * te.sum()))
    res, w = ob.precisions({"model": p, "persistence": pers[te]}, y[te].astype(float), k)
    lo, hi = ob.diff_interval(c["day"][te], w["model"], w["persistence"], y[te].astype(float))
    if lo <= 0:
        raise RuntimeError(f"no clear win over the same hour yesterday ({lo:+.0%} to {hi:+.0%}): nothing is shown")
    m = {"model": model, "names": names, "threshold": thr, "cutoff": float(np.sort(p)[-k]), "alerts": k,
         "right": round(res["model"][1]), "baseline": round(res["persistence"][1]), "lo": lo, "hi": hi,
         "test_from": sm.SPLIT.date().isoformat(), "test_to": ob.utc(int(t[te][-1])).date().isoformat(),
         "trained": dbm.now()}
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    MODEL.write_bytes(pickle.dumps(m))
    return m


def model() -> dict:
    if not MODEL.exists():
        raise FileNotFoundError(f"{MODEL} missing: run `uv run onrecord train-risky-hours` where the Elia cache is")
    return pickle.loads(MODEL.read_bytes())


def table(conn) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS risky_hour (hour TEXT PRIMARY KEY, day TEXT NOT NULL, risk REAL NOT "
                 "NULL, flagged INTEGER NOT NULL, decided_at TEXT NOT NULL, threshold REAL NOT NULL, peak REAL, "
                 "graded_at TEXT)")


def bounds(day) -> tuple[datetime, datetime]:
    """The UTC start and end of a Belgian calendar day (23 or 25 hours on clock changes)."""
    return tuple(datetime.combine(d, time(), BRU).astimezone(UTC) for d in (day, day + timedelta(days=1)))


def inputs(conn, day, as_of: str):
    """The backtest's arrays, from the rows public at as_of: eight days of history, then the hours of `day`."""
    ob = backtest()
    sm = ob.sm
    start, end = bounds(day)
    size = sm.idx(iso(end))
    first = sm.idx(iso(start)) - 8 * 96
    a, out = alerts.live_arrays(conn, size - sm.AHEAD - 1, as_of, back=size - sm.AHEAD - 1 - first)
    sums, n = np.zeros(size // 4), np.zeros(size // 4)
    for r in conn.execute("SELECT datetime, price FROM dayahead WHERE zone = 'BE' AND price IS NOT NULL AND "
                          "datetime >= ? AND datetime < ? AND visible_from <= ?",
                          (iso(sm.T0 + timedelta(minutes=15 * first)), iso(end), as_of)):
        h = sm.idx(r[0]) // 4
        sums[h], n[h] = sums[h] + r[1], n[h] + 1
    with np.errstate(invalid="ignore"):
        return a, out, sums / n  # 0/0: an hour with no price stays NaN


def notices(conn, as_of: str) -> list:
    """Forced outages, first version, as the backtest's CSV cache holds them, from the rows public at as_of."""
    has = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'elia_ods202'").fetchone()
    return conn.execute("SELECT technicalpmax, availablepowerduringoutage, lastupdated, startdatetime, enddatetime "
                        "FROM elia_ods202 WHERE type = 'Forced' AND version = 1 AND visible_from <= ?",
                        (as_of,)).fetchall() if has else []


def features(conn, day, as_of: str, thr: float):
    """(hour starts, feature matrix) of `day` by the backtest's own spike_frame, or None if an input is missing."""
    ob = backtest()
    sm = ob.sm
    a, out, price = inputs(conn, day, as_of)
    hours = len(price)
    c = ob.clock(hours)
    d = c["days"].index(day)
    rows, export = notices(conn, as_of), sm.export
    sm.export = lambda *_, **__: rows  # outage_cover() reads the CSV cache; live, the stored notices stand in
    try:
        names, X, _, _ = ob.spike_frame(a, out, c, thr, price, days=[d])
    finally:
        sm.export = export
    mine = c["day"] == d
    needed = [names.index(k) for k in ("day-ahead load", "day-ahead wind", "day-ahead solar", "day-ahead price",
                                       "mean price in the last 24 h")]
    if np.isnan(X[mine][:, needed]).any():
        return None
    return [iso(ob.utc(int(h))) for h in np.flatnonzero(mine)], X[mine]


def decide(conn, as_of: str | None = None) -> list | None:
    """Tomorrow's hours scored once, after 18:30 Belgian time and once every input is stored."""
    as_of = as_of or dbm.now()
    local = ts(as_of).astimezone(BRU)
    if local.time() < DECIDE:
        return None
    day = local.date() + timedelta(days=1)
    table(conn)
    if conn.execute("SELECT 1 FROM risky_hour WHERE day = ?", (day.isoformat(),)).fetchone():
        return None
    m = model()
    got = features(conn, day, as_of, m["threshold"])
    if got is None:
        return None
    starts, X = got
    risk = m["model"].predict_proba(X)[:, 1]
    rows = [(h, day.isoformat(), float(r), int(r >= m["cutoff"]), as_of, m["threshold"])
            for h, r in zip(starts, risk, strict=True)]
    conn.executemany("INSERT INTO risky_hour (hour, day, risk, flagged, decided_at, threshold) VALUES (?,?,?,?,?,?)",
                     rows)
    conn.commit()
    flagged = [r[0] for r in rows if r[3]]
    dbm.log(conn, "said", f"risky hours of {day}: {len(flagged)} of {len(rows)} flagged", day=day.isoformat(),
            flagged=flagged)
    return rows


def grade(conn, now: str | None = None) -> int:
    """Each hour once its four imbalance prices are published, validated first: its highest price."""
    now, n = now or dbm.now(), 0
    table(conn)
    for (h,) in conn.execute("SELECT hour FROM risky_hour WHERE peak IS NULL AND hour <= ?",
                             (iso(ts(now) - timedelta(hours=1)),)).fetchall():
        prices = []
        for q in (iso(ts(h) + timedelta(minutes=15 * k)) for k in range(4)):
            r = (alerts._rows(conn, "elia_ods134", "imbalanceprice", q, f"datetime = '{q}'") or
                 alerts._rows(conn, "elia_ods162", "imbalanceprice", q, f"datetime = '{q}'"))
            prices += [r[0][1]] if r and r[0][1] is not None else []
        if len(prices) == 4:
            conn.execute("UPDATE risky_hour SET peak = ?, graded_at = ? WHERE hour = ?", (max(prices), now, h))
            n += 1
    conn.commit()
    return n


def live(conn) -> dict:
    """Flagged hours graded so far, and how many were right (a price at or above the threshold)."""
    table(conn)
    r = conn.execute("SELECT count(*), sum(peak >= threshold), min(day) FROM risky_hour WHERE flagged AND peak IS NOT "
                     "NULL").fetchone()
    return {"graded": r[0], "right": r[1] or 0, "since": r[2]}


def forecast(conn, day: str, as_of: str) -> list:
    """The stored hours of a Belgian day, as decided by as_of."""
    table(conn)
    return conn.execute("SELECT * FROM risky_hour WHERE day = ? AND decided_at <= ? ORDER BY hour",
                        (day, as_of)).fetchall()
