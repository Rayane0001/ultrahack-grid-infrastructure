"""Market events precomputed at collection (D10): extreme days, their four drivers in MW, rarity and precedents.

Definitions from spec §5.4; logic from proof/elia_proof.py (spike, causes, dominant).
"""
import json
from collections import defaultdict
from datetime import datetime, timedelta
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from onrecord import db as dbm
from onrecord.collect.elia import API, PAGE
from onrecord.facts.parties import owner_of_unit
from onrecord.tags import tag

FMT = "%Y-%m-%dT%H:%M:%SZ"
SOLAR_SWITCH = "2026-10-26T00:00:00Z"  # Elia replaced ods032 by ods209 on 26 Oct 2026
MIN_OUTAGE, MAIN_MIN, COVERED_MIN, TOP_DEEP, MAX_PRECEDENTS = 100, 200, 300, 60, 5
DRIVERS = ("outages", "wind", "solar", "load")


def ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def iso(t: datetime) -> str:
    return t.strftime(FMT)


def bday(s: str) -> str:
    return ts(s).astimezone(ZoneInfo("Europe/Brussels")).date().isoformat()


def api(ds: str, where: str, select: str = "*") -> str:
    """The query behind a figure: opening it returns the same row (F3). Dates and times are compared as
    date'...' literals: the API refuses a datetime compared with a quoted string."""
    return f"{API}/{ds}/records?" + urlencode({"where": where, "select": select})


def thresholds(prices: list[float]) -> dict:
    s = sorted(prices)
    return {k: s[int(q * (len(s) - 1))] for k, q in (("p95", .95), ("p99", .99), ("p01", .01))}


def outages(conn) -> dict[str, dict]:
    """First notice per forced outage (mrid) losing 100 MW or more, stored as facts; returns them by mrid."""
    out = {}
    for r in conn.execute("SELECT * FROM elia_ods202 WHERE type = 'Forced' ORDER BY startdatetime, version"):
        lost = (r["technicalpmax"] or 0) - (r["availablepowerduringoutage"] or 0)
        if r["mrid"] in out or lost < MIN_OUTAGE:
            continue
        p = {"unit": r["productionunitname"], "lost_mw": lost, "start": r["startdatetime"],
             "notice": r["lastupdated"], "reason": r["outagereason"], "mrid": r["mrid"], "version": r["version"]}
        p["fact_id"] = dbm.add_fact(
            conn, kind="measure", key=("outage", r["mrid"]), payload={"template": "outage", **p},
            source_title="Elia Open Data ods202", url=f"{PAGE}/ods202/", published=r["lastupdated"],
            visible_from=r["visible_from"], query=api("ods202", f'mrid="{r["mrid"]}" and version={r["version"]:g}'),
            party_id=owner_of_unit(r["productionunitname"]), tags=tag("", "ods202"),
            search=f"forced outage {p['unit']} {lost:.0f} MW lost, started {p['start']}")
        out[r["mrid"]] = p
    return out


class Series:
    """Measured minus latest forecast per quarter-hour, read once per dataset."""

    def __init__(self, conn):
        self.d = {ds: {r[0]: (r[1], r[2], r[3]) for r in conn.execute(
            f"SELECT datetime, measured, mostrecentforecast, visible_from FROM elia_{ds}")}
            for ds in ("ods031", "ods032", "ods209", "ods001")}

    def gap(self, ds, t):
        m, f, vis = self.d[ds].get(t, (None, None, None))
        return (None, None) if m is None or f is None else (m - f, vis)


def drivers(t: str, notices: list[dict], series: Series) -> tuple[dict, list[dict], list[str]]:
    """MW contribution of each public driver at quarter-hour t (negative = towards shortfall)."""
    lo = iso(ts(t) - timedelta(hours=3))
    units = {}
    for o in notices:
        if lo <= o["start"] <= t:
            units.setdefault(o["unit"], o)  # first notice per unit
    d, vis = {"outages": -sum(o["lost_mw"] for o in units.values()) if units else 0.0}, []
    for name, ds, sign in (("wind", "ods031", 1), ("solar", "ods032" if t < SOLAR_SWITCH else "ods209", 1),
                           ("load", "ods001", -1)):
        g, v = series.gap(ds, t)
        d[name] = None if g is None else sign * g
        vis += [v] if v else []
    return d, list(units.values()), vis


def main_driver(d: dict, sgn: int) -> str | None:
    known = {k: v for k, v in d.items() if v is not None}
    name = max(known, key=lambda k: sgn * known[k], default=None)
    return name if name and sgn * known[name] >= MAIN_MIN else None


def build(conn) -> int:
    """Recompute thresholds and every event card. Idempotent: rows are replaced, facts keep first_seen."""
    rows = [dict(r) for r in conn.execute("SELECT datetime, systemimbalance AS si, imbalanceprice AS p, qualitystatus,"
                                          " visible_from FROM elia_ods134 WHERE si IS NOT NULL AND p IS NOT NULL"
                                          " ORDER BY datetime")]
    if not rows:
        raise RuntimeError("elia_ods134 is empty: collect it before building events")
    th = thresholds([r["p"] for r in rows])
    conn.execute("CREATE TABLE IF NOT EXISTS event_threshold (at TEXT PRIMARY KEY, data TEXT NOT NULL)")
    conn.execute("INSERT OR REPLACE INTO event_threshold VALUES (?, ?)", (dbm.now(), json.dumps(th)))
    by_day = defaultdict(list)
    for r in rows:
        by_day[bday(r["datetime"])].append(r)
    deep = {s: {d: max(rs, key=lambda r: s * r["si"]) for d, rs in by_day.items()} for s in (-1, 1)}
    wanted = set()
    for d, rs in by_day.items():
        if max(r["p"] for r in rs) >= th["p95"]:
            wanted.add((d, -1))
        if min(r["p"] for r in rs) <= th["p01"]:
            wanted.add((d, 1))
    for s in (-1, 1):
        wanted |= {(d, s) for d in sorted(deep[s], key=lambda d: -s * deep[s][d]["si"])[:TOP_DEEP]}
    notices, series = list(outages(conn).values()), Series(conn)
    cards = {k: card(k[0], k[1], by_day[k[0]], deep, th, notices, series) for k in sorted(wanted)}
    for c in cards.values():
        c["precedents"] = [precedent(by_day[p], deep[c["sgn"]][p], c, notices, series) for p in c.pop("precedent_days")]
        store(conn, c)
    conn.commit()
    return len(cards)


def precedent(rs: list[dict], r: dict, c: dict, notices, series) -> dict:
    """A day with the largest imbalance at 80% or more of this one's, described at its deepest quarter-hour."""
    t = ts(r["datetime"])
    lo, up = iso(t - timedelta(hours=2)), iso(t + timedelta(hours=3))
    win = [x for x in rs if lo <= x["datetime"] <= up]
    peak = max(win, key=lambda x: x["p"]) if c["sgn"] < 0 else min(win, key=lambda x: x["p"])
    main = main_driver(drivers(r["datetime"], notices, series)[0], c["sgn"])
    return {"day": bday(r["datetime"]), "at": r["datetime"], "imbalance": r["si"], "price": peak["p"],
            "price_at": peak["datetime"], "main_driver": main,
            "same_cause": main is not None and main == c["main_driver"],
            "query": api("ods134", f"datetime>=date'{lo}' and datetime<=date'{up}'",
                         "datetime,systemimbalance,imbalanceprice")}


def card(d: str, sgn: int, rs: list[dict], deep: dict, th: dict, notices, series) -> dict:
    hi = sgn < 0
    peak = max(rs, key=lambda r: r["p"]) if hi else min(rs, key=lambda r: r["p"])
    extreme = peak["p"] >= th["p95"] if hi else peak["p"] <= th["p01"]
    if not extreme:  # a deep-imbalance day without extreme price: anchor on its deepest quarter-hour
        peak = deep[sgn][d]
    lo, up = iso(ts(peak["datetime"]) - timedelta(hours=2)), iso(ts(peak["datetime"]) + timedelta(hours=2))
    at = max((r for r in rs if lo <= r["datetime"] <= up), key=lambda r: sgn * r["si"])
    if not extreme:
        peak = max((r for r in rs if lo <= r["datetime"] <= up), key=lambda r: (1 if hi else -1) * r["p"])
    drv, units, vis = drivers(at["datetime"], notices, series)
    size = sgn * at["si"]
    prior = [p for p in deep[sgn] if p < d and sgn * deep[sgn][p]["si"] > size]
    similar = sorted((p for p in deep[sgn] if p < d and sgn * deep[sgn][p]["si"] >= .8 * size),
                     key=lambda p: -sgn * deep[sgn][p]["si"])
    level = ("top1" if peak["p"] >= th["p99"] else "top5" if peak["p"] >= th["p95"] else None) if hi else \
        ("bottom1" if peak["p"] <= th["p01"] else None)
    return {
        "day": d, "direction": "shortfall" if hi else "surplus", "sgn": sgn, "at": at["datetime"],
        "imbalance": at["si"], "quality": at["qualitystatus"], "price": peak["p"], "price_at": peak["datetime"],
        "price_quality": peak["qualitystatus"], "level": level, "thresholds": th, "drivers": drv,
        "units": [{k: u[k] for k in ("unit", "lost_mw", "start", "notice", "fact_id")} for u in units],
        "missing": [k for k, v in drv.items() if v is None], "main_driver": main_driver(drv, sgn),
        "unexplained": at["si"] - sum(v for v in drv.values() if v is not None),
        "covered": abs(at["si"]) >= COVERED_MIN, "rank": len(prior) + 1, "deeper_since": max(prior, default=None),
        "precedent_days": [] if abs(at["si"]) < COVERED_MIN else similar[:MAX_PRECEDENTS],
        "visible_from": max([at["visible_from"], peak["visible_from"], *vis, *(u["notice"] for u in units)]),
    }


def store(conn, c: dict) -> None:
    eid = f"e_{c['day']}_{c['direction']}"
    where = f"datetime=date'{c['at']}' or datetime=date'{c['price_at']}'"  # the API refuses datetime="..."
    text = (f"{c['direction']} of {abs(c['imbalance']):.0f} MW on {c['day']}, imbalance price {c['price']:.0f} EUR/MWh,"
            f" main driver {c['main_driver'] or 'none above 200 MW'}"
            + "".join(f", forced outage {u['unit']} {u['lost_mw']:.0f} MW" for u in c["units"]))
    c["fact_id"] = dbm.add_fact(
        conn, kind="measure", key=("event", c["day"], c["direction"]), payload={"template": "event", **c},
        source_title="Elia Open Data ods134", url=f"{PAGE}/ods134/", published=c["at"], visible_from=c["visible_from"],
        query=api("ods134", where, "datetime,systemimbalance,imbalanceprice,qualitystatus"),
        tags=tag(text, "ods134"), search=text)
    if c["covered"]:  # "has this happened before?" is its own fact, so it can be chosen apart from the event
        prec = {k: c[k] for k in ("day", "direction", "sgn", "imbalance", "precedents")} | {"event": c["fact_id"]}
        c["precedents_fact_id"] = dbm.add_fact(
            conn, kind="measure", key=("precedents", c["day"], c["direction"]), payload={"template": "precedents"},
            source_title="Elia Open Data ods134", url=f"{PAGE}/ods134/", published=c["at"],
            visible_from=c["visible_from"], tags=tag(text, "ods134"), search=f"earlier days like the {text}",
            # each day's imbalance and price quarter-hours: every figure of the line is in the query's reply (F3, F17)
            query=api("ods134", " or ".join(f"datetime=date'{x}'" for p in c["precedents"]
                                            for x in dict.fromkeys((p["at"], p["price_at"]))) or where,
                      "datetime,systemimbalance,imbalanceprice"))
        conn.execute("UPDATE fact SET payload = ? WHERE id = ?",
                     (json.dumps({"template": "precedents", **prec}), c["precedents_fact_id"]))
    # payloads change when history grows (rank, precedents): keep facts current, first_seen untouched
    conn.execute("UPDATE fact SET payload = ? WHERE id = ?", (json.dumps({"template": "event", **c}), c["fact_id"]))
    conn.execute("INSERT OR REPLACE INTO event (id, day, direction, at, imbalance, price, price_at, rank, drivers,"
                 " main_driver, unexplained, visible_from) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                 (eid, c["day"], c["direction"], c["at"], c["imbalance"], c["price"], c["price_at"], c["rank"],
                  json.dumps(c["drivers"]), c["main_driver"], c["unexplained"], c["visible_from"]))
