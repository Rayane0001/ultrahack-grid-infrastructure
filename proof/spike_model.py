# /// script
# dependencies = ["numpy", "scikit-learn"]
# ///
"""Spike-risk model on Elia Open Data: chance of a top-5% imbalance price in the next 90 minutes.

Run: uv run proof/spike_model.py [cache_dir]     (no key; downloads about 20 MB once)
Trained on 22/05/2024 to 31/12/2025, tested on 2026 (never seen in training).
Inputs are only what is public when the quarter-hour starts: the last system imbalance and price,
the last wind, solar and load forecast errors, day-ahead forecasts, forced-outage notices, the clock.
shortcut: validated values stand in for the near-real-time ones (ods162); switch when run live.
"""
import csv, io, os, sys, tempfile, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.metrics import average_precision_score, roc_auc_score

API = "https://opendata.elia.be/api/explore/v2.1/catalog/datasets"
CACHE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(tempfile.gettempdir(), "elia_cache")
T0 = datetime(2024, 5, 22, tzinfo=timezone.utc)
SPLIT = datetime(2026, 1, 1, tzinfo=timezone.utc)
AHEAD = 6  # quarter-hours: 90 minutes


def export(name, ds, **params):
    path = os.path.join(CACHE, name + ".csv")
    if not os.path.exists(path):
        os.makedirs(CACHE, exist_ok=True)
        url = f"{API}/{ds}/exports/csv?" + urllib.parse.urlencode({"delimiter": ";", **params})
        with urllib.request.urlopen(url, timeout=180) as r, open(path, "wb") as f:
            f.write(r.read())
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f, delimiter=";"))


def idx(s):
    return int((datetime.fromisoformat(s).astimezone(timezone.utc) - T0).total_seconds() // 900)


def load():
    since = 'datetime>="2024-05-22T00:00:00Z"'
    sets = {
        "imb": export("ods134", "ods134", select="datetime,imbalanceprice as m,systemimbalance as f", where=since),
        "wind": export("ods031", "ods031", select="datetime,sum(measured) as m,sum(mostrecentforecast) as f,"
                       "sum(dayaheadforecast) as d", group_by="datetime", where=since),
        "load": export("ods001", "ods001", select="datetime,totalload as m,mostrecentforecast as f,"
                       "dayaheadforecast as d", where=since),
        # Elia replaced the solar dataset on 26/10/2026
        "solar": export("ods032", "ods032", select="datetime,measured as m,mostrecentforecast as f,"
                        "dayaheadforecast as d", where=since + ' and region="Belgium"')
                 + export("ods209", "ods209", select="datetime,measured_upscaled as m,mostrecentforecast as f,"
                          "dayaheadforecast as d", where='region="Belgium" and gridconnectiontype="Total"'),
    }
    n = max(idx(r["datetime"]) for r in sets["imb"] if r["m"]) + 1
    a = {}
    for name, rows in sets.items():
        for col in ("m", "f", "d"):
            v = np.full(n + AHEAD, np.nan)
            for r in rows:
                i = idx(r["datetime"])
                if 0 <= i < n + AHEAD and r.get(col):
                    v[i] = float(r[col])
            a[name + "_" + col] = v
    out = np.zeros(n + AHEAD)  # MW lost in forced-outage notices, placed at the quarter-hour of PUBLICATION
    for r in export("ods202", "ods202", where='type="Forced" and version=1 and startdatetime>="2024-05-22T00:00:00Z"'):
        lost = float(r["technicalpmax"] or 0) - float(r["availablepowerduringoutage"] or 0)
        i = idx(r["lastupdated"])
        if lost >= 100 and 0 <= i < n:
            out[i] += lost
    return n, a, out


def lag(v, k):  # value k quarter-hours earlier (k<0: later)
    r = np.full(len(v), np.nan)
    if k > 0:
        r[k:] = v[:-k]
    elif k < 0:
        r[:k] = v[-k:]
    else:
        r[:] = v
    return r


def main():
    n, a, out = load()
    price, si = a["imb_m"], a["imb_f"]
    resid = a["load_d"] - a["wind_d"] - a["solar_d"]  # day-ahead residual load
    t = np.arange(len(price))
    hour = (t % 96) / 4
    feats = {
        "last imbalance": lag(si, 1), "imbalance 30 min ago": lag(si, 2), "imbalance 1 h ago": lag(si, 4),
        "last price": lag(price, 1), "price 30 min ago": lag(price, 2),
        "highest price in the last hour": np.nanmax([lag(price, k) for k in (1, 2, 3, 4)], axis=0),
        "wind forecast error": lag(a["wind_m"] - a["wind_f"], 1),
        "solar forecast error": lag(a["solar_m"] - a["solar_f"], 1),
        "load forecast error": lag(a["load_m"] - a["load_f"], 1),
        "day-ahead residual load": lag(resid, -2),
        "day-ahead residual load ramp": lag(resid, -5) - lag(resid, 1),
        "day-ahead solar": lag(a["solar_d"], -2), "day-ahead wind": lag(a["wind_d"], -2),
        "outage MW notified in the last 15 min": lag(out, 1),
        "outage MW notified in the last 90 min": sum(lag(out, k) for k in range(1, 7)),
        "hour": hour, "weekday": ((t // 96) + T0.weekday()) % 7, "month": np.array(
            [(T0 + timedelta(minutes=15 * int(i))).month for i in t]),
    }
    X = np.column_stack(list(feats.values()))
    future = np.nanmax([lag(price, -k) for k in range(AHEAD)], axis=0)
    split = idx(SPLIT.isoformat())
    thr = np.nanpercentile(price[:split], 95)
    ok = ~np.isnan(future) & ~np.isnan(feats["last price"]) & (t < n - AHEAD)
    y = future >= thr
    tr, te = ok & (t < split), ok & (t >= split)
    model = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, random_state=0).fit(X[tr], y[tr])
    p = np.full(len(t), np.nan)
    p[te] = model.predict_proba(X[te])[:, 1]
    base = feats["highest price in the last hour"]

    print(f"Top-5% price threshold (from training period only): {thr:.0f} EUR/MWh")
    print(f"Train {tr.sum()} quarter-hours (to 31/12/2025), test {te.sum()} (2026). "
          f"Share of test quarter-hours followed by a spike within 90 min: {y[te].mean():.1%}")

    def report(name, m):
        k = max(1, int(0.05 * m.sum()))  # same alert budget for both: the 5% riskiest quarter-hours
        rows = []
        for label, s in (("model", p), ("baseline: highest price in the last hour", base)):
            top = np.argsort(-s[m])[:k]
            hit = y[m][top]
            rows.append((label, roc_auc_score(y[m], s[m]), average_precision_score(y[m], s[m]),
                         hit.mean(), hit.sum() / y[m].sum()))
        print(f"\n{name}: {m.sum()} quarter-hours, {y[m].sum()} followed by a spike")
        for label, auc, ap, prec, rec in rows:
            print(f"  {label:42} AUC {auc:.3f}  avg precision {ap:.3f}  "
                  f"alerts right {prec:.0%}  spikes caught {rec:.0%}")

    report("ALL test quarter-hours", te)
    calm = te & (base < thr)  # no top-5% price in the last hour: the spike has not started yet
    report("NEW spikes only (no top-5% price in the last hour)", calm)

    imp = permutation_importance(model, X[calm], y[calm], n_repeats=3, random_state=0, scoring="average_precision")
    names = list(feats)
    print("\nWhat the model uses most for new spikes (drop in avg precision when shuffled):")
    for i in np.argsort(-imp.importances_mean)[:6]:
        print(f"  {names[i]:40} {imp.importances_mean[i]:.3f}")

    print("\n9 Nov 2026, Tihange 3 trip (notice published 17:56 UTC): model risk by quarter-hour")
    for hm in ("17:30", "17:45", "18:00", "18:15", "18:30"):
        i = idx(f"2026-11-09T{hm}:00+00:00")
        print(f"  {hm} UTC  risk {p[i]:.0%}   price that quarter-hour {price[i]:.0f}")
    assert 0.5 < roc_auc_score(y[te], p[te]) <= 1  # self-check: the model beats a coin on unseen data


if __name__ == "__main__":
    main()
