"""S9: the dashboard. Every figure is read by code from the record at the instant of the page, with the time of
its value, its source and, for a single value, the query that returns it. No model is called. A value that is
missing or older than two hours is said, never replaced: the page shows the record, not the present it lacks."""
import json
from collections import Counter, defaultdict
from datetime import timedelta
from statistics import mean

from onrecord.collect import elia, energycharts, stale
from onrecord.collect.elia import PAGE
from onrecord.evals.scoreboard import _runs
from onrecord.facts import alerts, predictions
from onrecord.facts.events import api, bday, iso, ts
from onrecord.questions import figure
from onrecord.render import hm, local, num, svg

VIEWS = {"overview": "Overview", "market": "Market", "assets": "Assets and outages", "parties": "Parties and files"}
CURRENT = timedelta(hours=2)  # older than this, a measured value is shown as not current
AUCTION = "13:00"  # Belgian time, the day before delivery
ZONES = {"BE": ("Belgium", svg.INK, "solid"), "FR": ("France", svg.BLUE, "dash"),
         "NL": ("Netherlands", svg.RED, "dot"), "DE": ("Germany", svg.SUN, "dash")}
FORECASTS = {"ods002_da": ("Load", svg.INK, "solid"), "ods086_da": ("Wind", svg.BLUE, "dash"),
             "ods210_da": ("Solar", svg.SUN, "dot")}
STANCES = {"supports": "Supports", "opposes": "Opposes", "asks_change": "Asks for a change",
           "asks_clarification": "Asks for clarification", "other": "Other"}
ELIA = "Elia Open Data {}"
LOST = "technicalpmax - coalesce(availablepowerduringoutage, 0)"
LATEST = "version = (SELECT max(version) FROM elia_ods202 WHERE mrid = o.mrid AND visible_from <= ?)"


def n0(x: float, decimals: int = 0, signed: bool = False) -> str:
    return num(x, "en", decimals, signed)


def stamp(at: str) -> str:
    return local(at).strftime("%d %b, %H:%M") if "T" in at else at


def tile(label, as_of, value=None, unit="", sub="", at=None, source="", url="", query=None, kind="fact", href=None,
         missing="No value in the record.", measured=True) -> dict:
    """One figure with what a reader needs to check it; `old` when the instant of a measured value is more than
    two hours back (a publication time is not an age: measured=False)."""
    return {"label": label, "value": value, "unit": unit, "sub": sub, "at": at and stamp(at), "source": source,
            "url": url, "query": query, "kind": kind, "href": href, "missing": missing,
            "old": measured and bool(at) and ts(as_of) - ts(at) > CURRENT}


def latest(conn, as_of: str, datasets: tuple, cols: str):
    """(dataset, row): the most recent value public at as_of, near-real-time dataset or validated history."""
    best = None
    for ds in datasets:
        r = conn.execute(f"SELECT datetime, {cols} FROM {elia.table(conn, ds)} WHERE visible_from <= ? AND datetime "
                         f"<= ? AND {cols.split(',')[0]} IS NOT NULL ORDER BY datetime DESC LIMIT 1",
                         (as_of, as_of)).fetchone()
        if r and (not best or r["datetime"] > best[1]["datetime"]):
            best = (ds, r)
    return best


def belgian_day(as_of: str, days: int = 0) -> tuple[str, str]:
    """The Belgian calendar day `days` after the day of as_of, as a UTC window."""
    start = (local(as_of) + timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)
    end = (start + timedelta(hours=36)).replace(hour=0)  # 36 hours then midnight: right on clock-change days
    utc = ts(as_of).tzinfo
    return iso(start.astimezone(utc)), iso(end.astimezone(utc))


def dayahead(conn, as_of: str, start: str, end: str, zone: str = "BE") -> list:
    energycharts.table(conn)
    return conn.execute("SELECT datetime, price, visible_from FROM dayahead WHERE zone = ? AND datetime >= ? AND "
                        "datetime < ? AND visible_from <= ? AND price IS NOT NULL ORDER BY datetime",
                        (zone, start, end, as_of)).fetchall()


def whole(rows: list, end: str) -> list:
    """The rows when they reach the end of the window, else none: the first hour of the Belgian day is published
    with the day before, and a mean over that hour is not the day's."""
    return rows if rows and ts(end) - ts(rows[-1]["datetime"]) <= timedelta(hours=1) else []


def price_url(zone: str, start: str, end: str) -> str:
    return f"{energycharts.API}?bzn={energycharts.ZONES[zone]}&start={start[:10]}&end={end[:10]}"


def notice(o) -> dict:
    return {**dict(o), "query": api("ods202", f'mrid="{o["mrid"]}" and version={o["version"]:g}')}


def forced_now(conn, as_of: str, floor: float = 1) -> list[dict]:
    """Forced outages running at as_of, latest public version of each notice, one line per unit (largest loss)."""
    rows = conn.execute(
        f"SELECT o.*, {LOST} AS lost FROM {elia.table(conn, 'ods202')} o WHERE {LATEST} AND type = 'Forced' AND "
        "outagestatus = 'Active' AND startdatetime <= ? AND enddatetime > ? AND lost >= ? ORDER BY lost DESC",
        (as_of, as_of, as_of, floor)).fetchall()
    out, units = [], set()
    for o in rows:
        if o["productionunitname"] not in units:
            units.add(o["productionunitname"])
            out.append(notice(o))
    return out


def spike_tile(conn, as_of: str) -> dict:
    label, s = "Spike risk, 90 minutes ahead", figure.score(conn, as_of)
    if not (s and alerts.MODEL.exists()):  # never trained here on a page view: said instead
        why = "No score on this server." if alerts.MODEL.exists() else "The spike model is not trained on this server."
        return tile(label, as_of, kind="prediction", href="/ahead", missing=why)
    m = alerts.model()
    over = "" if figure.running(s, as_of) else " Its 90 minutes are over: it says nothing about now."
    return tile(label, as_of, "Alert" if s["risk"] >= m["cutoff"] else "No alert", at=s["at"], kind="prediction",
                sub=f"Riskier than {figure.rank(m, s['risk'])}% of the test's quarter-hours; an alert starts at "
                f"{figure.ALERT_FROM}%.{over}", source="Scoreboard (ours)", url="/scoreboard", href="/ahead")


def market_tiles(conn, as_of: str) -> list[dict]:
    tiles, view, credit = [], "/dashboard/market", energycharts.CREDIT
    if p := latest(conn, as_of, ("ods162", "ods134"), "imbalanceprice, systemimbalance"):
        ds, r = p
        si = r["systemimbalance"]
        side = "shortfall" if (si or 0) < 0 else "surplus"
        tiles.append(tile("Imbalance price", as_of, n0(r["imbalanceprice"], 2), "EUR/MWh", at=r["datetime"],
                          sub=si is not None and f"System imbalance {n0(si, signed=True)} MW ({side})",
                          source=ELIA.format(ds), url=f"{PAGE}/{ds}/",
                          query=api(ds, f"datetime=date'{r['datetime']}'"), href=view))
    else:
        tiles.append(tile("Imbalance price", as_of, href=view))
    lo, hi = belgian_day(as_of)
    today = [r for r in dayahead(conn, as_of, lo, hi) if r["datetime"] <= as_of]
    if today and ts(as_of) - ts(today[-1]["datetime"]) < timedelta(hours=1):
        r = today[-1]
        tiles.append(tile("Day-ahead price, this hour", as_of, n0(r["price"], 2), "EUR/MWh", at=r["datetime"],
                          sub="Belgium", source=credit, url=price_url("BE", lo, hi), href=view))
    else:
        tiles.append(tile("Day-ahead price, this hour", as_of, href=view))
    lo, hi = belgian_day(as_of, 1)
    if rows := whole(dayahead(conn, as_of, lo, hi), hi):
        top, low = max(rows, key=lambda r: r["price"]), min(rows, key=lambda r: r["price"])
        tiles.append(tile("Day-ahead price, tomorrow", as_of, n0(mean(r["price"] for r in rows), 2), "EUR/MWh mean",
                          sub=f"Highest {n0(top['price'], 2)} at {hm(top['datetime'])}, lowest {n0(low['price'], 2)} "
                          f"at {hm(low['datetime'])}", at=max(r["visible_from"] for r in rows), source=credit,
                          measured=False, url=price_url("BE", lo, hi), href=view))
    else:
        tiles.append(tile("Day-ahead price, tomorrow", as_of, href=view,
                          missing=f"Not in the record: published around {AUCTION} Belgian time, collected once a day."))
    tiles.append(spike_tile(conn, as_of))
    out = forced_now(conn, as_of)
    seen = conn.execute("SELECT max(visible_from) FROM elia_ods202 WHERE visible_from <= ?", (as_of,)).fetchone()[0]
    units = f"{len(out)} unit{'s' * (len(out) != 1)}" + (f", largest {out[0]['productionunitname']}" if out else "")
    tiles.append(tile("Forced outages running", as_of, seen and n0(sum(o["lost"] for o in out)), "MW unavailable",
                      sub=units, at=seen, source=ELIA.format("ods202"), measured=False, url=f"{PAGE}/ods202/",
                      href="/dashboard/assets"))
    for label, datasets in (("Load", ("ods002", "ods001")), ("Wind", ("ods086", "ods031")),
                            ("Solar", ("ods210", "ods032"))):
        if p := latest(conn, as_of, datasets, "measured, mostrecentforecast"):
            ds, r = p
            f = r["mostrecentforecast"]
            tiles.append(tile(label, as_of, n0(r["measured"]), "MW", at=r["datetime"],
                              sub=f is not None and f"Elia's latest forecast for that quarter-hour: {n0(f)} MW",
                              source=ELIA.format(ds), url=f"{PAGE}/{ds}/", href=view))
        else:
            tiles.append(tile(label, as_of, href=view))
    return tiles


def record_tiles(conn, as_of: str) -> list[dict]:
    one = lambda sql, *a: conn.execute(sql, a).fetchone()[0]  # noqa: E731
    names = [r[0] for r in conn.execute("SELECT name FROM source")]
    late = stale(conn, names, ts(as_of))
    quotes = one("SELECT count(*) FROM fact WHERE kind = 'quote' AND visible_from <= ?", as_of)
    who = one("SELECT count(DISTINCT party_id) FROM fact WHERE kind = 'quote' AND visible_from <= ?", as_of)
    files = one("SELECT count(*) FROM dossier")
    runs, since = _runs(conn, 1), one("SELECT min(at) FROM journal")
    return [
        tile("Sources up to date", as_of, f"{len(names) - len(late)} of {len(names)}" if names else None,
             sub=late and f"{len(late)} late, each listed with its last success on the Sources page", href="/sources",
             missing="No source registered yet."),
        tile("Quotes checked word for word", as_of, n0(quotes),
             sub=f"from {who} organisations, in {files} regulatory files", href="/dashboard/parties"),
        tile("Imbalance events explained", as_of, n0(one("SELECT count(*) FROM event WHERE visible_from <= ?", as_of)),
             sub="largest shortfall and surplus of each day, with their drivers", href="/dashboard/assets"),
        tile("Fixed question set", as_of, runs and f"{runs[0]['wrong']} wrong", runs and f"of {runs[0]['questions']}",
             at=runs and runs[0]["at"], href="/scoreboard", missing="Not run yet on this server.", measured=False),
        tile("Journal", as_of, since and n0(one("SELECT count(*) FROM journal")), "lines",
             sub=since and f"since {stamp(since)}: collected, said, kept silent", href="/journal",
             missing="Nothing written yet."),
    ]


def overview(conn, as_of: str) -> dict:
    return {"market": market_tiles(conn, as_of), "record": record_tiles(conn, as_of)}


def months(conn, as_of: str, n: int = 12) -> list[dict]:
    """Imbalance price per Belgian calendar month over the validated history: mean, extremes, negative share."""
    by = defaultdict(list)
    for r in conn.execute(f"SELECT datetime, imbalanceprice p FROM {elia.table(conn, 'ods134')} WHERE datetime >= ? "
                          "AND visible_from <= ? AND imbalanceprice IS NOT NULL",
                          (iso(ts(as_of) - timedelta(days=31 * n)), as_of)):
        by[bday(r["datetime"])[:7]].append(r["p"])
    out = [{"month": m, "mean": mean(v), "max": max(v), "min": min(v), "quarters": len(v),
            "negative": 100 * sum(x < 0 for x in v) / len(v)} for m, v in sorted(by.items())][-n:]
    top = max((m["mean"] for m in out), default=0) or 1
    return [{**m, "width": round(100 * max(m["mean"], 0) / top)} for m in out]


def market(conn, as_of: str) -> dict:
    p, quarters = latest(conn, as_of, ("ods162", "ods134"), "imbalanceprice, systemimbalance"), {}
    if p:
        end, start = p[1]["datetime"], iso(ts(p[1]["datetime"]) - timedelta(hours=48))
        for ds in ("ods162", "ods134"):  # the validated history replaces the near-real-time value
            for r in conn.execute(f"SELECT datetime, systemimbalance, imbalanceprice FROM elia_{ds} WHERE datetime > "
                                  "? AND datetime <= ? AND visible_from <= ? ORDER BY datetime", (start, end, as_of)):
                quarters[r["datetime"]] = r
    rows = [quarters[k] for k in sorted(quarters)]
    lo, tomorrow, hi = belgian_day(as_of)[0], *belgian_day(as_of, 1)
    zones, table = [], []
    for z, (name, color, dash) in ZONES.items():
        zr = dayahead(conn, as_of, lo, hi, z)
        zones.append({"name": name, "color": color, "dash": dash, "step": True,
                      "points": [(r["datetime"], r["price"]) for r in zr]})
        now = [r for r in zr if r["datetime"] <= as_of and ts(as_of) - ts(r["datetime"]) < timedelta(hours=1)]
        later = [r["price"] for r in whole([r for r in zr if r["datetime"] >= tomorrow], hi)]
        table.append({"zone": name, "now": now and n0(now[-1]["price"], 2), "tomorrow": later and n0(mean(later), 2),
                      "top": later and n0(max(later), 2), "url": price_url(z, lo, hi)})
    ahead = iso(ts(as_of) + timedelta(hours=figure.HORIZON))
    fc = [{"name": name, "color": color, "dash": dash, "source": ds.split("_")[0],
           "points": [(r[0], r[1]) for r in conn.execute(  # the latest forecast, else the day-ahead one
               f"SELECT datetime, coalesce(mostrecentforecast, dayaheadforecast) FROM {elia.table(conn, ds)} WHERE "
               "datetime >= ? AND datetime < ? AND first_seen <= ? ORDER BY datetime", (as_of, ahead, as_of))]}
          for ds, (name, color, dash) in FORECASTS.items()]
    return {
        "price": [{"name": "Imbalance price", "color": svg.INK, "dash": "solid", "step": True,
                   "points": [(r["datetime"], r["imbalanceprice"]) for r in rows]}],
        "imbalance": [{"name": "System imbalance", "bars": True,
                       "points": [(r["datetime"], r["systemimbalance"]) for r in rows]}],
        "at": p and stamp(p[1]["datetime"]), "old": bool(p) and ts(as_of) - ts(p[1]["datetime"]) > CURRENT,
        "zones": zones, "zone_table": table, "forecasts": fc, "months": months(conn, as_of), "now": as_of,
    }


def assets(conn, as_of: str) -> dict:
    week, year = iso(ts(as_of) + timedelta(days=7)), iso(ts(as_of) - timedelta(days=365))
    planned = conn.execute(
        f"SELECT o.*, {LOST} AS lost FROM {elia.table(conn, 'ods202')} o WHERE {LATEST} AND type = 'Planned' AND "
        "outagestatus = 'Active' AND startdatetime > ? AND startdatetime <= ? AND lost >= 100 ORDER BY startdatetime "
        "LIMIT 12", (as_of, as_of, week)).fetchall()
    ranking = conn.execute(
        f"SELECT productionunitname unit, count(*) n, max({LOST}) lost FROM elia_ods202 o WHERE {LATEST} AND type = "
        "'Forced' AND outagestatus = 'Active' AND startdatetime >= ? AND startdatetime <= ? GROUP BY 1 ORDER BY "
        "n DESC, lost DESC LIMIT 10", (as_of, year, as_of)).fetchall()
    events = conn.execute("SELECT * FROM event WHERE visible_from <= ? AND day >= ? AND price IS NOT NULL ORDER BY "
                          "abs(price) DESC LIMIT 10", (as_of, bday(iso(ts(as_of) - timedelta(days=90))))).fetchall()
    drivers = Counter(r[0] or "not explained" for r in conn.execute(
        "SELECT main_driver FROM event WHERE visible_from <= ? AND day >= ?", (as_of, bday(year))))
    changes = [{**json.loads(r["payload"]), "query": r["query"], "published": r["published"]} for r in conn.execute(
        "SELECT payload, query, published FROM fact WHERE kind = 'change' AND visible_from <= ? AND "  # a new BRP is
        "json_extract(payload, '$.mw') IS NOT NULL ORDER BY published DESC LIMIT 10", (as_of,))]  # not a unit
    top = max([r["n"] for r in ranking], default=1)
    return {
        "forced": forced_now(conn, as_of), "planned": [notice(o) for o in planned],
        "ranking": [{**dict(r), "width": round(100 * r["n"] / top)} for r in ranking],
        "events": [{**dict(e), "query": api("ods134", f"datetime=date'{e['at']}' or datetime=date'{e['price_at']}'"),
                    "ask": f"What happened on {e['day']}, and has this happened before?"} for e in events],
        "drivers": [{"name": k, "n": v, "width": round(100 * v / max(drivers.values()))}
                    for k, v in drivers.most_common()],
        "changes": changes, "since": bday(year),
    }


def shares(c: Counter) -> list[dict]:
    return [{"stance": s, "label": STANCES[s], "n": c[s], "width": round(100 * c[s] / sum(c.values()), 1)}
            for s in STANCES if c[s]]


def parties(conn, as_of: str) -> dict:
    quotes = [{**json.loads(r["payload"]), "dossier_id": r["dossier_id"]} for r in conn.execute(
        "SELECT payload, dossier_id FROM fact WHERE kind = 'quote' AND visible_from <= ?", (as_of,))]
    per_party, per_file, total = defaultdict(Counter), defaultdict(Counter), Counter()
    for q in quotes:
        s = q.get("stance") if q.get("stance") in STANCES else "other"
        total[s] += 1
        per_party[q.get("party")][s] += 1
        per_file[q["dossier_id"]][s] += 1
    steps = {r[0]: {"date": r[1], "step": r[2]} for r in conn.execute(
        "SELECT dossier_id, max(json_extract(payload, '$.date')), json_extract(payload, '$.step') FROM fact WHERE "
        "kind = 'step' AND visible_from <= ? GROUP BY 1", (as_of,))}
    files = [{**dict(d), "quotes": sum(per_file[d["id"]].values()), "share": shares(per_file[d["id"]]),
              "step": steps.get(d["id"]), "ask": f"What is the status of {d['title']}, and what comes next?"}
             for d in conn.execute("SELECT * FROM dossier ORDER BY decision DESC")]
    ranked = sorted(((p, c) for p, c in per_party.items() if p), key=lambda x: -sum(x[1].values()))[:12]
    return {
        "total": len(quotes), "stances": shares(total), "files": files,
        "parties": [{"name": p, "n": sum(c.values()), "share": shares(c),
                     "ask": f"I meet {p} on Thursday. What should I know?"} for p, c in ranked],
        "predictions": predictions.RATE,
    }


DATA = {"overview": overview, "market": market, "assets": assets, "parties": parties}


def charts(view: str, d: dict) -> dict:
    if view != "market":
        return {}
    return {"price": svg.chart(d["price"], "EUR/MWh", label="Imbalance price, last 48 hours"),
            "imbalance": svg.chart(d["imbalance"], "MW", 150, label="System imbalance, last 48 hours"),
            "zones": svg.chart(d["zones"], "EUR/MWh", 220, d["now"], "Day-ahead prices, today and tomorrow"),
            "forecasts": svg.chart(d["forecasts"], "MW", 220, label="Elia's forecasts, next 36 hours")}
