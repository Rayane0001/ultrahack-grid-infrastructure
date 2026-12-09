# /// script
# dependencies = ["numpy", "scikit-learn", "tzdata"]
# ///
"""Backtests at the day-ahead horizon (spec P6): is a forecast worth a line on screen?

Run: uv run proof/outlook_backtest.py [cache_dir]     (cache_dir as in spike_model.py; no key, no model call)
Split as in spike_model.py: trained to 31/12/2025, tested from 01/01/2026 (never seen in training). Nothing is tuned
on the test. Two settings are tested, and no other: spike_model.py's, fixed beforehand; and a shallower one, written
after the first lost and after a split inside the training period (fit to 30/06/2025, checked on 01/07 to
31/12/2025) showed the first one learning its training days by heart (in-sample AUC 0.99, validation 0.68).
Forecast 1 runs with each setting, with and without day-ahead prices: four runs touch the test, so the one that
counts is chosen WITHOUT the test, by that same split inside training (the most alerts right on 01/07 to 31/12/2025,
same budget, same baselines). The verdict cell says which run was chosen; the others are shown, never to be picked.

1. Spike risk per hour of tomorrow. Target: hour H (UTC hour) of Belgian calendar day D+1 holds at least one
   quarter-hour whose imbalance price is at or above the top-5% threshold of the training period. Decision instant:
   18:30 Belgian time on day D, after Elia's "Day-ahead 6PM forecast" of load, wind and solar (field
   dayaheadforecast, labelled so by Elia Open Data) and after the day-ahead auction (about 13:00). Measured values
   are used only up to 18:00 on D (30 minutes for their publication).
2. Day-ahead price of tomorrow (BE, hourly mean) before the auction. Decision instant: 11:30 Belgian time on D,
   after Elia's "Day-ahead 11AM forecast" of wind and solar and before the gate closes at 12:00.
3. Weather: not run, no weather source has checked terms yet; `weather()` is where its frame would join.

Baselines: persistence (the same hour yesterday, the latest one known at the decision instant), the hour-of-day rate
of the training period, random. Alert budget, fixed before the test: the 5% riskiest hours of the test, the same for
every method; ties are counted at their expected value. A forecast wins only if it beats the best baseline and the
95% interval of the difference (test days resampled) excludes zero.

Day-ahead prices are read from the `dayahead` table of the project database (ONRECORD_DB, default data/onrecord.db,
opened read-only; source energy-charts.info, CC BY 4.0, Bundesnetzagentur | SMARD.de). If the table does not reach the
end of the test, the price inputs and forecast 2 are reported as not run.
shortcut: validated imbalance values stand in for the near-real-time ones, as in spike_model.py.
"""
import os
import sqlite3
import sys
import time
import warnings
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.metrics import roc_auc_score

sys.path.insert(0, str(Path(__file__).parent))
import spike_model as sm  # noqa: E402  (the measured script: its download, cache, split and model settings)

BRU = ZoneInfo("Europe/Brussels")
DB = os.environ.get("ONRECORD_DB", "data/onrecord.db")
BUDGET = 0.05  # share of test hours alerted
KNOWN_AT = (18, 0)  # Belgian time on day D: measured values count up to here for the 18:30 decision
SINCE = 'datetime>="2024-05-22T00:00:00Z"'
SETTINGS = dict(max_iter=300, learning_rate=0.05, random_state=0)  # spike_model.py's
SHALLOW = dict(max_iter=100, learning_rate=0.05, max_depth=3, min_samples_leaf=200, l2_regularization=1.0,
               random_state=0)  # the second and last setting (see the docstring)
OUT = os.environ.get("BACKTEST_TABLE")  # optional path: the table is also written there
VALID_FROM = "2025-07-01T00:00:00+00:00"  # inner split of the training period: fit before, validate from here


def utc(h: int) -> datetime:
    return sm.T0 + timedelta(hours=h)


def hourly(v: np.ndarray, hours: int, how=np.nanmean) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # an hour with no value stays NaN
        return how(v[:hours * 4].reshape(hours, 4), axis=1)


def clock(hours: int) -> dict:
    """Per UTC hour: its Belgian date, hour, weekday, month, and the day's index (days = Belgian calendar days)."""
    loc = [utc(h).astimezone(BRU) for h in range(hours)]
    dates = [x.date() for x in loc]
    days = sorted(set(dates))
    index = {d: i for i, d in enumerate(days)}
    return {"date": dates, "days": days, "day": np.array([index[d] for d in dates]),
            "hour": np.array([x.hour for x in loc]), "weekday": np.array([x.weekday() for x in loc]),
            "month": np.array([x.month for x in loc])}


def instant(day, hm) -> int:
    """Quarter-hour index of hm (Belgian time) on the day BEFORE `day`: what is known for a forecast of `day`."""
    t = datetime.combine(day - timedelta(days=1), datetime.min.time(), BRU).replace(hour=hm[0], minute=hm[1])
    return int((t.astimezone(UTC) - sm.T0).total_seconds() // 900)


def dayahead(hours: int) -> tuple[np.ndarray, str]:
    """BE day-ahead price per UTC hour (mean of its quarter-hours since 1 Oct 2025), and the coverage read."""
    v, n = np.full(hours, np.nan), np.zeros(hours)
    if not os.path.exists(DB):
        return v, f"no database at {DB}"
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT datetime, price FROM dayahead WHERE zone = 'BE' AND price IS NOT NULL").fetchall()
    except sqlite3.OperationalError as e:
        return v, f"no dayahead table ({e})"
    finally:
        conn.close()
    for t, p in rows:
        h = sm.idx(t.replace("Z", "+00:00")) // 4
        if 0 <= h < hours:
            v[h] = p if n[h] == 0 else (v[h] * n[h] + p) / (n[h] + 1)
            n[h] += 1
    got = sorted(t for t, _ in rows)
    return v, (f"{len(rows)} rows, {got[0]} to {got[-1]}" if got else "0 rows")


def weather(hours: int) -> dict:
    """WEATHER JOINS HERE: return {feature name: array per UTC hour} of forecasts public at the decision instant.
    Empty until a weather source has its terms checked (sources.yaml); the ablation is then this script run twice."""
    return {}


def by_day(day: np.ndarray, v: np.ndarray, how) -> np.ndarray:
    """`how` of v over each Belgian day, repeated on each of its hours."""
    out = np.full(len(v), np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        for d in np.unique(day):
            m = day == d
            out[m] = how(v[m])
    return out


def known(a: dict, out: np.ndarray, thr: float, kq: int) -> dict:
    """What was measured before quarter-hour kq (18:00 on day D), the same for every hour of D+1."""
    assert kq >= 0
    w, w7 = slice(max(0, kq - 96), kq), slice(max(0, kq - 672), kq)
    price, si = a["imb_m"][w], a["imb_f"][w]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return {"spike quarter-hours in the last 24 h": float(np.nansum(price >= thr)),
                "spike quarter-hours in the last 7 days": float(np.nansum(a["imb_m"][w7] >= thr)),
                "highest price in the last 24 h": np.nanmax(price) if len(price) else np.nan,
                "mean price in the last 24 h": np.nanmean(price) if len(price) else np.nan,
                "mean absolute imbalance in the last 24 h": np.nanmean(np.abs(si)) if len(si) else np.nan,
                "mean imbalance in the last 24 h": np.nanmean(si) if len(si) else np.nan,
                "mean wind forecast error in the last 24 h": np.nanmean(np.abs(a["wind_m"][w] - a["wind_f"][w])),
                "mean load forecast error in the last 24 h": np.nanmean(np.abs(a["load_m"][w] - a["load_f"][w])),
                "forced-outage MW notified in the last 24 h": float(out[w].sum())}


def yesterday(price: np.ndarray, h: int, kq: int) -> float:
    """Highest imbalance price of the same hour on the latest day known before kq (yesterday or the day before)."""
    q = 4 * h - 96 if 4 * h - 92 <= kq else 4 * h - 192
    assert q + 4 <= kq, "persistence would read a quarter-hour after the decision instant"
    if q < 0:
        return np.nan
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmax(price[q:q + 4])


def outage_cover(hours: int, kq_of_hour: np.ndarray) -> np.ndarray:
    """Forced MW unavailable in each hour, by the first notices published before that hour's decision instant."""
    v = np.zeros(hours)
    for r in sm.export("ods202", "ods202"):  # the cached export of spike_model.py: forced, first version
        lost = float(r["technicalpmax"] or 0) - float(r["availablepowerduringoutage"] or 0)
        if lost < 100 or not r["enddatetime"]:
            continue
        pub, start, end = sm.idx(r["lastupdated"]), sm.idx(r["startdatetime"]) // 4, sm.idx(r["enddatetime"]) // 4
        for h in range(max(0, start), min(hours, end + 1)):
            if pub < kq_of_hour[h]:
                v[h] += lost
    return v


def spike_frame(a: dict, out: np.ndarray, c: dict, thr: float, price_da: np.ndarray | None, days=None):
    """Features of forecast 1 per UTC hour (names, matrix, persistence score). `days`: only these day indexes."""
    hours, day = len(c["day"]), c["day"]
    kq_day = np.array([instant(d, KNOWN_AT) for d in c["days"]])
    load, wind, solar = (hourly(a[k], hours) for k in ("load_d", "wind_d", "solar_d"))
    resid = load - wind - solar
    prev = np.concatenate([[np.nan], resid[:-1]])
    nxt = np.concatenate([resid[1:], [np.nan]])
    nxt[np.concatenate([day[1:] != day[:-1], [True]])] = np.nan  # the first hour of D+2 is forecast a day later
    f = {"day-ahead load": load, "day-ahead wind": wind, "day-ahead solar": solar, "day-ahead residual load": resid,
         "residual load ramp into the hour": resid - prev, "residual load ramp out of the hour": nxt - resid,
         "highest residual load of the day": by_day(day, resid, np.nanmax),
         "lowest residual load of the day": by_day(day, resid, np.nanmin),
         "residual load against the day's mean": resid - by_day(day, resid, np.nanmean),
         "forced-outage MW known for the hour": outage_cover(hours, kq_day[day]),
         "hour": c["hour"].astype(float), "weekday": c["weekday"].astype(float), "month": c["month"].astype(float)}
    if price_da is not None:
        before = np.concatenate([[np.nan], price_da[:-1]])
        f |= {"day-ahead price": price_da, "day-ahead price against the day's mean":
              price_da - by_day(day, price_da, np.nanmean), "highest day-ahead price of the day":
              by_day(day, price_da, np.nanmax), "day-ahead price step into the hour": price_da - before}
    f |= weather(hours)
    pers = np.full(hours, np.nan)
    meas = {}
    for d in (range(len(c["days"])) if days is None else days):
        k = known(a, out, thr, int(kq_day[d])) if kq_day[d] > 0 else None
        for h in np.flatnonzero(day == d):
            if k:
                for name, val in k.items():
                    meas.setdefault(name, np.full(hours, np.nan))[h] = val
                pers[h] = yesterday(a["imb_m"], int(h), int(kq_day[d]))
    f |= meas
    f["highest price of the same hour yesterday"] = pers
    return list(f), np.column_stack(list(f.values())), pers, kq_day


def at_budget(score: np.ndarray, k: int) -> np.ndarray:
    """Weight of each hour in the k alerts of this score: 1 for the top, ties sharing what is left of the budget."""
    w, left = np.zeros(len(score)), float(k)
    s = np.where(np.isnan(score), -np.inf, score)
    for value in np.unique(s)[::-1]:
        m = s == value
        take = min(left, m.sum())
        w[m] = take / m.sum()
        left -= take
        if left <= 0:
            break
    return w


def interval(day: np.ndarray, gain: np.ndarray, weight: np.ndarray | None = None, n: int = 2000) -> tuple:
    """95% interval of mean(gain) (or sum(gain)/sum(weight)) when the test days are resampled with replacement."""
    ids = np.unique(day)
    pos = np.searchsorted(ids, day)
    g = np.bincount(pos, weights=gain, minlength=len(ids))
    w = np.bincount(pos, weights=np.ones(len(day)) if weight is None else weight, minlength=len(ids))
    pick = np.random.default_rng(0).integers(0, len(ids), size=(n, len(ids)))
    stat = g[pick].sum(axis=1) / w[pick].sum(axis=1)
    return float(np.percentile(stat, 2.5)), float(np.percentile(stat, 97.5))


def precisions(scores: dict, y: np.ndarray, k: int) -> tuple[dict, dict]:
    """Per method: (share of its k alerts that were right, alerts right); and each method's alert weights."""
    res, weights = {}, {}
    for name, s in scores.items():
        w = weights[name] = at_budget(s, k)
        res[name] = (float((w * y).sum() / w.sum()), float((w * y).sum()))
    res["random"] = (float(y.mean()), float(y.mean() * k))
    return res, weights


def validate(X, y, pers, hour, tr, t, settings: dict) -> dict:
    """The same contest inside the training period (fit before VALID_FROM, alerts on the rest): no test hour is read."""
    start = sm.idx(VALID_FROM) // 4
    fit, va = tr & (t < start), tr & (t >= start)
    model = HistGradientBoostingClassifier(**settings).fit(X[fit], y[fit])
    rate = np.array([y[fit & (hour == h)].mean() for h in range(24)])
    k = max(1, int(BUDGET * va.sum()))
    res, _ = precisions({"model": model.predict_proba(X[va])[:, 1], "persistence": pers[va],
                         "hour-of-day rate": rate[hour[va]]}, y[va].astype(float), k)
    return {"res": res, "k": k, "n": int(va.sum()), "fit": int(fit.sum())}


def spike_test(a: dict, out: np.ndarray, c: dict, n: int, price_da: np.ndarray | None, label: str,
               settings: dict = SETTINGS) -> dict:
    hours = n // 4
    split = sm.idx(sm.SPLIT.isoformat()) // 4
    thr = float(np.nanpercentile(a["imb_m"][:split * 4], 95))
    names, X, pers, kq_day = spike_frame(a, out, c, thr, price_da)
    peak = hourly(a["imb_m"], hours, np.nanmax)
    y = peak >= thr
    t = np.arange(hours)
    ok = ~np.isnan(peak) & ~np.isnan(X[:, names.index("day-ahead load")]) & (kq_day[c["day"]] > 96)
    if price_da is not None:
        ok &= ~np.isnan(price_da)
    tr, te = ok & (t < split), ok & (t >= split)
    model = HistGradientBoostingClassifier(**settings).fit(X[tr], y[tr])
    rate = np.array([y[tr & (c["hour"] == h)].mean() for h in range(24)])  # hour-of-day rate, training only
    scores = {"model": model.predict_proba(X[te])[:, 1], "persistence": pers[te],
              "hour-of-day rate": rate[c["hour"][te]]}
    k, yt, day = max(1, int(BUDGET * te.sum())), y[te].astype(float), c["day"][te]
    res, weights = precisions(scores, yt, k)
    best = max((b for b in res if b != "model"), key=lambda b: res[b][0])
    wb = weights.get(best, np.full(len(yt), k / len(yt)))
    lo, hi = diff_interval(day, weights["model"], wb, yt)
    check_no_leak(a, out, c, thr, price_da, X, te)
    auc = {name: float(roc_auc_score(yt[~np.isnan(s)], s[~np.isnan(s)])) for name, s in scores.items()}
    return {"label": label, "thr": thr, "train": int(tr.sum()), "n": int(te.sum()), "k": k, "spikes": int(yt.sum()),
            "auc": auc, "in_sample": float(roc_auc_score(y[tr], model.predict_proba(X[tr])[:, 1])),
            "res": res, "best": best, "lo": lo, "hi": hi, "first": utc(int(t[te][0])), "last": utc(int(t[te][-1])),
            "names": names, "val": validate(X, y, pers, c["hour"], tr, t, settings)}


def diff_interval(day, wm, wb, y, n: int = 2000) -> tuple:
    """95% interval of (model precision - baseline precision) when the test days are resampled."""
    ids = np.unique(day)
    pos = np.searchsorted(ids, day)
    sums = [np.bincount(pos, weights=v, minlength=len(ids)) for v in (wm * y, wm, wb * y, wb)]
    pick = np.random.default_rng(0).integers(0, len(ids), size=(n, len(ids)))
    hm, am, hb, ab = (s[pick].sum(axis=1) for s in sums)
    d = hm / np.maximum(am, 1e-9) - hb / np.maximum(ab, 1e-9)
    return float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))


def check_no_leak(a, out, c, thr, price_da, X, te, sample: int = 12) -> None:
    """Leak check: for sampled test days D+1, everything measured from 18:00 on D onward is erased, and so are the
    day-ahead forecasts and prices of the days after D+1 (published later); the day's features must not change.
    Outage notices are filtered on their publication time inside outage_cover()."""
    rng = np.random.default_rng(1)
    days = rng.choice(np.unique(c["day"][te]), size=sample, replace=False)
    for d in days:
        kq = instant(c["days"][d], KNOWN_AT)
        b = {k: v.copy() for k, v in a.items()}
        for k in b:
            if k.endswith(("_m", "_f")):  # measured values and most recent forecasts: public as time passes
                b[k][kq:] = np.nan
        after = 4 * int(np.flatnonzero(c["day"] > d)[0]) if (c["day"] > d).any() else len(out)
        for k in b:
            if k.endswith("_d"):
                b[k][after:] = np.nan
        o, pda = out.copy(), None if price_da is None else price_da.copy()
        o[kq:] = 0
        if pda is not None:
            pda[after // 4:] = np.nan
        _, Xd, _, _ = spike_frame(b, o, c, thr, pda, days=[d])
        m = c["day"] == d
        same = (Xd[m] == X[m]) | (np.isnan(Xd[m]) & np.isnan(X[m]))
        assert same.all(), f"a feature of {c['days'][d]} reads a value later than 18:00 the day before"


def price_test(a: dict, c: dict, n: int, price: np.ndarray) -> dict:
    """Forecast 2: BE day-ahead price per hour of D+1, from what is public at 11:30 on D."""
    hours = n // 4
    split = sm.idx(sm.SPLIT.isoformat()) // 4
    v = {}
    for key, sets in (("wind", [("ods031_11h", "ods031", dict(select="datetime,sum(dayahead11hforecast) as x",
                                                               group_by="datetime", where=SINCE))]),
                      ("solar", [("ods032_11h", "ods032", dict(select="datetime,dayahead11hforecast as x",
                                                               where=SINCE + ' and region="Belgium"')),
                                 ("ods209_11h", "ods209", dict(select="datetime,dayahead11hforecast as x", where=
                                                               'region="Belgium" and gridconnectiontype="Total"'))]),
                      ("load", [("ods001_wa", "ods001", dict(select="datetime,weekaheadforecast as x", where=SINCE))])):
        q = np.full(hours * 4, np.nan)
        for name, ds, params in sets:
            for r in sm.export(name, ds, **params):
                i = sm.idx(r["datetime"])
                if 0 <= i < hours * 4 and r.get("x"):
                    q[i] = float(r["x"])
        v[key] = hourly(q, hours)
    f = price_frame(v, c, price)
    p24, p168 = f["price of the same hour today"], f["price of the same hour a week before"]
    X, t, day = np.column_stack(list(f.values())), np.arange(hours), c["day"]
    ok = ~np.isnan(price) & ~np.isnan(p24) & ~np.isnan(p168)
    tr, te = ok & (t < split), ok & (t >= split)
    for d in np.random.default_rng(1).choice(np.unique(day[te]), size=12, replace=False):  # leak check
        erased = np.where(day >= d, np.nan, price)  # the prices of D+1 and later: the auction has not run
        later = {k: np.where(day > d, np.nan, x) for k, x in v.items()}  # forecasts of later days come later
        Xd = np.column_stack(list(price_frame(later, c, erased).values()))[day == d]
        assert ((Xd == X[day == d]) | (np.isnan(Xd) & np.isnan(X[day == d]))).all(), "a price feature reads D+1"
    model = HistGradientBoostingRegressor(loss="absolute_error", **SETTINGS).fit(X[tr], price[tr])
    mean = np.array([price[tr & (c["hour"] == h)].mean() for h in range(24)])
    pred = {"model": model.predict(X[te]), "persistence": p24[te], "same hour a week before": p168[te],
            "hour-of-day mean": mean[c["hour"][te]]}
    err = {k: np.abs(s - price[te]) for k, s in pred.items()}
    res = {k: float(e.mean()) for k, e in err.items()}
    best = min((b for b in res if b != "model"), key=lambda b: res[b])
    lo, hi = interval(c["day"][te], err["model"] - err[best])
    return {"train": int(tr.sum()), "n": int(te.sum()), "res": res, "best": best, "lo": lo, "hi": hi,
            "first": utc(int(t[te][0])), "last": utc(int(t[te][-1])), "names": list(f)}


def price_frame(v: dict, c: dict, price: np.ndarray) -> dict:
    """Features of forecast 2 per UTC hour of D+1: prices already published at 11:30 on D, forecasts of 11:00."""
    day = c["day"]

    def lagged(k: int) -> np.ndarray:
        out = np.concatenate([np.full(k, np.nan), price[:-k]])
        out[k:][day[:-k] >= day[k:]] = np.nan  # the 25-hour day: 24 hours earlier is the same day, not yet auctioned
        return out

    resid = v["load"] - v["wind"] - v["solar"]
    f = {"price of the same hour today": lagged(24), "price of the same hour yesterday": lagged(48),
         "price of the same hour a week before": lagged(168), "mean price today": lagged_day_mean(day, price),
         "wind forecast of 11:00": v["wind"], "solar forecast of 11:00": v["solar"],
         "week-ahead load forecast": v["load"], "residual load forecast": resid,
         "residual load against the day's mean": resid - by_day(day, resid, np.nanmean),
         "hour": c["hour"].astype(float), "weekday": c["weekday"].astype(float), "month": c["month"].astype(float)}
    return f | weather(len(day))


def lagged_day_mean(day: np.ndarray, price: np.ndarray) -> np.ndarray:
    """Mean day-ahead price of day D (public since D-1), on each hour of D+1."""
    means = {d: np.nanmean(price[day == d]) if (~np.isnan(price[day == d])).any() else np.nan for d in np.unique(day)}
    return np.array([means.get(d - 1, np.nan) for d in day])


def period(r: dict) -> str:
    return f"{r['first']:%d/%m/%Y} to {r['last']:%d/%m/%Y}"


def spike_row(r: dict, chosen: bool) -> str:
    m, res = r["res"]["model"], r["res"]
    base = "; ".join(f"{b} {res[b][0]:.0%} ({res[b][1]:.0f} of {r['k']})" for b in res if b != "model")
    wins = m[0] > res[r["best"]][0] and r["lo"] > 0
    verdict = "wins" if wins else "loses" if m[0] <= res[r["best"]][0] else "no clear win (interval includes 0)"
    return (f"| {r['label']}: an imbalance price at or above {r['thr']:.0f} EUR/MWh (top 5% of training) in the hour "
            f"| hours of D+1 (5.5 to 29.5 h ahead) | D 18:30 Belgian time | {period(r)} | {r['n']} hours, "
            f"{r['spikes']} with a spike, {r['k']} alerts | alerts right {m[0]:.0%} ({m[1]:.0f} of {r['k']}) | {base} "
            f"| {r['best']} | {verdict}; model minus best baseline {m[0] - res[r['best']][0]:+.0%} "
            f"(95% {r['lo']:+.0%} to {r['hi']:+.0%}); "
            f"{'chosen on validation Jul to Dec 2025' if chosen else 'not chosen on validation'} |")


def price_row(r: dict) -> str:
    res = r["res"]
    base = "; ".join(f"{b} {res[b]:.1f}" for b in res if b != "model")
    wins = res["model"] < res[r["best"]] and r["hi"] < 0
    verdict = "wins" if wins else "loses" if res["model"] >= res[r["best"]] else "no clear win (interval includes 0)"
    return (f"| Day-ahead price BE, hourly mean (EUR/MWh), before the auction | hours of D+1 (12.5 to 36.5 h ahead) "
            f"| D 11:30 Belgian time | {period(r)} | {r['n']} hours | mean absolute error {res['model']:.1f} | {base} "
            f"| {r['best']} | {verdict}; model minus best baseline {res['model'] - res[r['best']]:+.1f} "
            f"(95% {r['lo']:+.1f} to {r['hi']:+.1f}) |")


def main() -> None:
    t0 = time.monotonic()
    n, a, out = sm.load()
    hours = n // 4
    c = clock(hours)
    price_da, coverage = dayahead(hours)
    last_test = hours - 1
    covered = not np.isnan(price_da[last_test - 24:last_test + 1]).all() and np.isnan(
        price_da[sm.idx(sm.SPLIT.isoformat()) // 4:last_test + 1]).mean() < 0.02
    print(f"Elia history (cache of spike_model.py): {n} quarter-hours, {sm.T0:%d/%m/%Y} to "
          f"{utc(hours - 1):%d/%m/%Y %H:%M} UTC")
    print(f"Day-ahead prices BE ({DB}, read-only): {coverage}; covers the test period: {'yes' if covered else 'NO'}")
    rows = ["| Target | Horizon | Decision instant | Test period | n | Model | Baselines | Best baseline | Verdict |",
            "|---|---|---|---|---|---|---|---|---|"]
    what = "Spike risk per hour of tomorrow"
    tries = [(None, "without day-ahead prices", SETTINGS), (None, "without day-ahead prices, shallow setting", SHALLOW)]
    if covered:
        tries += [(price_da, "with day-ahead prices", SETTINGS), (price_da, "with day-ahead prices, shallow setting",
                                                                  SHALLOW)]
    runs = []
    for prices, label, settings in tries:
        r = spike_test(a, out, c, n, prices, f"{what}, {label}", settings)
        runs.append(r)
        aucs = ", ".join(f"{k} {v:.3f}" for k, v in r["auc"].items())
        print(f"Forecast 1, {label}: train {r['train']} hours, test {r['n']}, {len(r['names'])} inputs; AUC on the "
              f"test: {aucs}; model in-sample {r['in_sample']:.3f}")
    print(f"Inputs of forecast 1: {', '.join(r['names'])}")
    picked = max(runs, key=lambda r: r["val"]["res"]["model"][0])  # by the validation alone; the first on a tie
    for (_, label, _), r in zip(tries, runs, strict=True):
        v, res = r["val"], r["val"]["res"]
        print(f"Forecast 1, {label}, validation: alerts right {res['model'][0]:.0%} ({res['model'][1]:.0f} of "
              f"{v['k']}), persistence {res['persistence'][0]:.0%}, hour-of-day rate {res['hour-of-day rate'][0]:.0%}, "
              f"random {res['random'][0]:.0%} (fit on {v['fit']} hours to 30/06/2025, {v['n']} hours validated)")
        rows.append(spike_row(r, r is picked))
    print(f"Chosen by the validation alone (01/07/2025 to 31/12/2025, no test hour read): {picked['label']}")
    print("Leak check passed on each run: erasing everything measured from 18:00 on D, and the day-ahead values of the "
          "days after D+1, changes no feature of D+1 (12 test days).")
    if covered:
        r3 = price_test(a, c, n, price_da)
        rows.append(price_row(r3))
        print(f"Forecast 2: train {r3['train']} hours, test {r3['n']}; inputs: {', '.join(r3['names'])}")
        print("Leak check passed: erasing the day-ahead prices of D+1 and later, and the forecasts of the days after "
              "D+1, changes no feature of D+1 (12 test days).")
    else:
        why = f"not run: the dayahead table does not cover the test period ({coverage})"
        rows.append(f"| Spike risk per hour of tomorrow, with day-ahead prices | hours of D+1 | D 18:30 Belgian time "
                    f"| | | | | | {why} |")
        rows.append(f"| Day-ahead price BE, hourly mean, before the auction | hours of D+1 | D 11:30 Belgian time "
                    f"| | | | | | {why} |")
    rows.append("| The same forecasts with weather added | | | | | | | | not run: no weather source with checked "
                "terms; `weather()` is where its frame joins |")
    table = "\n".join(rows)
    print("\n" + table)
    if OUT:
        Path(OUT).write_text(table + "\n", encoding="utf-8")
    print(f"\nrun {time.monotonic() - t0:.0f} s")


if __name__ == "__main__":
    main()
