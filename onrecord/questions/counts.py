"""Figures over a past period (Q7), computed by code, each line with the Elia query that returns the same figure:
imbalance price statistics, production units and owners with the most forced outages, MW installed of a technology."""
import re
from collections import Counter
from datetime import date, timedelta
from urllib.parse import urlencode

from onrecord.answer import Line, Searched, Source
from onrecord.collect import elia, sources
from onrecord.facts import parties
from onrecord.facts.events import api, iso, ts
from onrecord.questions import HISTORY_START, Candidates, Item
from onrecord.questions.when import MONTH, _utc, window
from onrecord.render import BRUSSELS, day, eur, hm, mw, num, t, when, word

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


# a forced outage asked by its own words, in the 4 languages (route.py: the model read "was there a forced outage on
# 9 November between 19:00 and 20:30?" as other, "not covered", while ods202 holds Tihange 3: tester 2, 10 Dec 2026)
OUTAGE = re.compile(r"\b(?:forced|unplanned) outages?\b|\bindisponibilités? (?:forcées?|fortuites?)|"
                    r"\b(?:arrêts?|pannes?) (?:forcée?s?|fortuite?s?)\b|\bgedwongen (?:onbeschikbaarhe\w+|uitval)|"
                    r"\bongeplande (?:onbeschikbaarhe\w+|uitval)|\b(?:erzwungene|ungeplante)[rn]? "
                    r"(?:ausfall|ausfälle|nichtverfügbarkeit\w*)", re.I)
MOST = 3


def outages_running(conn, lang: str, start: str, end: str, as_of: str) -> list[Item]:
    """Forced outages running in [start, end), each by its latest notice public then (a dismissed notice is none):
    an outage that began hours or weeks before the window is in it, unlike in a count of outages starting then."""
    rows = [r for r in conn.execute(
        "SELECT productionunitname u, startdatetime s, technicalpmax - coalesce(availablepowerduringoutage, 0) lost, "
        "outagestatus st, visible_from seen, max(version) FROM elia_ods202 WHERE type = 'Forced' AND visible_from <= ? "
        "GROUP BY mrid HAVING startdatetime < ? AND enddatetime > ?", (as_of, end, start)) if r["st"] != "Dismissed"]
    if not rows:
        return [none(lang, "ods202", start, end)]
    rows.sort(key=lambda r: -(r["lost"] or 0))
    parts, allowed = [], []
    for r in rows[:MOST]:
        part, a = t(lang, "count_outage_unit", unit=r["u"], mw=mw(r["lost"] or 0, lang),
                    since=f"{day(r['s'], lang)}, {hm(r['s'])}")
        parts.append(part)
        allowed += a
    same = day(start, lang) == day(end, lang)
    text, a = t(lang, "count_outages_running", start=f"{day(start, lang)}, {hm(start)}",
                end=hm(end) if same else f"{day(end, lang)}, {hm(end)}", total=num(len(rows), lang),
                units=semi(lang).join(parts))
    where = f"type=\"Forced\" and startdatetime < date'{end}' and enddatetime > date'{start}'"
    query = api("ods202", where, "productionunitname, mrid, version, startdatetime, enddatetime, technicalpmax, "
                "availablepowerduringoutage, outagestatus") + "&" + urlencode({"order_by": "mrid, version",
                                                                               "limit": 100})
    return [fact(text, allowed + a, "ods202", query, max(r["seen"] for r in rows))]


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
    lang, metric, q = u["language"], u["metric"], u.get("question") or ""
    what = f"{u.get('first') or ''} {q}"  # "and in 2025?": the price and market of the question it follows
    since = belgian(u.get("period_from"))
    end = min(belgian(u.get("period_to")) or as_of, as_of)
    start = since or iso(ts(end) - YEAR)  # none asked: the year before, written in the line
    spans = periods(q, start, end, as_of)
    if metric == "price_stats" and threshold(what) and len(spans) == 1 and not (since and PERIOD.search(what)):
        spans = years(as_of)  # "how often are prices negative?", "… above 10,000 EUR/MWh?": per year since the record
        # starts (the model read it as the last 7 days)
    if metric == "installed_mw":
        items = installed_mw(conn, lang, u.get("fuel"), since, as_of)
    elif metric == "price_stats" and dayahead(what):
        items = dayahead_stats(conn, lang, zones_named(what), spans, as_of)
    elif metric == "price_stats" and (th := threshold(what)):
        items = [price_count(conn, lang, *th, spans, as_of)]
    elif metric == "price_stats" and len(spans) > 1:
        items = [x for a, b in spans for x in price_stats(conn, lang, a, b, as_of)[:1]]
    elif metric == "price_stats":
        items = price_stats(conn, lang, start, end, as_of)
    elif since and ts(end) - ts(start) <= timedelta(hours=25) and (w := window(q, start)):  # hours of one day
        items = outages_running(conn, lang, *w, as_of)
    else:
        items = outage_ranking(conn, lang, start, end, as_of)
    return Candidates([], Searched([sources()[i.source_name]["title"] for i in items[:1]], spans[0][0][:10],
                                   spans[-1][1][:10], 1), extra=items)

# Counts and comparisons read from the question by code (jury pass, 10 Dec 2026: "above 1,000 EUR/MWh in 2026 vs
# 2025" got the period's average, "BE vs FR day-ahead last week" got "not covered")
ABOVE = (r"above|over|more than|higher than|exceed\w*|at least|au-dessus de|plus de|sup[ée]rieurs? à|d[ée]pass\w*|"
         r"boven|meer dan|hoger dan|über|mehr als|höher als|>=?")
BELOW = (r"below|under|less than|lower than|en dessous de|au-dessous de|sous|moins de|inf[ée]rieurs? à|onder|"
         r"minder dan|lager dan|unter|weniger als|niedriger als|<=?")
THRESHOLD = re.compile(rf"(?:({ABOVE})|({BELOW}))\s*(-?\s?\d[\d., \xa0 ]*\d|-?\d)\s*(?:eur|€)", re.I)
NEGATIVE = re.compile(r"\b(?:negati|négati)", re.I)
DAYAHEAD = re.compile(r"day[- ]?ahead|\bspot\b|\bEPEX\b|\bJ-1\b", re.I)
HOURLY = re.compile(r"\b(?:hours?|heures?|uren|uur|stunden?)\b", re.I)
IMBALANCE = re.compile(r"imbalance|d[ée]s[ée]quilibre|onbalans|ausgleich|quarter|quart|kwartier|viertel", re.I)
VERSUS = re.compile(r"\bvs\.?(?!\w)|\bversus\b|compar|par rapport|vergele|vergleich|tegenover|gegenüber", re.I)
LAST_YEAR = re.compile(r"last year|previous year|year before|l'an(?:née)? (?:dernier|dernière|passée?|précédente)|"
                       r"vorig jaar|vorjahr|letzte[sn]? jahr", re.I)
LAST_WEEK = re.compile(r"last week|previous week|week before|semaine (?:dernière|précédente)|vorige week|"
                       r"letzte[n]? woche|vorwoche", re.I)
LAST_MONTH = re.compile(r"last month|previous month|month before|mois (?:dernier|précédent)|vorige maand|"
                        r"letzte[n]? monat|vormonat", re.I)
THIS_WEEK = re.compile(r"this week|cette semaine|deze week|diese[rn]? woche", re.I)
THIS_MONTH = re.compile(r"this month|ce mois|deze maand|diese[nm]? monat", re.I)
PER_MONTH = re.compile(r"per month|each month|by month|monthly|par mois|chaque mois|mensuel|per maand|elke maand|"
                       r"maandelijks|pro monat|je monat|monatlich", re.I)
PERIOD = re.compile(rf"\b(?:20[12]\d|{MONTH}|weeks?|weekend|months?|years?|days?|today|yesterday|since|semaines?|"
                    r"mois|années?|ans?|jours?|hier|depuis|maand(?:en)?|jaar|jaren|dag(?:en)?|vandaag|gisteren|sinds|"
                    r"woche[n]?|monat(?:e|en)?|jahr(?:e|en)?|tag(?:e|en)?|heute|gestern|seit)\b", re.I)
STATS = re.compile(r"how (?:often|many)|average|\bmean\b|combien|moyen|hoe (?:vaak|veel)|hoeveel|gemiddeld|"
                   r"wie (?:oft|viele)|durchschnitt|\bcount\b|number of|nombre de|aantal|anzahl", re.I)


def dayahead(question: str) -> bool:
    """Day-ahead prices named, or prices counted in hours with no imbalance word ("negative hours in 2025")."""
    return bool(DAYAHEAD.search(question) or HOURLY.search(question) and not IMBALANCE.search(question))


def amount(s: str) -> float:
    """'1,000', '1.000', '1 000', '-1000', '12,5' as written in a question."""
    s = re.sub(r"[\s \xa0]", "", s)
    sign, s = (-1 if s.startswith("-") else 1), s.lstrip("-")
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", s):
        s = re.sub(r"[.,]", "", s)
    elif "," in s and "." in s:
        s = s.replace("," if s.index(",") < s.index(".") else ".", "").replace(",", ".")
    return sign * float(s.replace(",", "."))


def threshold(question: str) -> tuple[str, float] | None:
    """('>', 1000.0) for "above 1,000 EUR/MWh"; ('<', 0) for a question about negative prices."""
    if m := THRESHOLD.search(question):
        return (">" if m[1] else "<"), amount(m[3])
    return ("<", 0.0) if NEGATIVE.search(question) else None


def year_back(x: str) -> str:
    d = ts(x)
    return iso(d.replace(year=d.year - 1, day=min(d.day, 28) if d.month == 2 else d.day))


def periods(question: str, start: str, end: str, as_of: str) -> list[tuple[str, str]]:
    """The periods to count: each year the question names (two or more), each month of the period ("per month"),
    the period and the same one a year before ("compared to last year"), else the period."""
    years = sorted({int(y) for y in re.findall(r"\b(20[12]\d)\b", question)})
    if len(years) >= 2:
        return [(_utc(date(y, 1, 1)), min(_utc(date(y + 1, 1, 1)), as_of)) for y in years]
    if PER_MONTH.search(question):
        out, d = [], ts(start).astimezone(BRUSSELS).date().replace(day=1)
        while _utc(d) < end:
            nxt = (d + timedelta(days=32)).replace(day=1)
            out.append((max(_utc(d), start), min(_utc(nxt), end)))
            d = nxt
        return out
    today = ts(as_of).astimezone(BRUSSELS).date()
    # "this week vs last week": both, Monday to Monday ("BE vs FR last week" is one week, two zones)
    if VERSUS.search(question) and LAST_WEEK.search(question) and THIS_WEEK.search(question):
        monday = today - timedelta(days=today.weekday())
        return [(_utc(monday - timedelta(days=7)), _utc(monday)), (_utc(monday), as_of)]
    if VERSUS.search(question) and LAST_MONTH.search(question) and THIS_MONTH.search(question):
        first = today.replace(day=1)
        return [(_utc((first - timedelta(days=1)).replace(day=1)), _utc(first)), (_utc(first), as_of)]
    if VERSUS.search(question) and LAST_YEAR.search(question):  # the model may read "this year vs last" as both
        return [(year_back(start), year_back(end)), (start, end)] if ts(end) - ts(start) <= YEAR else years(as_of)[-2:]
    return [(start, end)]


def span(lang: str, start: str, last: str) -> str:
    a, b = day(start, lang), day(last, lang)
    return a if a == b else t(lang, "read_period", start=a, end=b)[0]


FEW = 3  # quarter-hours: up to this many, each one is named


def semi(lang: str) -> str:
    return " ; " if lang == "fr" else "; "  # French puts a space before a semicolon


def flag(quality: str, lang: str) -> str:
    """Elia's quality flag of one value, in words; nothing for a validated one."""
    return f", {word(lang, f'count_flag_{quality}')}" if quality in ("NotValidated", "DataIssue") else ""


def price_count(conn, lang: str, op: str, value: float, spans: list[tuple[str, str]], as_of: str) -> Item:
    """Quarter-hours of imbalance price above (or below) a value, per period, from Elia's ods134 as stored."""
    parts, allowed, seen = [], [], []
    for start, end in spans:
        r = conn.execute(f"SELECT sum(imbalanceprice {op} ?) n, sum(imbalanceprice {op} ? AND qualitystatus != "
                         "'Validated') flagged, count(*) all_, min(datetime) first, "
                         "max(datetime) last, max(visible_from) seen FROM elia_ods134 WHERE datetime >= ? AND "
                         "datetime < ? AND visible_from <= ?", (value, value, start, end, as_of)).fetchone()
        if not r["all_"]:
            part, a = t(lang, "count_seg_none", period=span(lang, start, iso(ts(end) - timedelta(seconds=1))))
        else:
            part, a = t(lang, "count_seg", period=span(lang, r["first"], r["last"]), n=num(r["n"], lang),
                        total=num(r["all_"], lang))
            if 0 < r["n"] <= FEW:  # a rare count: when, and at what price
                rows = conn.execute(f"SELECT datetime, imbalanceprice p, qualitystatus q FROM elia_ods134 WHERE "
                                    f"imbalanceprice {op} ? AND datetime >= ? AND datetime < ? AND visible_from <= ? "
                                    "ORDER BY datetime", (value, start, end, as_of)).fetchall()
                at = [f"{when(x['datetime'], lang)}: {eur(x['p'], lang)}" for x in rows]
                said = semi(lang).join(w + flag(x["q"], lang) for w, x in zip(at, rows, strict=True))
                part, a = f"{part} ({said})", a + at
            elif r["flagged"]:  # Elia's own quality flag, said (a flagged value may be wrong)
                more, b = t(lang, "count_flagged", n=num(r["flagged"], lang))
                part, a = f"{part} {more}", a + b
            seen.append(r["seen"])
        parts.append(part)
        allowed += a
    if not seen:
        return none(lang, "ods134", spans[0][0], spans[-1][1])
    text, a = t(lang, "count_threshold", op=word(lang, "count_above" if op == ">" else "count_below"),
                value=eur(value, lang), segments=semi(lang).join(parts))
    where = (f"imbalanceprice {op} {value:g} and datetime >= date'{spans[0][0]}' and datetime < date'{spans[-1][1]}'")
    local = [ts(a).astimezone(BRUSSELS) for a, _ in spans]  # the reply holds each count of the line ("are you sure?")
    group = ["year(datetime)"] if all((d.month, d.day) == (1, 1) for d in local) else \
        ["year(datetime)", "month(datetime)"] if all(d.day == 1 for d in local) else []
    query = api("ods134", where, ", ".join([*group, "count(*) as quarter_hours"])) + "&" + urlencode(
        {"group_by": ", ".join(group), "timezone": "Europe/Brussels", "limit": 100} if group else {"limit": 1})
    return fact(text, allowed + a, "ods134", query, max(seen))


ADJECTIVE = {"BE": "belg", "FR": "french|fran[cç]ais|frans|französisch",
             "NL": "dutch|n[ée]erlandais|nederlands|niederländisch", "DE": "german|allemand|duits|deutsch"}


def zones_named(question: str) -> list[str]:
    """Bidding zones the question names, by code (BE, FR), name or adjective in any language, in the question's
    order; Belgium if none."""
    found = {}
    for z, v in sources()["energycharts"]["zones"].items():
        names = "|".join([re.escape(v[k]) for k in ("en", "fr", "nl", "de")] + [ADJECTIVE[z]])
        if m := re.search(rf"\b{z}\b", question) or re.search(rf"\b(?:{names})", question, re.I):
            found[z] = m.start()
    return sorted(found, key=found.get) or ["BE"]


def dayahead_stats(conn, lang: str, zones: list[str], spans: list[tuple[str, str]], as_of: str) -> list[Item]:
    """Day-ahead prices per zone (energy-charts), per hour: quarter-hour prices since October 2025 are averaged into
    their hour, so hours before and after count alike."""
    from onrecord.collect import energycharts

    out, means = [], {}
    energycharts.table(conn)  # a database collected before the source existed: no row, said as such
    for z in zones:
        parts, allowed, seen = [], [], []
        for start, end in spans:
            rows = conn.execute("SELECT substr(datetime, 1, 13) h, avg(price) p, max(visible_from) seen FROM dayahead "
                                "WHERE zone = ? AND datetime >= ? AND datetime < ? AND visible_from <= ? GROUP BY h "
                                "ORDER BY h", (z, start, end, as_of)).fetchall()
            if not rows:
                part, a = t(lang, "count_seg_none", period=span(lang, start, iso(ts(end) - timedelta(seconds=1))))
            else:
                p = [r["p"] for r in rows]
                hi = max(rows, key=lambda r: r["p"])
                means[z] = sum(p) / len(p)
                period = span(lang, rows[0]["h"] + ":00:00Z", rows[-1]["h"] + ":00:00Z")
                part, a = t(lang, "count_da_seg", period=period,
                            n=num(len(p), lang), mean=eur(means[z], lang), high=eur(hi["p"], lang),
                            high_at=when(hi["h"] + ":00:00Z", lang), low=eur(min(p), lang),
                            neg=num(sum(x < 0 for x in p), lang))
                seen.append(max(r["seen"] for r in rows))
            parts.append(part)
            allowed += a
        if not seen:
            out.append(Item(Line(kind="absence", text=(x := t(lang, "count_none", source=energycharts.CREDIT,
                                                                start=day(spans[0][0], lang),
                                                                end=day(spans[-1][1], lang)))[0]), x[1], [],
                            source_name="energycharts"))
            continue
        text, a = t(lang, "count_da", zone=energycharts.name(z, lang), segments=semi(lang).join(parts))
        url = f"{energycharts.API}?" + urlencode({"bzn": energycharts.zones()[z], "start": spans[0][0][:10],
                                                  "end": spans[-1][1][:10]})
        src = Source(energycharts.CREDIT, url, max(seen), max(seen))
        out.append(Item(Line(kind="fact", text=text, source=src, query=url), allowed + a, [],
                        source_name="energycharts"))
    if len(zones) == 2 and len(spans) == 1 and len(means) == 2:  # "BE vs FR": the gap, by code
        a, b = zones
        text, allowed = t(lang, "count_da_gap", a=energycharts.name(a, lang), b=energycharts.name(b, lang),
                          gap=eur(abs(means[a] - means[b]), lang),
                          more=word(lang, "gap_more" if means[a] >= means[b] else "gap_less"))
        out.append(Item(Line(kind="fact", text=text, source=out[0].line.source, query=out[0].line.query),
                        allowed + out[0].allowed + out[1].allowed, [], source_name="energycharts"))
    return out


def years(as_of: str) -> list[tuple[str, str]]:
    """Each Belgian year from the record's start to now."""
    first = int(HISTORY_START[:4])
    return [(_utc(date(y, 1, 1)), min(_utc(date(y + 1, 1, 1)), as_of)) for y in range(first, int(as_of[:4]) + 1)]


def negative(conn, u: dict, as_of: str, cands: Candidates) -> Candidates:
    """A question about negative prices over a period lists negative prices only, with how often they occur per year.
    When the period had none, the first line says so with its lowest prices (live, 10 Dec 2026: "why were prices
    negative last weekend?" got two positive spikes; the lowest imbalance price was 173.69 EUR/MWh)."""
    lang, q = u["language"], f"{u.get('first') or ''} {u.get('question') or ''}"
    if not u.get("period_from") or not NEGATIVE.search(q) or dayahead(q) or u["type"] == "figure":
        return cands
    start, end = belgian(u["period_from"]), min(belgian(u.get("period_to")) or as_of, as_of)
    per_year = price_count(conn, lang, "<", 0.0, years(as_of), as_of)
    low = conn.execute("SELECT datetime, imbalanceprice p, visible_from seen FROM elia_ods134 WHERE datetime >= ? AND "
                       "datetime < ? AND visible_from <= ? ORDER BY imbalanceprice LIMIT 1",
                       (start, end, as_of)).fetchone()
    da = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'dayahead'").fetchone() and conn.execute(
        "SELECT min(price) FROM dayahead WHERE zone = 'BE' AND datetime >= ? AND datetime < ? AND visible_from <= ?",
        (start, end, as_of)).fetchone()[0]
    if low and low["p"] >= 0 and (da is None or da >= 0):
        period, allowed = t(lang, "from_to", start=day(start, lang), end=day(iso(ts(end) - timedelta(seconds=1)),
                                                                             lang))
        more, a = t(lang, "premise_dayahead", low=eur(da, lang)) if da is not None else ("", [])
        text, b = t(lang, "premise_negative", period=period, low=eur(low["p"], lang),
                    low_at=when(low["datetime"], lang), dayahead=more)
        where = f"datetime >= date'{start}' and datetime < date'{end}'"
        query = api("ods134", where, "min(imbalanceprice) as lowest") + "&limit=1"
        first = fact(text, allowed + a + b, "ods134", query, low["seen"])
        return Candidates([first, per_year], cands.searched, ordered=True)
    if not low:
        return cands
    kept = [i for i in cands.items if any(f["payload"].get("template") == "event" and (f["payload"].get("price") or 0)
                                          < 0 for f in i.facts)]
    lines = [price_count(conn, lang, "<", 0.0, [(start, end)], as_of), *kept[:1], per_year]
    return Candidates(lines, cands.searched, ordered=True, chart=cands.chart if kept and kept[0] is cands.items[0]
                      else None)
