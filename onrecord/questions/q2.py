"""Q2: "Prices spiked on Tuesday evening. What happened, and has this happened before?" (both directions)."""
import json
import re
from datetime import UTC, datetime, timedelta

from onrecord import db as dbm
from onrecord.answer import Line, Searched, Source
from onrecord.collect import energycharts, sources
from onrecord.facts.events import SOLAR_SWITCH, api
from onrecord.questions import Candidates, Item, counts, item
from onrecord.render import BRUSSELS, day, eur, hm, local, mw, num, t, when, word
from onrecord.render.chart import event_chart

START = "2024-05-22"
EVENT = "json_extract(payload, '$.template') = 'event'"
LEVEL = {"top1": 0, "bottom1": 0, "top5": 1}


def shift(iso: str, hours: float) -> str:
    return (datetime.fromisoformat(iso.replace("Z", "+00:00")) + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


HIGH = re.compile(r"\b(?:high|higher|spike|spiked|peak|élevé|élevés|hauts?|pic|flamb|hoog|hoge|piek|hoch|hohe|spitze)",
                  re.I)
LOW = re.compile(r"\b(?:low|lower|negative|négati|bas|laag|lage|negatie|niedrig|negativ)", re.I)


PARTS = {"evening": (re.compile(r"evening|tonight|soir|avond|abend", re.I), 18, 24),  # first: "tonight" is not night
         "afternoon": (re.compile(r"afternoon|apr[eè]s-midi|middag|nachmittag", re.I), 12, 18),
         "morning": (re.compile(r"morning|matin|ochtend|vormittag|morgen", re.I), 6, 12),
         "night": (re.compile(r"night|nuit|nacht", re.I), 0, 6)}
CLOCK = re.compile(r"\b([01]?\d|2[0-3])(?:[:hu]([0-5]\d)\b|\s?h\b)|\b(1[0-2]|0?[1-9])\s?(am|pm)\b", re.I)


def part_of_day(q: str) -> tuple[str, int, int] | None:
    """The part of the day a question names, in Belgian minutes from midnight: "at 19:30" is 19:00 to 20:00."""
    if m := CLOCK.search(q):
        h = int(m[1]) if m[1] else int(m[3]) % 12 + 12 * (m[4].lower() == "pm")
        at = h * 60 + int(m[2] or 0)
        return "at", at - 60, at + 60
    return next(((k, a * 60, b * 60) for k, (rx, a, b) in PARTS.items() if rx.search(q)), None)


def minutes(iso: str) -> int:
    x = local(iso)
    return x.hour * 60 + x.minute


def fits(c: dict, part: tuple[str, int, int]) -> bool:
    k, lo, hi = part
    return lo <= minutes(c["price_at"]) < hi or k == "at" and minutes(c["span"][0]) <= lo + 60 <= minutes(c["span"][1])


def direction(u: dict) -> int:
    """"Why were prices high?": the highest first, not a -1,000 EUR/MWh one (abs); "negative prices": the lowest."""
    q = u.get("question") or ""
    return 1 if HIGH.search(q) and not LOW.search(q) else -1 if LOW.search(q) and not HIGH.search(q) else 0


def rank(u: dict):
    """A direction asked orders by price alone: a surplus day's -450 EUR/MWh has no price level, yet "why negative?"
    asks for it, not the day's top-1% spike. No direction: the rarest level, then the largest price."""
    d = direction(u)
    return lambda f: -d * f["payload"]["price"] if d else (LEVEL.get(f["payload"]["level"], 2),
                                                           -abs(f["payload"]["price"]))


def search(conn, u: dict, as_of: str, profile: str | None) -> Candidates:
    lang = u["language"]
    hi = min(u.get("period_to") or as_of, as_of)
    lo = u.get("period_from") or shift(hi, -24 * 7)
    pad = 2 if shift(lo, 12) > hi else 0  # "Tuesday evening" may end before the price peaks; a day (to 23:59:59) not
    cards = dbm.visible(conn, as_of, f"{EVENT} AND json_extract(payload, '$.price_at') >= ? AND "
                        "json_extract(payload, '$.price_at') < ?",  # 00:00 is the next day's first quarter
                        (shift(lo, -pad), shift(hi, pad)))
    day_of = []  # one day asked: every extreme episode of it, the part of the day named picks among them
    if hi <= shift(lo, 25) and cards:
        day_of = cards + dbm.visible(conn, as_of, "id IN (SELECT value FROM json_each(?))", (json.dumps(
            [e for f in cards for e in f["payload"]["episodes"]]),))
    part = day_of and part_of_day(u.get("question") or "")
    missed = part and not [f for f in day_of if fits(f["payload"], part)]
    if part and not missed:
        cards = [f for f in day_of if fits(f["payload"], part)]
    cards.sort(key=rank(u))
    rows = conn.execute("SELECT count(*) FROM elia_ods134 WHERE datetime BETWEEN ? AND ? AND visible_from <= ?",
                        (lo, hi, as_of)).fetchone()[0]
    solar = "ods209" if hi >= SOLAR_SWITCH else "ods032"
    searched = Searched([sources()[x]["title"] for x in ("ods134", "ods202", "ods031", "ods001", solar)], lo[:10],
                        hi[:10], rows)  # the reader sees the dataset's title, not its id
    if not cards and not rows and not shift(as_of, -48) <= lo < hi:  # an older period with no rows: a gap, said
        return Candidates([], searched)  # with where we looked
    if not cards:  # "what happened on the balancing market yesterday?": no rare price or shortfall, the day's prices
        start, end = day(lo, lang), day(shift(hi, -1 / 3600), lang)  # to 00:00 is the day before's last quarter
        period, more = t(lang, "on_day", day=start) if start == end else t(lang, "from_to", start=start, end=end)
        text, allowed = t(lang, "q2_no_event" if rows else "q2_not_validated", period=period)  # no rows: no events
        stats = counts.price_stats(conn, lang, lo, hi, as_of)  # were looked for, none is claimed
        return Candidates([Item(Line(kind="absence", text=text), allowed + more, []), *stats], searched, ordered=True)
    c, items, named = cards[0]["payload"], [], set()
    dated = len({f["payload"]["day"] for f in cards}) > 1  # events of several days: each says its day
    if missed:
        text, allowed = t(lang, "q2_no_part", part=word(lang, f"part_{part[0]}"),
                          span=f"{part[1] // 60:02d}:00–{part[2] // 60:02d}:00")
        items.append(Item(Line(kind="absence", text=text), allowed, []))
    for n, f in enumerate(cards):  # each event after the units that tripped before it, a unit named once
        units = [x for x in sorted(f["payload"]["units"], key=lambda x: -x["lost_mw"]) if x["fact_id"] not in named]
        named |= {x["fact_id"] for x in units}
        items += [outage(conn, x, as_of, lang) for x in units] + [event(f, lang, dated)]
        if n == 0:  # a record price before the shortfall precedents (the day's card only); then the day's others
            h = dbm.visible(conn, as_of, "id = ?", (c["history_fact_id"],))[0]
            prec = [precedents(dbm.visible(conn, as_of, "id = ?", (c["precedents_fact_id"],))[0], lang)
                    ] if c.get("precedents_fact_id") else []
            told = [history(h, lang)] if day_of or h["payload"]["record"] else []  # a week: its days, a record
            items += told + prec if h["payload"]["record"] else prec + told
            items.append(others([x for x in day_of if x["id"] not in {y["id"] for y in cards}], lang))
    items = [i for i in items if i]
    return Candidates(items, searched, chart=chart(conn, c, as_of, lang), sure=items,
                      reading=dayahead(conn, c, as_of, lang), ordered=True,  # a week:
                      extra=[x for x in [press(conn, c, as_of, lang)] if x])  # the largest first, not the model's
    # pick (it left out the 14,400 EUR/MWh shortfall of "why were prices high last week?")


def press(conn, c: dict, as_of: str, lang: str) -> Item | None:
    """Q12: press that names one of the event's units, from its start to the end of the second Belgian day after it.
    Chosen by code, a story counted once with every outlet that carried it; no match, no line."""
    if not c["units"]:
        return None
    start = min([u["start"] for u in c["units"]] + [c["at"]])
    end = (datetime.fromisoformat(c["day"]).replace(tzinfo=BRUSSELS) + timedelta(days=3)).astimezone(UTC)
    unit = re.compile("|".join(r"\b" + r"\s*".join(map(re.escape, u["unit"].split())) + r"\b" for u in c["units"]),
                      re.I)  # 'TIHANGE 3' is 'Tihange 3' or 'Tihange3' in a headline, never 'Tihange 1'
    hits = [f for f in dbm.visible(conn, as_of, "kind = 'news' AND published >= ? AND published < ?",
                                   (start, end.strftime("%Y-%m-%dT%H:%M:%SZ")))
            if unit.search(f"{f['payload']['title']} {f['payload'].get('english', '')}")]
    if not hits:
        return None
    stories = sorted({f["payload"]["story"] for f in hits})
    outlets = conn.execute(f"SELECT count(DISTINCT source_title) FROM fact WHERE kind = 'news' AND visible_from <= ? "
                           f"AND json_extract(payload, '$.story') IN ({','.join('?' * len(stories))})",
                           (as_of, *stories)).fetchone()[0]
    first = min(hits, key=lambda f: f["published"])
    text, allowed = t(lang, "q12_press", stories=num(len(stories), lang), outlets=num(outlets, lang),
                      story=word(lang, "q12_story" if len(stories) == 1 else "q12_stories"),
                      outlet=word(lang, "q12_outlet" if outlets == 1 else "q12_outlets"),
                      title=first["payload"]["title"], source=first["source_title"], day=day(first["published"], lang))
    return item(first, text, allowed, facts=[first])


def outage(conn, unit: dict, as_of: str, lang: str) -> Item | None:
    facts = dbm.visible(conn, as_of, "id = ?", (unit["fact_id"],))
    if not facts:
        return None
    text, allowed = t(lang, "q2_outage", unit=unit["unit"], time=when(unit["start"], lang),
                      mw=mw(unit["lost_mw"], lang), notice=hm(unit["notice"]))
    return item(facts[0], text, allowed, source_name="ods202")


def driver(name: str | None, lang: str) -> str:
    return word(lang, f"d_{name}" if name else "d_none")


def event(f: dict, lang: str, dated: bool = False) -> Item:
    """dated: among events of several days, each says its day."""
    c = f["payload"]
    common = dict(si=mw(abs(c["imbalance"]), lang), t=hm(c["at"]), price=eur(c["price"], lang), pt=hm(c["price_at"]))
    if c["covered"]:
        sign = {k: word(lang, "na") if v is None else mw(v, lang, signed=True) for k, v in c["drivers"].items()}
        text, allowed = t(lang, "q2_event", direction=word(lang, c["direction"]), **common,
                          since=day(c["deeper_since"] or START, lang), **sign,
                          unexplained=mw(abs(c["unexplained"]), lang), main=driver(c["main_driver"], lang))
    else:
        text, allowed = t(lang, "q2_not_covered", **common)
    flags = {k: v for k, v in ((common["price"], c["price_quality"]), (common["si"], c["quality"]))
             if v not in ("Validated", None)}  # Elia's quality status in plain words (spec §5.4 "Data quality")
    if flags:  # one status for both values, or each value with its own
        same = len(set(flags.values())) == 1 and (len(flags) == 2 or c["at"] == c["price_at"])
        notes = [t(lang, "q1_dated", day=k, text=word(lang, f"flag_{v}"))[0] for k, v in flags.items()]  # "x: y"
        text += f" ({word(lang, f'flag_{next(iter(flags.values()))}') if same else '; '.join(notes)})"
    if dated:
        text, more = t(lang, "q1_dated", day=day(c["at"], lang), text=text)
        allowed += more
    return item(f, text, allowed, source_name="ods134")


def precedents(f: dict, lang: str) -> Item:
    c = f["payload"]
    threshold = mw(.8 * abs(c["imbalance"]), lang)
    if not c["precedents"]:
        text, allowed = t(lang, "q2_no_precedent", threshold=threshold, direction=word(lang, c["direction"]),
                          start=day(START, lang))
        return item(f, text, allowed, source_name="ods134")
    days, allowed = [], []
    for p in sorted(c["precedents"], key=lambda p: not p["same_cause"]):  # same cause first
        s, a = t(lang, "q2_precedent", day=day(p["day"], lang), si=mw(abs(p["imbalance"]), lang),
                 price=eur(p["price"], lang), main=driver(p["main_driver"], lang),
                 cause=word(lang, "same_cause" if p["same_cause"] else "different_cause"))
        days.append(s)
        allowed += a
    text, a = t(lang, "q2_precedents", threshold=threshold, direction=word(lang, c["direction"]), days="; ".join(days))
    return item(f, text, allowed + a, source_name="ods134")


def history(f: dict, lang: str) -> Item:
    """"Has this happened before?" on price, whatever the cause: the record, or how often since the start of the
    record, before that day. Values Elia flags DataIssue are never counted, and the line says so."""
    h, start = f["payload"], day(f["payload"]["start"], lang)
    price, extreme = eur(h["price"], lang), word(lang, "q2_highest" if h["sgn"] < 0 else "q2_lowest")
    if h["record"]:
        times, allowed = ("", []) if h["ratio"] is None else t(lang, "q2_times", ratio=num(h["ratio"], lang, 1))
        prev = dict(prev=eur(h["prev"]["price"], lang), prev_at=when(h["prev"]["at"], lang))
        text, more = t(lang, "q2_record_flagged" if h["flagged"] else "q2_record", price=price, extreme=extreme,
                       start=start, times=times, **prev)
        return item(f, text, allowed + more, source_name="ods134")
    more_less = word(lang, "q2_above" if h["sgn"] < 0 else "q2_below")
    if h["count"]:
        text, allowed = t(lang, "q2_history", start=start, n=num(h["count"], lang), price=price, more=more_less,
                          days=", ".join(day(d, lang) for d in h["days"]))
    else:
        text, allowed = t(lang, "q2_history_none", start=start, price=price, more=more_less)
    if h["left_out"]:
        note, more = t(lang, "q2_left_out", n=num(h["left_out"], lang))
        text, allowed = text + note, allowed + more
    return item(f, text, allowed, source_name="ods134")


def others(fs: list[dict], lang: str) -> Item | None:
    """The day's other extreme episodes, named in one line with the query that returns each price."""
    if not fs:
        return None
    fs = sorted(fs, key=lambda f: f["payload"]["price_at"])
    text, allowed = t(lang, "q2_others", items=", ".join(
        t(lang, "q2_at", price=eur(f["payload"]["price"], lang), t=hm(f["payload"]["price_at"]))[0]
        + (f" ({word(lang, 'flag_DataIssue')})" if f["payload"]["price_quality"] == "DataIssue" else "") for f in fs))
    allowed += [x for f in fs for x in (eur(f["payload"]["price"], lang), hm(f["payload"]["price_at"]))]
    it = item(fs[0], text, allowed, source_name="ods134", facts=fs)
    it.line.query = api("ods134", " or ".join(f"datetime=date'{f['payload']['price_at']}'" for f in fs),
                        "datetime,imbalanceprice,qualitystatus")
    return it


def dayahead(conn, c: dict, as_of: str, lang: str) -> Item | None:
    """Belgian and neighbouring day-ahead prices as context, marked "reading" (spec Q2)."""
    rows = energycharts.at(conn, c["price_at"], as_of)
    if not rows:
        return None
    text, allowed = t(lang, "q2_dayahead", prices=", ".join(f"{z} {eur(r['price'], lang)}" for z, r in rows.items()))
    first = min(rows.values(), key=lambda r: r["visible_from"])
    src = Source(energycharts.CREDIT, f"{energycharts.API}?bzn=BE&start={c['day']}&end={c['day']}",
                 first["visible_from"], first["first_seen"])
    return Item(Line(kind="reading", text=text, source=src, query=src.url), allowed, [], "energycharts")


def chart(conn, c: dict, as_of: str, lang: str) -> dict:
    """F8: the day around the event, values straight from ods134."""
    rows = conn.execute("SELECT datetime AS time, imbalanceprice AS price, systemimbalance AS imbalance, "
                        "qualitystatus AS flag FROM elia_ods134 WHERE datetime BETWEEN ? AND ? AND visible_from <= ? "
                        "ORDER BY datetime",
                        (shift(c["at"], -6), shift(c["at"], 6), as_of)).fetchall()
    drivers = c["covered"] and {"title": t(lang, "q2_drivers_chart", direction=word(lang, c["direction"]),
                                           t=hm(c["at"]))[0],
                                "values": {**{driver(k, lang): v for k, v in c["drivers"].items() if v is not None},
                                           word(lang, "unexplained"): c["unexplained"]}}
    return event_chart([dict(r) for r in rows], lang, t(lang, "q2_chart", day=day(c["day"], lang))[0],
                       units=c["units"], drivers=drivers or None)
