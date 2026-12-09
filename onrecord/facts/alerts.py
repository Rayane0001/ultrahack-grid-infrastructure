"""Alerts (P1, P2), checked after every collection and graded once their 90 minutes have passed.

P1: the model of proof/spike_model.py, trained once on validated history (same data, features and split), then scored
at the start of each quarter-hour on the near-real-time inputs; an alert when the risk is among the 5% riskiest of the
test year. P2: the first notice of a forced outage of 300 MW or more; the same unit within 6 h counts once."""
import json
import pickle
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from onrecord import db as dbm

PROOF = Path(__file__).parents[2] / "proof"
MODEL = Path("data/spike_model.pkl")
OUTAGE_MW, SAME_UNIT, LIVE = 300, timedelta(hours=6), timedelta(hours=1)
# `python3 proof/elia_proof.py alert`, run 7 Dec 2026: top-1% price within 90 min after a notice, against any 90 min
OUTAGE_RATE = {"after": 11, "any": 4, "notices": 87, "since": "2024-05-22", "measured": "2026-12-07"}
KEYS = [f"{s}_{c}" for s in ("imb", "wind", "load", "solar") for c in ("m", "f", "d")]


def proof():
    sys.path.insert(0, str(PROOF))
    import spike_model  # the measured script, reused as is

    return spike_model


def features(a: dict, out: np.ndarray) -> np.ndarray:
    """The script's features, in its order (proof/spike_model.py main)."""
    sm = proof()
    lag = sm.lag
    price, si = a["imb_m"], a["imb_f"]
    resid = a["load_d"] - a["wind_d"] - a["solar_d"]
    t = np.arange(len(price))
    cols = [lag(si, 1), lag(si, 2), lag(si, 4), lag(price, 1), lag(price, 2),
            np.nanmax([lag(price, k) for k in (1, 2, 3, 4)], axis=0),
            lag(a["wind_m"] - a["wind_f"], 1), lag(a["solar_m"] - a["solar_f"], 1), lag(a["load_m"] - a["load_f"], 1),
            lag(resid, -2), lag(resid, -5) - lag(resid, 1), lag(a["solar_d"], -2), lag(a["wind_d"], -2),
            lag(out, 1), sum(lag(out, k) for k in range(1, 7)), (t % 96) / 4, ((t // 96) + sm.T0.weekday()) % 7,
            np.array([(sm.T0 + timedelta(minutes=15 * int(i))).month for i in t])]
    return np.column_stack(cols)


def train(cache: str = "data/elia_cache") -> dict:
    """Train as the script does (to 31 Dec 2025, test 2026) and fix the alert cutoff: the 5% riskiest of the test."""
    from sklearn.ensemble import HistGradientBoostingClassifier

    sm = proof()
    sm.CACHE = cache
    n, a, out = sm.load()
    X, price = features(a, out), a["imb_m"]
    t, split = np.arange(len(price)), sm.idx(sm.SPLIT.isoformat())
    future = np.nanmax([sm.lag(price, -k) for k in range(sm.AHEAD)], axis=0)
    thr = float(np.nanpercentile(price[:split], 95))
    ok = ~np.isnan(future) & ~np.isnan(X[:, 3]) & (t < n - sm.AHEAD)
    y = future >= thr
    tr, te = ok & (t < split), ok & (t >= split)
    model = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, random_state=0).fit(X[tr], y[tr])
    p, base, yt = model.predict_proba(X[te])[:, 1], X[te, 5], y[te]  # base: the script's "highest price in last hour"

    def right(s, m):  # the script's report: share of alerts followed by a spike, the same 5% alert budget for both
        return float(yt[m][np.argsort(-s[m])[:max(1, int(0.05 * m.sum()))]].mean())

    k = max(1, int(0.05 * te.sum()))
    top = np.argsort(-p)[:k]
    every, calm = np.ones(len(p), bool), base < thr  # calm: no top-5% price in the last hour yet
    m = {"model": model, "threshold": thr, "cutoff": float(p[top[-1]]), "precision": right(p, every),
         "baseline": right(base, every), "calm": right(p, calm), "calm_baseline": right(base, calm),
         "chance": float(yt.mean()), "calm_chance": float(yt[calm].mean()),
         "ranks": np.quantile(p, np.linspace(0, 1, 101)).tolist(),  # ranks[i]: riskier than i% of the test
         "alerts": k, "test_from": sm.SPLIT.date().isoformat(), "test_to": (sm.T0 + timedelta(minutes=15 * n)).date()
         .isoformat(), "trained": dbm.now()}
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    MODEL.write_bytes(pickle.dumps(m))
    return m


def model() -> dict:
    return pickle.loads(MODEL.read_bytes()) if MODEL.exists() else train()


def _rows(conn, table: str, cols: str, since: str, where: str = "1"):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchone():
        return []
    return conn.execute(f"SELECT datetime, {cols} FROM {table} WHERE datetime >= ? AND ({where})", (since,)).fetchall()


def live_arrays(conn, t: int, as_of: str, back: int = 8) -> tuple[dict, np.ndarray]:
    """The inputs from `back` quarter-hours before t to its 90 minutes, from the stored series public at as_of:
    validated first, else live."""
    sm = proof()
    size = t + sm.AHEAD + 1
    a = {k: np.full(size, np.nan) for k in KEYS}
    since = dbm_iso(sm.T0 + timedelta(minutes=15 * (t - back)))
    vis = f"visible_from <= '{as_of}'"
    for table, m, f in (("elia_ods162", "imb_m", "imb_f"), ("elia_ods134", "imb_m", "imb_f")):  # validated wins
        for r in _rows(conn, table, "imbalanceprice, systemimbalance", since, vis):
            i = sm.idx(r[0])
            if i < size:
                a[m][i], a[f][i] = r[1], r[2]
    for name, live, da in (("wind", "elia_ods086", "elia_ods086_da"), ("solar", "elia_ods210", "elia_ods210_da"),
                           ("load", "elia_ods002", "elia_ods002_da")):
        for r in _rows(conn, live, "measured, mostrecentforecast", since, vis):
            if (i := sm.idx(r[0])) < size:
                a[f"{name}_m"][i], a[f"{name}_f"][i] = r[1], r[2]
        for r in _rows(conn, da, "dayaheadforecast", since):  # forecasts of the future: public by definition
            if (i := sm.idx(r[0])) < size:
                a[f"{name}_d"][i] = r[1]
    out = np.zeros(size)
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'elia_ods202'").fetchone():
        for r in conn.execute("SELECT lastupdated, technicalpmax - coalesce(availablepowerduringoutage, 0) FROM "
                              "elia_ods202 WHERE type = 'Forced' AND version = 1 AND lastupdated >= ? AND "
                              "visible_from <= ?", (since, as_of)):
            if r[1] >= 100 and 0 <= (i := sm.idx(r[0])) < size:
                out[i] += r[1]
    return a, out


def dbm_iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def spike(conn, as_of: str | None = None) -> dict | None:
    """P1: score the quarter-hour that starts after the latest published price; alert if among the riskiest."""
    as_of, sm = as_of or dbm.now(), proof()
    last = conn.execute("SELECT max(datetime) FROM elia_ods162 WHERE visible_from <= ?", (as_of,)).fetchone()[0] \
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'elia_ods162'").fetchone() else None
    if not last:
        return None
    t = sm.idx(last) + 1
    start = dbm_iso(sm.T0 + timedelta(minutes=15 * t))
    conn.execute("CREATE TABLE IF NOT EXISTS spike_score (at TEXT PRIMARY KEY, risk REAL NOT NULL, scored_at TEXT)")
    if conn.execute("SELECT 1 FROM spike_score WHERE at = ?", (start,)).fetchone():
        return None
    m = model()
    risk = float(m["model"].predict_proba(features(*live_arrays(conn, t, as_of))[t:t + 1])[0, 1])
    conn.execute("INSERT INTO spike_score VALUES (?,?,?)", (start, risk, as_of))
    conn.commit()
    if risk < m["cutoff"]:
        return None
    recent = conn.execute("SELECT 1 FROM alert WHERE kind = 'spike' AND json_extract(payload, '$.quarter') >= ?",
                          (dbm_iso(sm.T0 + timedelta(minutes=15 * (t - sm.AHEAD))),)).fetchone()
    if recent:  # one alert per 90-minute window
        return None
    return _alert(conn, f"spike_{start}", "spike", as_of, None, {
        "quarter": start, "risk": risk, "cutoff": m["cutoff"], "threshold": m["threshold"],
        "precision": m["precision"], "baseline": m["baseline"], "test_alerts": m["alerts"], "test_from": m["test_from"],
        "test_to": m["test_to"]})


def outages(conn, as_of: str | None = None) -> list[dict]:
    """P2: first notices of forced outages of 300 MW or more, seen in the last hour, the same unit within 6 h once."""
    as_of = as_of or dbm.now()
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'elia_ods202'").fetchone():
        return []
    rows = conn.execute("SELECT * FROM elia_ods202 WHERE type = 'Forced' AND version = 1 AND visible_from <= ? AND "
                        "visible_from >= ? AND technicalpmax - coalesce(availablepowerduringoutage, 0) >= ? "
                        "ORDER BY startdatetime", (as_of, dbm_iso(_t(as_of) - LIVE), OUTAGE_MW)).fetchall()
    out = []
    for r in rows:
        prior = conn.execute("SELECT 1 FROM alert WHERE kind = 'outage' AND json_extract(payload, '$.unit') = ? AND "
                             "json_extract(payload, '$.start') >= ?", (r["productionunitname"],
                                                                       dbm_iso(_t(r["startdatetime"]) - SAME_UNIT)))
        if prior.fetchone() or conn.execute("SELECT 1 FROM alert WHERE id = ?", (f"outage_{r['mrid']}",)).fetchone():
            continue
        out.append(_alert(conn, f"outage_{r['mrid']}", "outage", as_of, r["lastupdated"], {
            "unit": r["productionunitname"], "lost_mw": r["technicalpmax"] - (r["availablepowerduringoutage"] or 0),
            "start": r["startdatetime"], "mrid": r["mrid"]}))
    return out


def _t(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def _alert(conn, aid, kind, at, notice_at, payload) -> dict:
    conn.execute("INSERT OR IGNORE INTO alert (id, kind, at, notice_at, payload) VALUES (?,?,?,?,?)",
                 (aid, kind, at, notice_at, json.dumps(payload)))
    conn.commit()
    dbm.log(conn, "alert", f"{kind} alert {aid}", id=aid, notice_at=notice_at, alert_at=at)
    return {"id": aid, "kind": kind, "at": at, "notice_at": notice_at, "payload": payload}


def grade(conn, now: str | None = None) -> int:
    """Once 90 minutes have passed: did a top-5% (spike) or top-1% (outage) price follow? Validated price first."""
    now, sm, n = now or dbm.now(), proof(), 0
    th = conn.execute("SELECT data FROM event_threshold ORDER BY at DESC LIMIT 1").fetchone() if \
        conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'event_threshold'").fetchone() else None
    # graded before 9 Dec 2026 without its evidence: graded again, validated price first
    for a in conn.execute("SELECT * FROM alert WHERE outcome IS NULL OR json_extract(payload, '$.peak') IS NULL"
                          ).fetchall():
        p = json.loads(a["payload"])
        start = _t(p["quarter"] if a["kind"] == "spike" else p["start"]).replace(second=0)
        start -= timedelta(minutes=start.minute % 15)
        quarters = [dbm_iso(start + timedelta(minutes=15 * k)) for k in range(sm.AHEAD + 1)][:sm.AHEAD]
        if a["kind"] == "outage":
            quarters.append(dbm_iso(start + timedelta(minutes=15 * sm.AHEAD)))  # the script's 7-quarter window
        prices = []
        for q in quarters:
            r = (_rows(conn, "elia_ods134", "imbalanceprice", q, f"datetime = '{q}'") or
                 _rows(conn, "elia_ods162", "imbalanceprice", q, f"datetime = '{q}'"))
            prices += [(r[0][1], q)] if r else []
        if len(prices) < len(quarters) or (a["kind"] == "outage" and not th):
            continue
        limit = p["threshold"] if a["kind"] == "spike" else json.loads(th[0])["p99"]
        peak, at = max(prices)
        conn.execute("UPDATE alert SET outcome = ?, payload = json_set(payload, '$.peak', ?, '$.peak_at', ?, "
                     "'$.limit', ?) WHERE id = ?", ("right" if peak >= limit else "wrong", peak, at, limit, a["id"]))
        n += 1
    conn.commit()
    return n


def check(conn) -> list[dict]:
    """After each collection: new outage alerts, the spike score, then grading of past alerts."""
    out = outages(conn)
    if (s := spike(conn)) is not None:
        out.append(s)
    grade(conn)
    return out
