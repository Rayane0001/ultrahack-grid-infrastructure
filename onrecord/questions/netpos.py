"""Belgium's day-ahead net position (Q7, D18): imports and exports from Elia's ods023, computed by code, each line with
the Elia query that returns the same figure. Day-ahead nominations, not physical flows: the lines say so."""
import re
from datetime import timedelta
from urllib.parse import urlencode

from onrecord.answer import Line, Searched
from onrecord.collect import elia, sources
from onrecord.facts.events import api, iso, ts
from onrecord.questions import Candidates, Item
from onrecord.questions.counts import belgian, fact
from onrecord.render import day, mw, num, t, when, word

DS = "ods023"
NET = re.compile(r"net ?position|\bimport(?:s|ed|ing|er|ateur|ations?)?\b|\bexport(?:s|ed|ing|er|ateur|ations?)?\b|"
                 r"\bimport[eé]|\bexport[eé]|position nette|netto ?positie|\binvoer|\buitvoer|nettoposition|\beinfuhr|"
                 r"\bausfuhr", re.I)
WHY = re.compile(r"\b(?:why|pourquoi|waarom|warum|cause)", re.I)
DAYS = 7  # none asked: the week up to now


def asked(question: str) -> bool:
    """A question on what Belgium imports or exports, not on why a price moved."""
    return bool(NET.search(question) and not WHY.search(question))


def side(v: float, lang: str) -> str:
    return word(lang, "np_import" if v < 0 else "np_export")


def search(conn, u: dict, as_of: str) -> Candidates:
    lang, tbl = u["language"], elia.table(conn, DS)
    end = min(belgian(u.get("period_to")) or as_of, as_of)
    start = belgian(u.get("period_from")) or end
    if ts(end) - ts(start) < timedelta(hours=1):  # none asked, or "right now" read as an instant: the week, and now
        start = iso(ts(end) - timedelta(days=DAYS))
    rows = f"FROM {tbl} WHERE datetime >= ? AND datetime < ? AND visible_from <= ? AND implicitnetposition IS NOT NULL"
    r = conn.execute(f"SELECT count(*) n, avg(implicitnetposition) mean, sum(implicitnetposition < 0) imp, "
                     f"min(datetime) lo, max(datetime) hi, max(visible_from) seen {rows}", (start, end, as_of)
                     ).fetchone()
    searched = Searched([sources()[DS]["title"]], start[:10], end[:10], 1)
    if not r["n"]:
        text, allowed = t(lang, "count_none", source=sources()[DS]["title"], start=day(start, lang), end=day(end, lang))
        return Candidates([], searched, extra=[Item(Line(kind="absence", text=text), allowed, [], source_name=DS)])
    where = f"implicitnetposition is not null and datetime >= date'{r['lo']}' and datetime <= date'{r['hi']}'"
    span = dict(start=when(r["lo"], lang), end=when(r["hi"], lang), n=num(r["n"], lang))
    low, high = (conn.execute(f"SELECT datetime, implicitnetposition v {rows} ORDER BY implicitnetposition {o}, "
                              "datetime LIMIT 1", (start, end, as_of)).fetchone() for o in ("ASC", "DESC"))
    text, allowed = t(lang, "np_period", **span, mean=mw(r["mean"], lang, signed=True), side=side(r["mean"], lang),
                      low=mw(low["v"], lang, signed=True), low_at=when(low["datetime"], lang),
                      high=mw(high["v"], lang, signed=True), high_at=when(high["datetime"], lang))
    items = [fact(text, allowed, DS, api(DS, where, "count(*) as quarter_hours, avg(implicitnetposition) as average, "
                                         "min(implicitnetposition) as lowest, max(implicitnetposition) as highest")
                  + "&limit=1", r["seen"])]
    text, allowed = t(lang, "np_share", **span, imp=num(r["imp"], lang), share=num(100 * r["imp"] / r["n"], lang),
                      exp=num(r["n"] - r["imp"], lang))
    gaps = conn.execute(f"SELECT count(*) FROM {tbl} WHERE datetime >= ? AND datetime <= ? AND visible_from <= ? AND "
                        "implicitnetposition IS NULL", (r["lo"], r["hi"], as_of)).fetchone()[0]
    if gaps:  # Elia publishes some days without a value (1,612 quarter-hours from May 2024 to Dec 2026)
        more, also = t(lang, "np_gaps", gaps=num(gaps, lang))
        text, allowed = f"{text} {more}", allowed + also
    items.append(fact(text, allowed, DS, api(DS, where, "count(*) as quarter_hours") + "&" + urlencode(
        {"group_by": "range(implicitnetposition, *, 0, *)"}), r["seen"]))
    now = conn.execute(f"SELECT datetime, implicitnetposition v, visible_from FROM {tbl} WHERE datetime <= ? AND "
                       "visible_from <= ? AND implicitnetposition IS NOT NULL ORDER BY datetime DESC LIMIT 1",
                       (as_of, as_of)).fetchone()
    if end >= as_of and now and ts(now["datetime"]) > ts(as_of) - timedelta(minutes=15):
        text, allowed = t(lang, "np_now", at=when(now["datetime"], lang), v=mw(now["v"], lang, signed=True),
                          side=side(now["v"], lang))
        items.append(fact(text, allowed, DS, api(DS, f"datetime = date'{now['datetime']}'",
                                                 "datetime, implicitnetposition") + "&limit=1", now["visible_from"]))
    return Candidates([], searched, extra=items)
