"""Balancing capacity prices (Q7, D18): Elia's daily aFRR and mFRR capacity auctions, computed by code from the awarded
bids, each line with the Elia query that returns the same figure. Batteries beside the price: a reading, never a cause.
"""
import re
from datetime import timedelta
from urllib.parse import urlencode

from onrecord.answer import Line, Searched, Source
from onrecord.collect import elia, sources
from onrecord.facts.events import api, iso, ts
from onrecord.questions import Candidates, Item
from onrecord.questions.counts import belgian
from onrecord.questions.when import _utc
from onrecord.render import day, local, mw, num, t, word

CAPACITY = re.compile(r"\b[am]frr\b|\bfrr\b|balancing capacit|reserve capacit|capacit[ée]s? d'[ée]quilibrage|"
                      r"capacit[ée]s? de r[ée]serve|regelvermogen|reservecapaciteit|regelleistung|regelreserve", re.I)
PRICED = re.compile(r"pri[cxj]|preis|cost|co[uû]t|kost|auction|ench[eè]r|veiling|auktion|ausschreibung|tarif|"
                    r"\beur\b|€|\bpa(?:y|id)\b|pay[ée]|betaal|bezahl|expensive|\bcher\b|\bduur\b|teuer|\bbids?\b|bod\b|gebot|"
                    r"\boffres?\b|how much|combien|hoeveel|wie viel|\bmw\b|volume|procur|contract|achet|aankoop|beschaff",
                    re.I)  # a price, or the volume bought ("how much aFRR does Elia procure", tester 1, 10 Dec)
RULES = re.compile(r"r[eè]gle|rule|\bregels?\b|regeling|consult|d[ée]cision|beslissing|entscheid|T&C|\bterms\b|modalit|requirement|"
                   r"exigence|vereiste|anforderung|react|r[ée]agi|reageer|reagier|position|propos|voorstel|vorschlag|"
                   r"changed|chang[ée]|gewijzigd|ge[äa]ndert", re.I)  # rules and reactions, not prices (tester 3, 10 Dec)
ENERGY = re.compile(r"energ|activat|activé|geactiveerd|aktiviert|imbalance|d[ée]s[ée]quilibre|onbalans", re.I)
BATTERIES = re.compile(r"batter|storage|stockage|opslag|speicher", re.I)
PRODUCTS = {"aFRR": ("ods207", "afrrawardedvolumemw", "price"),
            "mFRR": ("ods206", "mfrrstdawardedvolume", "mfrrstdcapbidprice")}
BEFORE = 4  # the comparison: the four periods of the same length before the one asked
DAYS = 7  # none asked: the week up to now


def asked(question: str) -> bool:
    """A question on the price of balancing capacity, not of the energy activated or of imbalance."""
    return bool(CAPACITY.search(question) and PRICED.search(question) and not ENERGY.search(question)
                and not RULES.search(question))


def per_mw(x: float, lang: str) -> str:
    return f"{num(x, lang, 2)} EUR/MW/h"


def fact(text: str, allowed: list[str], ds: str, query: str, seen: str, kind: str = "fact") -> Item:
    src = Source(sources()[ds]["title"], f"{elia.PAGE}/{ds}/", seen, seen)
    return Item(Line(kind=kind, text=text, source=src, query=query), allowed, [], source_name=ds)


def stats(conn, ds: str, start: str, end: str, as_of: str) -> dict:
    """Per direction: MW awarded per 4-hour block, volume-weighted price, highest bid awarded, auctions, first and
    last delivery day, last seen."""
    return {r["d"]: dict(r) for r in conn.execute(
        f"SELECT regulationdirection d, sum(mw) / count(*) mw, sum(eur) / sum(mw) avg, max(pmax) high, "
        f"count(DISTINCT datetime) n, min(datetime) lo, max(datetime) hi, max(visible_from) seen FROM "
        f"{elia.table(conn, ds)} WHERE datetime >= ? AND "
        "datetime < ? AND visible_from <= ? GROUP BY d ORDER BY d DESC", (start, end, as_of))}


def query(product: str, where: str, select: str, **more) -> str:
    ds, vol, price = PRODUCTS[product]
    select = select.format(vol=vol, price=price)
    return api(ds, f"{vol} > 0 and {where}", select) + ("&" + urlencode(more) if more else "")


def span(start: str, end: str) -> str:
    return f"deliverydate >= date'{start}' and deliverydate < date'{end}'"


def pairs(s: dict, lang: str, key: str = "avg") -> str:
    return ", ".join(f"{word(lang, 'cap_' + d.lower())} {per_mw(r[key], lang)}" for d, r in s.items())


def lines(conn, product: str, lang: str, start: str, end: str, as_of: str, before: bool) -> list[Item]:
    ds = PRODUCTS[product][0]
    tbl, last = elia.table(conn, ds), lambda x: day(iso(ts(x) - timedelta(seconds=1)), lang)
    latest = conn.execute(f"SELECT max(datetime) FROM {tbl} WHERE datetime >= ? AND datetime < ? AND visible_from <= ?",
                          (start, end, as_of)).fetchone()[0]
    if not latest:
        first = conn.execute(f"SELECT min(datetime) FROM {tbl}").fetchone()[0]
        text, allowed = t(lang, "cap_none", product=product, start=day(start, lang), end=last(end),
                          first=day(first, lang) if first else "-")
        return [Item(Line(kind="absence", text=text), allowed, [], source_name=ds)]
    s = stats(conn, ds, latest, iso(ts(latest) + timedelta(seconds=1)), as_of)
    tender = conn.execute(f"SELECT tenderdate FROM {tbl} WHERE datetime = ?", (latest,)).fetchone()[0][:10]
    dirs = "; ".join(t(lang, "cap_dir", dir=word(lang, "cap_" + d.lower()), mw=mw(r["mw"], lang),
                       avg=per_mw(r["avg"], lang), high=per_mw(r["high"], lang))[0] for d, r in s.items())
    text, allowed = t(lang, "cap_latest", product=product, tender=day(tender, lang), delivery=day(latest, lang),
                      dirs=dirs)
    select = "regulationdirection, sum({vol})/6 as mw_per_block, sum({vol}*{price})/sum({vol}) as average_price, " \
             "max({price}) as highest_price"
    out = [fact(text, allowed, ds, query(product, f"deliverydate = date'{latest}'", select,
                                         group_by="regulationdirection"), max(r["seen"] for r in s.values()))]
    now = stats(conn, ds, start, end, as_of)
    top = conn.execute(f"SELECT datetime, capacitybiddeliveryperiod b, regulationdirection d, pmax, visible_from FROM "
                       f"{tbl} WHERE datetime >= ? AND datetime < ? AND visible_from <= ? ORDER BY pmax DESC, datetime "
                       "LIMIT 1", (start, end, as_of)).fetchone()
    text, allowed = t(lang, "cap_period", product=product, start=day(min(r["lo"] for r in now.values()), lang),
                      end=day(latest, lang),
                      n=num(max(r["n"] for r in now.values()), lang), now=pairs(now, lang),
                      high=per_mw(top["pmax"], lang), dir=word(lang, "cap_" + top["d"].lower()), block=top["b"],
                      delivery=day(top["datetime"], lang))
    period = select.replace("sum({vol})/6 as mw_per_block, ", "")
    out.append(fact(text, allowed, ds, query(product, span(start, iso(ts(latest) + timedelta(hours=1))), period,
                                             group_by="regulationdirection"),
                    max(r["seen"] for r in now.values())))
    first = conn.execute(f"SELECT min(datetime) FROM {tbl}").fetchone()[0]
    start0 = max(iso(ts(start) - BEFORE * (ts(end) - ts(start))), first)
    then = before and start0 < start and stats(conn, ds, start0, start, as_of)
    if not then:
        return out
    text, allowed = t(lang, "cap_before", start0=day(min(r["lo"] for r in then.values()), lang),
                      end0=day(max(r["hi"] for r in then.values()), lang), n=num(
        max(r["n"] for r in then.values()), lang), before=pairs(then, lang))
    out.append(fact(text, allowed, ds, query(product, span(start0, start), "regulationdirection, sum({vol}*{price})/"
                                             "sum({vol}) as average_price", group_by="regulationdirection"),
                    max(r["seen"] for r in then.values())))
    return out


def batteries(conn, lang: str, as_of: str) -> Item:
    """Elia's register of storage MW at the end of the first and last full month of aFRR auctions, beside that month's
    average aFRR price: two series side by side, labelled as a correlation at most (never a cause)."""
    belgian_month = "substr(datetime(datetime, '+2 hours'), 1, 7)"  # a Belgian midnight in UTC, moved into its day
    full = conn.execute(f"SELECT {belgian_month} m, min(datetime) lo, count(DISTINCT datetime) n FROM "
                        f"{elia.table(conn, 'ods207')} WHERE visible_from <= ? GROUP BY m HAVING n >= 28 ORDER BY m",
                        (as_of,)).fetchall()
    ends = []
    for r in full[:1] + full[-1:] if len(full) > 1 else []:
        hi = iso(ts(r["lo"]) + timedelta(days=r["n"]))
        reg = conn.execute("SELECT max(date) FROM elia_ods179 WHERE date < ? AND visible_from <= ?", (hi, as_of)
                           ).fetchone()[0]
        total = reg and conn.execute("SELECT sum(technicalpmax) FROM elia_ods179 WHERE date = ? AND "
                                     "fueltypepublication = 'Energy Storage'", (reg,)).fetchone()[0]
        if total:
            ends.append((r["lo"], reg, total, stats(conn, "ods207", r["lo"], hi, as_of)))
    if len(ends) < 2:
        text, allowed = t(lang, "cap_batteries_none")
        return Item(Line(kind="absence", text=text), allowed, [], source_name="ods207")
    (lo0, d0, mw0, p0), (lo1, d1, mw1, p1) = ends
    text, allowed = t(lang, "cap_batteries", register=sources()["ods179"]["title"], mw0=mw(mw0, lang),
                      d0=day(d0, lang), mw1=mw(mw1, lang), d1=day(d1, lang), m0=month(lo0, lang), m1=month(lo1, lang),
                      p0=pairs(p0, lang), p1=pairs(p1, lang))
    q = api("ods179", f"fueltypepublication=\"Energy Storage\" and date = date'{d1}'",
            "count(*) as units, sum(technicalpmax) as mw") + "&limit=1"
    return fact(text, allowed, "ods179", q, d1, kind="reading")


def midnight(x: str, days: int = 0) -> str:
    """The Belgian midnight starting x's Belgian day, `days` later, in UTC."""
    return _utc(local(x).date() + timedelta(days=days))


def month(x: str, lang: str) -> str:
    """'December 2026': the Belgian month of the first auction delivered in it."""
    return day(x, lang).split(" ", 1)[1]


def search(conn, u: dict, as_of: str) -> Candidates:
    lang, question = u["language"], u.get("question") or ""
    asked_to = min(belgian(u.get("period_to")) or as_of, as_of)
    # whole delivery days; up to now, the auction already held for tomorrow too
    end = midnight(iso(ts(asked_to) - timedelta(seconds=1)), 1 + (asked_to == as_of))
    start = midnight(belgian(u.get("period_from")) or iso(ts(end) - timedelta(days=DAYS + 1)))
    named = [p for p in PRODUCTS if re.search(rf"\b{p}\b", question, re.I)] or (
        ["aFRR"] if BATTERIES.search(question) else list(PRODUCTS))
    items = [i for p in named for i in lines(conn, p, lang, start, end, as_of, len(named) == 1)]
    if BATTERIES.search(question):
        items.append(batteries(conn, lang, as_of))
    return Candidates([], Searched([sources()[PRODUCTS[p][0]]["title"] for p in named], start[:10], end[:10],
                                   len(named)), extra=items)
