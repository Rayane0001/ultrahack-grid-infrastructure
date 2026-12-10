"""Market events precomputed at collection (D10): extreme days, their four drivers in MW, rarity and precedents;
every other extreme episode of the day, and each price against the record before it.

Definitions from spec §5.4; logic from proof/elia_proof.py (spike, causes, dominant).
"""
import json
from bisect import bisect_left
from collections import defaultdict
from datetime import datetime, timedelta
from functools import cache
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import numpy as np

from onrecord import db as dbm
from onrecord.collect.elia import API, PAGE
from onrecord.facts.parties import owner_of_unit
from onrecord.tags import tag

FMT = "%Y-%m-%dT%H:%M:%SZ"
SOLAR_SWITCH = "2026-10-26T00:00:00Z"  # Elia replaced ods032 by ods209 on 26 Oct 2026
MIN_OUTAGE, MAIN_MIN, COVERED_MIN, TOP_DEEP, MAX_PRECEDENTS = 100, 200, 300, 60, 5
DRIVERS = ("outages", "wind", "solar", "load")
START = "2024-05-22"
GAP = timedelta(minutes=30)  # one quarter-hour back below the threshold does not end an episode
NOT_FLAGGED = 'not qualitystatus="DataIssue"'


def ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def iso(t: datetime) -> str:
    return t.strftime(FMT)


def bday(s: str) -> str:
    return ts(s).astimezone(ZoneInfo("Europe/Brussels")).date().isoformat()


@cache
def hour_day(hour: str) -> str:
    """The Belgian day of a UTC hour ('2026-12-07T23'): its quarter-hours share it, Belgium is a whole hour off UTC."""
    return bday(hour + ":00:00Z")


def day_start(d: str) -> str:
    return iso(datetime.fromisoformat(d).replace(tzinfo=ZoneInfo("Europe/Brussels")).astimezone(ZoneInfo("UTC")))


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
            # no version in the link: Elia's API serves only a notice's latest version (10 Dec 2026: version=1 of a
            # notice updated since returned no row, so the link opened nothing)
            visible_from=r["visible_from"], query=api("ods202", f'mrid="{r["mrid"]}"') + "&order_by=version+desc",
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
    wanted |= {(d, -1 if x == "shortfall" else 1) for d, x in conn.execute("SELECT day, direction FROM event")
               if d in by_day}  # a card stored under earlier thresholds is still shown: kept current
    notices, series, past = list(outages(conn).values()), Series(conn), Past(rows)
    cards = {k: card(k[0], k[1], by_day[k[0]], deep, th, notices, series) for k in sorted(wanted)}
    for (d, s), c in cards.items():
        c["precedents"] = [precedent(deep[c["sgn"]][p], c, notices, series) for p in c.pop("precedent_days")]
        c["episodes"] = []  # by fact id: a revised price moves an episode's key, the card names the current ones
        for run in episodes(by_day[d], th, s):
            peak = max(run, key=lambda r: -s * r["p"])
            span = [run[0]["datetime"], run[-1]["datetime"]]
            if span[0] <= c["price_at"] <= span[1]:
                c["span"] = span
                continue
            e = card(d, s, by_day[d], deep, th, notices, series, peak) | {"span": span, "precedents": []}
            e.pop("precedent_days")
            store(conn, e, past, "episode")
            c["episodes"].append(e["fact_id"])
        c.setdefault("span", [c["price_at"]] * 2)
        store(conn, c, past)
    conn.commit()
    return len(cards)


def episodes(rs: list[dict], th: dict, sgn: int) -> list[list[dict]]:
    """Runs of the day's quarter-hours in the top 1% (shortfall) or bottom 1% (surplus) of prices."""
    out = []
    for r in rs:
        if (r["p"] >= th["p99"]) if sgn < 0 else (r["p"] <= th["p01"]):
            if out and ts(r["datetime"]) - ts(out[-1][-1]["datetime"]) <= GAP:
                out[-1].append(r)
            else:
                out.append([r])
    return out


class Past:
    """Every price before a moment, without the values Elia flags DataIssue (possibly wrong)."""

    def __init__(self, rows: list[dict]):
        self.t = [r["datetime"] for r in rows]
        self.p = np.array([r["p"] for r in rows])
        self.bad = np.array([r["qualitystatus"] == "DataIssue" for r in rows])
        self.best = {}  # per direction: index of the record price among the first i+1 values, -1 before any
        for s in (-1, 1):
            v = np.where(self.bad, np.inf, s * self.p)
            new = v < np.concatenate(([np.inf], np.minimum.accumulate(v)[:-1]))
            self.best[s] = np.maximum.accumulate(np.where(new, np.arange(len(v)), -1))

    def history(self, c: dict) -> dict:
        """Quarter-hours at or beyond this price before its Belgian day, the last three such days, and whether it
        beats every earlier price (the record)."""
        s, price = c["sgn"], c["price"]
        n = bisect_left(self.t, day_start(c["day"]))
        beyond = s * self.p[:n] <= s * price
        hits = np.flatnonzero(beyond & ~self.bad[:n])
        days = []
        for i in hits[::-1]:
            if (d := hour_day(self.t[i][:13])) not in days:
                days.append(d)
                if len(days) == 3:
                    break
        m = bisect_left(self.t, c["price_at"])
        prev = int(self.best[s][m - 1]) if m and self.best[s][m - 1] >= 0 else None
        record = bool(prev is not None and s * price < s * self.p[prev])
        return {"count": len(hits), "days": days, "left_out": int((beyond & self.bad[:n]).sum()), "record": record,
                "flagged": c["price_quality"] == "DataIssue",
                "prev": None if prev is None else {"price": float(self.p[prev]), "at": self.t[prev]},
                "ratio": float(price / self.p[prev]) if record and s < 0 and self.p[prev] > 0 else None}


def precedent(r: dict, c: dict, notices, series) -> dict:
    """A day with the largest imbalance at 80% or more of this one's, described at its deepest quarter-hour: its
    imbalance, its price and its main driver are that quarter-hour's (tester, 10 Dec 2026: 29 Jun 2024 showed −1,681 MW
    with 625 EUR/MWh, the highest price within hours of it; the price at that quarter-hour was 400)."""
    main = main_driver(drivers(r["datetime"], notices, series)[0], c["sgn"])
    return {"day": bday(r["datetime"]), "at": r["datetime"], "imbalance": r["si"], "price": r["p"],
            "price_at": r["datetime"], "main_driver": main,
            "same_cause": main is not None and main == c["main_driver"],
            "query": api("ods134", f"datetime=date'{r['datetime']}'", "datetime,systemimbalance,imbalanceprice")}


def card(d: str, sgn: int, rs: list[dict], deep: dict, th: dict, notices, series, peak: dict | None = None) -> dict:
    """The day's event, at its most extreme price; or at `peak`, another extreme episode of the day."""
    hi = sgn < 0
    peak = peak or (max(rs, key=lambda r: r["p"]) if hi else min(rs, key=lambda r: r["p"]))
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


def store(conn, c: dict, past: Past, template: str = "event") -> None:
    """template "event": the day's card; "episode": another extreme episode of that day, kept apart so a week still
    counts one event per day."""
    eid = f"e_{c['day']}_{c['direction']}"
    key = (template, c["day"], c["direction"]) + ((c["price_at"],) if template == "episode" else ())
    where = f"datetime=date'{c['at']}' or datetime=date'{c['price_at']}'"  # the API refuses datetime="..."
    text = (f"{c['direction']} of {abs(c['imbalance']):.0f} MW on {c['day']}, imbalance price {c['price']:.0f} EUR/MWh,"
            f" main driver {c['main_driver'] or 'none above 200 MW'}"
            + "".join(f", forced outage {u['unit']} {u['lost_mw']:.0f} MW" for u in c["units"]))
    c["fact_id"] = dbm.add_fact(
        conn, kind="measure", key=key, payload={"template": template, **c},
        source_title="Elia Open Data ods134", url=f"{PAGE}/ods134/", published=c["at"], visible_from=c["visible_from"],
        query=api("ods134", where, "datetime,systemimbalance,imbalanceprice,qualitystatus"),
        tags=tag(text, "ods134"), search=text)
    h = past.history(c)
    op, order = (">=", "desc") if c["sgn"] < 0 else ("<=", "asc")
    query = (api("ods134", f"datetime<date'{c['price_at']}' and {NOT_FLAGGED}", "datetime,imbalanceprice")
             + f"&order_by=imbalanceprice%20{order}&limit=1") if h["record"] else (
        api("ods134", f"imbalanceprice{op}{c['price']} and datetime<date'{day_start(c['day'])}' and {NOT_FLAGGED}",
            "datetime,imbalanceprice") + "&order_by=datetime%20desc")  # total_count is the count, latest first
    h = {"template": "price_history", "start": START, "event": c["fact_id"],
         **{k: c[k] for k in ("day", "direction", "sgn", "price", "price_at")}, **h}
    c["history_fact_id"] = dbm.add_fact(
        conn, kind="measure", key=("price_history", c["day"], c["direction"], c["price_at"]), payload=h,
        source_title="Elia Open Data ods134", url=f"{PAGE}/ods134/", published=c["price_at"],
        visible_from=c["visible_from"], query=query, tags=tag(text, "ods134"),
        search=f"imbalance price {c['price']:.0f} EUR/MWh on {c['day']} against every price since {START}")
    conn.execute("UPDATE fact SET payload = ? WHERE id = ?", (json.dumps(h), c["history_fact_id"]))
    if c["covered"] and template == "event":  # "has this happened before?" is its own fact, chosen apart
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
    conn.execute("UPDATE fact SET payload = ? WHERE id = ?", (json.dumps({"template": template, **c}), c["fact_id"]))
    if template == "event":
        conn.execute("INSERT OR REPLACE INTO event (id, day, direction, at, imbalance, price, price_at, rank, drivers,"
                     " main_driver, unexplained, visible_from) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                     (eid, c["day"], c["direction"], c["at"], c["imbalance"], c["price"], c["price_at"], c["rank"],
                      json.dumps(c["drivers"]), c["main_driver"], c["unexplained"], c["visible_from"]))
