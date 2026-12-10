"""Q8 "is anything critical right now?": what is in force at as_of, each line with its proof and the profile rule
that selected it (U6); what is not in force is said with what was read and when (R4). Q9 "what is coming in the next
24 to 36 hours?": the day-ahead prices already published and Elia's forecasts. Written by code."""
from collections import defaultdict
from datetime import timedelta
from itertools import pairwise

from onrecord import db as dbm
from onrecord.answer import Line, Searched, Source
from onrecord.collect import energycharts, meteoalarm, sources
from onrecord.collect.elia import PAGE
from onrecord.facts.alerts import OUTAGE_RATE
from onrecord.facts.events import api, iso, ts
from onrecord.llm import MAX_ITEMS
from onrecord.questions import Candidates, Item, figure
from onrecord.questions import risky as risk
from onrecord.render import day, eur, hm, mw, num, t, when, word
from onrecord.tags import label, profiles

CREDIT, SITE = "EUMETNET – MeteoAlarm", "https://www.meteoalarm.org/"
AUCTION = "13:00"  # Belgian time, the day before delivery (energycharts.published)
RATE_MINUTES, RATE_TOP = 90, 1  # what OUTAGE_RATE measures: a top-1% price within 90 minutes (elia_proof.py alert)


def rule(profile: str | None, key: str):
    """(profile, its rule `key`); with no profile set (unfiltered, U7) the first profile that has such a rule."""
    for name in [profile] if profile else profiles():
        if key in profiles()[name]["rare"]:
            return profiles()[name], profiles()[name]["rare"][key]
    return None, None


def _places(lang: str, countries) -> str:
    return ", ".join(word(lang, f"country_{c}") for c in countries)


def warnings(conn, lang: str, as_of: str, profile: str | None, since: str = "") -> tuple[list[Item], list[Item], int]:
    """(lines in force, the line saying what is not or was not read, warnings kept silent). One line per country
    and level: the count of areas and the most recently issued warning, its title as the national service wrote
    it. No source_name: a feed is current for 10 minutes (their terms), stricter than D7, and the line says so.
    since: only the lines that hold a warning first read after that instant (the hourly report, Q10)."""
    prof, r = rule(profile, "warning")
    if not prof:
        return [], [], 0
    names = {n: c["country"] for n, c in sources().items() if c.get("country") in r["countries"]
             and c["collector"] == "meteoalarm"}
    rows, read, stale = meteoalarm.current(conn, as_of)
    mine = [w for w in rows if w["source"] in names]
    read, stale = ({n: v for n, v in d.items() if n in names} for d in (read, stale))
    order = lambda ns: [c for c in r["countries"] if c in {names[n] for n in ns}]  # noqa: E731
    groups = defaultdict(list)
    for w in mine:
        if meteoalarm.LEVELS.index(w["level"]) >= meteoalarm.LEVELS.index(r["level"]) and w["type"] in r["types"]:
            groups[w["country"], w["level"]].append(w)
    groups = {k: ws for k, ws in groups.items() if any(w["first_seen"] > since for w in ws)}
    level = word(lang, f"level_{r['level']}")
    why = t(lang, "why_warning", profile=label(prof, lang), level=level, countries=", ".join(r["countries"]),
            types=", ".join(r["types"]))[0]
    items, extra = [], []
    for (country, lvl), ws in sorted(groups.items(), key=lambda g: (
            g[0][0] != "BE", -meteoalarm.LEVELS.index(g[0][1]), -len(g[1]), g[0][0])):
        top = max(sorted(ws, key=lambda w: w["area"]), key=lambda w: w["sent"])
        n, cfg = len({w["area"] for w in ws}), sources()[top["source"]]
        since = conn.execute("SELECT min(at) FROM warning_read WHERE source = ?", (top["source"],)).fetchone()[0]
        place = word(lang, f"country_{country}")
        text, allowed = t(lang, "q8_warning" if n > 1 else "q8_warning_one", country=place[:1].upper() + place[1:],
                          level=word(lang, f"level_{lvl}"), n=num(n, lang), title=top["title"],
                          sent=when(top["sent"], lang), until=when(top["expires"], lang),
                          read=hm(read[top["source"]]), since=day(since, lang))
        src = Source(f"{cfg['provider']}, via {CREDIT}", top["url"], top["sent"], top["first_seen"])
        items.append(Item(Line(kind="fact", text=text, source=src, query=cfg["feed"], why=why), allowed, []))
    late = {n: at for n, at in stale.items() if at != "never"}
    parts, at = [], min([*late.values(), *read.values()], default=None)
    if never := stale.keys() - late.keys():
        parts.append(t(lang, "q8_warnings_never", countries=_places(lang, order(never))))
    if late:
        parts.append(t(lang, "q8_warnings_stale", countries=_places(lang, order(late)),
                       since=when(min(late.values()), lang)))
    if read and not items:
        parts.append(t(lang, "q8_no_warning", level=level, countries=_places(lang, order(read)),
                       read=hm(min(read.values())), lower=num(len(mine), lang)))
    if parts:  # one line for the weather, whatever failed
        line = Line(kind="absence", text=" ".join(p[0] for p in parts), source=at and Source(CREDIT, SITE, at, at))
        extra.append(Item(line, [a for p in parts for a in p[1]], []))
    return items, extra, len(mine) - sum(len(ws) for ws in groups.values())


def outages(conn, lang: str, as_of: str, profile: str | None) -> tuple[list[Item], list[Item]]:
    """Forced outages still running at as_of, by the latest version of each notice public then, largest first."""
    prof, limit = rule(profile, "outage_mw")
    if not prof:
        return [], []
    has = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'elia_ods202'").fetchone()
    seen = has and conn.execute("SELECT max(visible_from) FROM elia_ods202 WHERE visible_from <= ?", (as_of,)
                                ).fetchone()[0]
    if not seen:
        text, allowed = t(lang, "q8_outage_unread", source="ods202")
        return [], [Item(Line(kind="absence", text=text), allowed, [], source_name="ods202")]
    rows = conn.execute(
        "SELECT o.*, technicalpmax - coalesce(availablepowerduringoutage, 0) AS lost, (SELECT lastupdated FROM "
        "elia_ods202 WHERE mrid = o.mrid ORDER BY version LIMIT 1) AS notice FROM elia_ods202 o WHERE version = "
        "(SELECT max(version) FROM elia_ods202 WHERE mrid = o.mrid AND visible_from <= ?) AND type = 'Forced' AND "
        "outagestatus = 'Active' AND startdatetime <= ? AND enddatetime > ? AND lost >= ? ORDER BY lost DESC",
        (as_of, as_of, as_of, limit)).fetchall()
    why, rate = t(lang, "why_outage", profile=label(prof, lang), mw=mw(limit, lang))[0], OUTAGE_RATE
    items, units = [], set()
    for o in rows:
        if o["productionunitname"] in units:  # one unit, two notices: the larger loss
            continue
        units.add(o["productionunitname"])
        text, allowed = t(lang, "q8_outage", unit=o["productionunitname"], start=when(o["startdatetime"], lang),
                          mw=mw(o["lost"], lang), end=when(o["enddatetime"], lang), notice=when(o["notice"], lang),
                          minutes=num(RATE_MINUTES, lang), top=num(RATE_TOP, lang), after=num(rate["after"], lang),
                          any=num(rate["any"], lang), n=num(rate["notices"], lang), since=day(rate["since"], lang))
        src = Source("Elia Open Data ods202", f"{PAGE}/ods202/", o["lastupdated"], o["first_seen"])
        query = api("ods202", f'mrid="{o["mrid"]}" and version={o["version"]:g}')
        items.append(Item(Line(kind="fact", text=text, source=src, query=query, why=why), allowed, [],
                          source_name="ods202"))
    if items:
        return items, []
    text, allowed = t(lang, "q8_no_outage", mw=mw(limit, lang), seen=when(seen, lang))
    src = Source("Elia Open Data ods202", f"{PAGE}/ods202/", seen, seen)
    return [], [Item(Line(kind="absence", text=text, source=src), allowed, [], source_name="ods202")]


def spike(conn, lang: str, as_of: str, profile: str | None) -> tuple[list[Item], list[Item]]:
    """The latest spike risk (P1): the prediction line when it is at alert level, else one line saying it is not;
    a score whose 90 minutes are over says nothing about now."""
    from onrecord.facts import alerts

    prof, _ = rule(profile, "price_percentile")
    if not prof:
        return [], []
    s = figure.score(conn, as_of)
    if not s:
        return [], [figure.spike_risk(conn, lang, as_of)]
    if not figure.running(s, as_of):
        text, allowed = t(lang, "q8_spike_old", quarter=when(s["at"], lang))
        return [], [Item(Line(kind="absence", text=text, source=figure.scoreboard(s)), allowed, [],
                         source_name="ods162")]
    m = alerts.model()
    if s["risk"] >= m["cutoff"]:
        it = figure.spike_risk(conn, lang, as_of)
        it.line.why = t(lang, "why_spike", profile=label(prof, lang))[0]
        return [it], []
    text, allowed = t(lang, "q8_no_spike", quarter=when(s["at"], lang), rank=num(figure.rank(m, s["risk"]), lang),
                      alert_from=num(figure.ALERT_FROM, lang))
    return [], [Item(Line(kind="absence", text=text, source=figure.scoreboard(s)), allowed, [], source_name="ods162")]


def critical(conn, u: dict, as_of: str, profile: str | None) -> Candidates:
    lang = u["language"]
    warned, no_warning, silent = warnings(conn, lang, as_of, profile)
    out, no_outage = outages(conn, lang, as_of, profile)
    risky, no_spike = spike(conn, lang, as_of, profile)
    who = profile or "none (unfiltered)"
    if silent:  # U5: silence is logged with its reason
        dbm.log(conn, "silent", f"critical now: kept silent {silent} warnings in force below the rule of profile "
                f"{who}: level or type not followed", as_of=as_of)
    unruled = [name for name, key in (("warnings", "warning"), ("outages", "outage_mw"),
                                      ("spike risk", "price_percentile")) if not rule(profile, key)[0]]
    if unruled:
        dbm.log(conn, "silent", f"critical now: {', '.join(unruled)} not shown: profile {who} has no rule for them")
    groups = [g for g in (risky, out, warned) if g]  # an alert first, then Belgian units, then the weather
    items = [g[0] for g in groups] + [i for g in groups for i in g[1:]]  # the first of each before the rest
    extra = no_warning + no_outage + no_spike
    return Candidates(items, Searched([CREDIT, "Elia Open Data ods202", "spike model scores"], as_of[:10], as_of[:10],
                                      len(items)), extra=extra, ordered=True, limit=max(1, MAX_ITEMS - len(extra)),
                      notice=meteoalarm.DISCLAIMER if warned else None)


def prices(conn, zone: str, lang: str, start: str, end: str, as_of: str) -> Item | None:
    """The day-ahead prices of one zone public at as_of inside the window: range, highest, lowest, and where they
    stop when the next auction is not published yet."""
    energycharts.table(conn)
    rows = conn.execute("SELECT datetime, price, visible_from, first_seen FROM dayahead WHERE zone = ? AND datetime "
                        ">= ? AND datetime < ? AND visible_from <= ? AND price IS NOT NULL ORDER BY datetime",
                        (zone, start, end, as_of)).fetchall()
    if not rows:
        return None
    step = min((ts(b["datetime"]) - ts(a["datetime"]) for a, b in pairwise(rows)), default=timedelta(hours=1))
    last = iso(ts(rows[-1]["datetime"]) + step)  # hourly until 30 Sep 2025, quarter-hourly since
    low, high = min(rows, key=lambda r: r["price"]), max(rows, key=lambda r: r["price"])
    parts = [t(lang, "figure_prices", zone=energycharts.name(zone, lang), start=when(rows[0]["datetime"], lang),
               end=when(last, lang), low=eur(low["price"], lang), high=eur(high["price"], lang),
               peak=when(high["datetime"], lang), trough=when(low["datetime"], lang))]
    if last < end:
        parts.append(t(lang, "figure_prices_later", auction=AUCTION))
    url = f"{energycharts.API}?bzn={energycharts.zones()[zone]}&start={rows[0]['datetime'][:10]}&end={last[:10]}"
    src = Source(energycharts.CREDIT, url, max(r["visible_from"] for r in rows), max(r["first_seen"] for r in rows))
    return Item(Line(kind="fact", text=" ".join(p[0] for p in parts), source=src, query=url),
                [a for p in parts for a in p[1]], [], source_name="energycharts")


def ahead(conn, u: dict, as_of: str, start, end) -> Candidates:
    """Q9, the day view: Belgian day-ahead prices, Elia's forecasts, then the neighbours' prices; three lines, the
    rest in the brief. The spike risk joins only while its 90 minutes run: it says nothing about tomorrow; tomorrow's
    risky hours (P9) come second, after the Belgian prices."""
    lang, lo, hi = u["language"], iso(start), iso(end)
    span = dict(start=when(lo, lang), end=when(hi, lang))
    fc = {ds: figure.forecast(conn, ds, lang, lo, hi, as_of, clock=lambda x: when(x, lang)) for ds in figure.FORECASTS}
    px = {z: prices(conn, z, lang, lo, hi, as_of) for z in energycharts.zones()}
    items = [px[z] for z in ("BE",) if px[z]] + [f for f in fc.values() if f.line.kind == "fact"]
    items += [px[z] for z in energycharts.zones() if z != "BE" and px[z]]
    extra = []
    if not any(px.values()):
        text, allowed = t(lang, "figure_prices_none", **span, auction=AUCTION)
        extra.append(Item(Line(kind="absence", text=text), allowed, []))
    if missing := [word(lang, figure.FORECASTS[ds]) for ds, f in fc.items() if f.line.kind != "fact"]:
        text, allowed = t(lang, "figure_outlook_none", what=", ".join(missing), **span)
        extra.append(Item(Line(kind="absence", text=text), allowed, []))
    if (s := figure.score(conn, as_of)) and figure.running(s, as_of) and ts(lo) - ts(as_of) < timedelta(minutes=15):
        items.append(figure.spike_risk(conn, lang, as_of))
    risky, later = risk.lines(conn, lang, as_of, lo, hi)  # P9: the one forecast of tomorrow's hours that won
    n = 1 if px["BE"] else 0  # right after the Belgian prices it reads
    items = items[:n] + risky + items[n:]
    if items:  # "not decided yet" after the facts, never in place of one
        items += later
    else:
        extra += later
    return Candidates(items, Searched([energycharts.CREDIT, "Elia day-ahead forecasts"], lo[:10], hi[:10], len(items)),
                      extra=extra, ordered=True, limit=max(1, MAX_ITEMS - len(extra)))
