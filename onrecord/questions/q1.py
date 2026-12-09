"""Q1: "What happened this week that matters for my product?" New since the user's last update, rare for the
profile, each item with the rule that selected it; registers before press (R6); silence logged with its reason."""
from collections import Counter
from datetime import datetime, timedelta

from onrecord import db as dbm
from onrecord.answer import Line, Searched
from onrecord.collect.meteoalarm import DISCLAIMER
from onrecord.profiles import why_any
from onrecord.questions import Candidates, Item, item
from onrecord.questions.outlook import warnings
from onrecord.questions.q2 import event, shift
from onrecord.render import day, mw, num, t, when, word
from onrecord.tags import profiles

ORDER = {"change": 0, "step": 1, "event": 2, "outage": 3, "news": 4}  # registers before press (R6)
MARKET = {"event": 0, "outage": 1, "step": 2, "change": 3, "news": 4}  # what moved the market first (a new BRP led
# a week of a 14,400 EUR/MWh shortfall); a product named ("anything new on batteries?") or a units-first profile:
# its units first
KINDS = "kind IN ('change', 'step', 'news') OR json_extract(payload, '$.template') IN ('event', 'outage')"
SOURCES = {"change": None, "step": "creg", "event": "ods134", "outage": "ods202", "news": None}


def looking_back(u: dict, as_of: str) -> bool:
    """A period of more than a month ("in 2026") is a look back, not "what's new": the last update does not apply."""
    return bool(u.get("period_from")) and u["period_from"] < shift(as_of, -24 * 31)


def recent(u: dict, as_of: str) -> bool:
    """A period that starts within the last 24 hours ("the last hour", the hourly report, Q10) is asked as such:
    the answer covers it alone and the user's last update does not move."""
    return bool(u.get("period_from")) and shift(as_of, -24) <= u["period_from"] < as_of


def since(conn, user: str | None, u: dict, as_of: str) -> str:
    """The period asked ("in 2026"); else the user's last update; with no history, or for a product named in the
    question, the last 7 days (U4). What was already shown stays out through `seen`."""
    if looking_back(u, as_of) or recent(u, as_of):
        return u["period_from"]
    row = user and not u.get("named") and conn.execute("SELECT last_update FROM user WHERE id = ?", (user,)).fetchone()
    week = (datetime.fromisoformat(as_of.replace("Z", "+00:00")) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (row and row["last_update"]) or week


def search(conn, u: dict, as_of: str, profile: str | None) -> Candidates:
    lang, user = u["language"], u.get("user")
    start = since(conn, user, u, as_of)
    end = min(u.get("period_to") or as_of, as_of) if looking_back(u, as_of) else as_of  # "in 2025": not Nov 2026
    facts = dbm.visible(conn, end, f"visible_from > ? AND ({KINDS}) AND id NOT IN (SELECT fact_id FROM seen WHERE "
                        "user_id = ?) AND NOT (kind = 'news' AND id NOT IN (SELECT lead_fact_id FROM story))",
                        (start, user or ""))  # one story counts once: only its lead (earliest) item is shown
    searched = Searched(sorted({f["source_title"] for f in facts}) or ["registers, CREG, Elia Open Data, press"],
                        start[:10], end[:10], len(facts))
    items, silent = [], Counter()
    for f in facts:
        if f["kind"] == "news":
            f["party_type"] = _party_type(conn, f["party_id"])
        reason = why_any(profile, f, lang, bool(u.get("named")))
        if not reason:
            silent[_kind(f)] += 1
            continue
        if it := line(conn, f, lang):
            it.line.why = reason[0]
            items.append(it)
    if silent:  # U5: silence is logged with its reason
        dbm.log(conn, "silent", f"kept silent: {sum(silent.values())} items below the rarity threshold for profile "
                f"{profile or 'none (unfiltered)'}", by_kind=dict(silent), since=start, as_of=as_of)
    items.sort(key=lambda i: i.facts[0]["visible_from"], reverse=True)  # newest first, then largest first per kind
    order = ORDER if u.get("named") or (profile and profiles()[profile].get("units_first")) else MARKET
    items.sort(key=lambda i: (order[_kind(i.facts[0])], -abs(_size(i.facts[0]["payload"]))))
    if not u.get("named"):  # the largest of each kind in turn, not three of the same kind: three price events of a
        count, turn = Counter(), []  # week hid its 559 MW forced outage (h-q1-fr-imbalance); "anything new on
        for i in items:  # batteries?" is about the units first (h-q1-en-feluy)
            count[_kind(i.facts[0])] += 1
            turn.append(count[_kind(i.facts[0])])
        items = [i for _, i in sorted(zip(turn, items, strict=True), key=lambda x: x[0])]  # stable: R6 within a turn
    hour = recent(u, as_of)  # Q10: warnings issued since then come first; they are not facts of the record
    new = warnings(conn, lang, as_of, profile, since=start)[0] if hour else []
    if not new + items:
        dbm.log(conn, "silent", f"nothing notable since {start} for profile {profile or 'none'}")
        text, allowed = t(lang, "q10_nothing", since=when(start, lang), sources=word(lang, "q10_sources")) if hour \
            else t(lang, "nothing_new", since=when(start, lang))
        return Candidates([], searched, extra=[Item(Line(kind="absence", text=text), allowed, [])])
    return Candidates(new + items, searched, ordered=True, notice=DISCLAIMER if new else None)


def _kind(f: dict) -> str:
    return f["payload"].get("template") if f["kind"] == "measure" else f["kind"]


def _size(p: dict) -> float:
    return p.get("imbalance") or p.get("lost_mw") or p.get("mw") or 0


def _party_type(conn, pid):
    row = pid and conn.execute("SELECT type FROM party WHERE id = ?", (pid,)).fetchone()
    return row and row["type"]


def line(conn, f: dict, lang: str) -> Item | None:
    p, kind = f["payload"], _kind(f)
    if kind == "event":  # a week holds several: each says its day
        return event(f, lang, dated=True)
    if kind == "outage":
        text, allowed = t(lang, "q2_outage", unit=p["unit"], time=when(p["start"], lang), mw=mw(p["lost_mw"], lang),
                          notice=when(p["notice"], lang))
    elif kind == "change":
        values = {"name": p["name"], "day": day(p["day"], lang)}
        if "mw" in p:
            values |= {"mw": mw(p["mw"], lang), "fuel": p.get("fuel", "")}
        if "old_mw" in p:
            values["old_mw"] = mw(p["old_mw"], lang)
        text, allowed = t(lang, f"q1_{p['change']}", **values)
    elif kind == "step":
        title = conn.execute("SELECT title FROM dossier WHERE id = ?", (f["dossier_id"],)).fetchone()
        text, allowed = t(lang, "q1_step", dossier=title["title"] if title else f["dossier_id"],
                          step=word(lang, f"step_{p['step']}"), day=day(p["date"], lang))
    else:  # news: the outlet's own headline, verbatim
        repeats = conn.execute("SELECT repeats FROM story WHERE lead_fact_id = ?", (f["id"],)).fetchone()
        extra, more = t(lang, "q1_repeats", n=num(repeats[0], lang)) if repeats and repeats[0] else ("", [])
        text, allowed = t(lang, "q1_news", outlet=p["outlet"], title=p["title"], repeats=extra)
        allowed += more
    return item(f, text, allowed, source_name=SOURCES.get(kind))
