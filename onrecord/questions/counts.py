"""Figures over a past period (Q7), computed by code, each line with the Elia query that returns the same figure:
imbalance price statistics, production units and owners with the most forced outages, MW installed of a technology."""
from collections import Counter
from datetime import date, timedelta
from urllib.parse import urlencode

from onrecord.answer import Line, Searched, Source
from onrecord.collect import elia, sources
from onrecord.facts import parties
from onrecord.facts.events import api, iso, ts
from onrecord.questions import Candidates, Item
from onrecord.questions.when import _utc
from onrecord.render import day, eur, mw, num, t, when

METRICS = ("price_stats", "outage_ranking", "installed_mw")
YEAR = timedelta(days=365)


def fact(text: str, allowed: list[str], ds: str, query: str, seen: str) -> Item:
    src = Source(sources()[ds]["title"], f"{elia.PAGE}/{ds}/", seen, seen)
    return Item(Line(kind="fact", text=text, source=src, query=query), allowed, [], source_name=ds)


def none(lang: str, ds: str, start: str, end: str) -> Item:
    text, allowed = t(lang, "count_none", source=sources()[ds]["title"], start=day(start, lang), end=day(end, lang))
    return Item(Line(kind="absence", text=text), allowed, [], source_name=ds)


def price_stats(conn, lang: str, start: str, end: str, as_of: str, ds: str = "ods134") -> list[Item]:
    """Validated prices; for a day Elia has not validated yet (a day late), its near-real-time feed, named on the line.
    """
    rows = f"FROM elia_{ds} WHERE datetime >= ? AND datetime < ? AND visible_from <= ?"
    r = conn.execute(f"SELECT count(*) n, avg(imbalanceprice) mean, min(imbalanceprice) low, max(datetime) last, "
                     f"sum(imbalanceprice < 0) neg, max(visible_from) seen {rows}", (start, end, as_of)).fetchone()
    if not r["n"]:
        recent = ds == "ods134" and conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'elia_ods162'").fetchone()
        return price_stats(conn, lang, start, end, as_of, "ods162") if recent else [none(lang, "ods134", start, end)]
    high = conn.execute(f"SELECT datetime, imbalanceprice {rows} ORDER BY imbalanceprice DESC LIMIT 1",
                        (start, end, as_of)).fetchone()
    span = dict(start=day(start, lang), end=day(r["last"], lang))  # the last quarter-hour published, not the one asked
    where = f"datetime >= date'{start}' and datetime < date'{end}'"
    text, allowed = t(lang, "count_prices", **span, n=num(r["n"], lang), mean=eur(r["mean"], lang),
                      high=eur(high["imbalanceprice"], lang), high_at=when(high["datetime"], lang),
                      low=eur(r["low"], lang))
    stats = api(ds, where, "count(*) as quarter_hours, avg(imbalanceprice) as average, "
                                 "max(imbalanceprice) as highest, min(imbalanceprice) as lowest") + "&limit=1"
    neg, also = t(lang, "count_negative", **span, neg=num(r["neg"], lang), n=num(r["n"], lang))
    return [fact(text, allowed, ds, stats, r["seen"]),
            fact(neg, also, ds, api(ds, f"imbalanceprice < 0 and {where}", "count(*) as quarter_hours")
                 + "&limit=1", r["seen"])]


def outage_ranking(conn, lang: str, start: str, end: str, as_of: str) -> list[Item]:
    """An outage is one notice series (mrid), whatever its versions: Elia's own count per unit."""
    rows = conn.execute("SELECT productionunitname u, count(DISTINCT mrid) n, max(visible_from) seen FROM elia_ods202 "
                        "WHERE type = 'Forced' AND startdatetime >= ? AND startdatetime < ? AND visible_from <= ? "
                        "GROUP BY u ORDER BY n DESC, u", (start, end, as_of)).fetchall()
    if not rows:
        return [none(lang, "ods202", start, end)]
    names = {parties.slug(n): n for n in parties.seed()}
    owners = Counter()
    for r in rows:
        if o := parties.owner_of_unit(r["u"]):
            owners[names[o]] += r["n"]
    top = ", ".join(f"{r['u']} ({num(r['n'], lang)})" for r in rows[:3])
    by = ", ".join(f"{o} ({num(n, lang)})" for o, n in owners.most_common(2)) or "-"
    text, allowed = t(lang, "count_outages", start=day(start, lang), end=day(iso(ts(end) - timedelta(seconds=1)), lang),
                      total=num(sum(r["n"] for r in rows), lang), units=top, owners=by)
    where = f"type=\"Forced\" and startdatetime >= date'{start}' and startdatetime < date'{end}'"
    query = api("ods202", where, "productionunitname, count(distinct mrid) as outages") + "&" + urlencode(
        {"group_by": "productionunitname", "order_by": "outages desc", "limit": 100})
    return [fact(text, allowed, "ods202", query, max(r["seen"] for r in rows))]


def installed_mw(conn, lang: str, fuel: str | None, since: str | None, as_of: str) -> list[Item]:
    """The latest unit register public then, and the units of it not on the register at `since` (a year before)."""
    def register(at: str) -> str | None:
        return conn.execute("SELECT max(date) FROM elia_ods179 WHERE date <= ? AND visible_from <= ?", (at, as_of)
                            ).fetchone()[0]

    def units(d: str) -> dict:
        return {r[0]: r[1] for r in conn.execute("SELECT technicalunit, technicalpmax FROM elia_ods179 WHERE date = ? "
                                                 "AND fueltypepublication = ?", (d, fuel))}
    d = fuel and register(as_of)
    now = units(d) if d else {}
    if not now:
        return [none(lang, "ods179", since or iso(ts(as_of) - YEAR), as_of)]
    d0 = register(since or iso(ts(d) - YEAR)) or conn.execute("SELECT min(date) FROM elia_ods179").fetchone()[0]
    new = {u: p for u, p in now.items() if u not in units(d0)}
    big = max(now, key=now.get)
    text, allowed = t(lang, "count_installed", fuel=fuel, date=day(d, lang), units=num(len(now), lang),
                      mw=mw(sum(now.values()), lang), largest=big, largest_mw=mw(now[big], lang),
                      new=num(len(new), lang), new_mw=mw(sum(new.values()), lang), date0=day(d0, lang),
                      names="".join(f"{', ' * bool(i)}{u} ({mw(p, lang)})" for i, (u, p) in enumerate(
                          sorted(new.items(), key=lambda x: -x[1])[:3])) + ", …" * (len(new) > 3) or "-")
    query = api("ods179", f"fueltypepublication=\"{fuel}\" and date = date'{d}'",
                "count(*) as units, sum(technicalpmax) as mw") + "&limit=1"
    return [fact(text, allowed, "ods179", query, d)]


def belgian(x: str | None) -> str | None:
    """A bound on a UTC day's edge is a calendar day the model read in UTC ("November 2026" as 1 Nov 00:00Z to 30 Nov
    23:59:59Z, 9 Dec 2026): the Belgian day's edge, as the month or year is counted in Belgium."""
    if x and x.endswith(("T00:00:00Z", "T23:59:59Z")):
        return _utc(date.fromisoformat(x[:10]) + timedelta(days=x.endswith("59Z")))
    return x


def search(conn, u: dict, as_of: str) -> Candidates:
    lang, metric = u["language"], u["metric"]
    since = belgian(u.get("period_from"))
    end = min(belgian(u.get("period_to")) or as_of, as_of)
    start = since or iso(ts(end) - YEAR)  # none asked: the year before, written in the line
    items = installed_mw(conn, lang, u.get("fuel"), since, as_of) if metric == "installed_mw" else \
        (price_stats if metric == "price_stats" else outage_ranking)(conn, lang, start, end, as_of)
    return Candidates([], Searched([sources()[i.source_name]["title"] for i in items[:1]], start[:10], end[:10], 1),
                      extra=items)
