"""Q1: "What happened this week that matters for my product?" New since the user's last update, rare for the
profile, each item with the rule that selected it; registers before press (R6); silence logged with its reason."""
import re
from collections import Counter
from datetime import datetime, timedelta

from onrecord import db as dbm
from onrecord.answer import Line, Searched
from onrecord.collect import sources
from onrecord.collect.meteoalarm import DISCLAIMER
from onrecord.facts import parties
from onrecord.facts.dossiers import english
from onrecord.llm import MAX_ITEMS
from onrecord.profiles import why_any
from onrecord.questions import Candidates, Item, item
from onrecord.questions.outlook import warnings
from onrecord.questions.q2 import event, shift
from onrecord.questions.q3 import step_name
from onrecord.render import day, eur, hm, mw, num, t, when, word
from onrecord.tags import label, profiles

ORDER = {"change": 0, "step": 1, "event": 2, "outage": 3, "news": 4}  # registers before press (R6)
MARKET = {"event": 0, "news": 1, "outage": 2, "step": 3, "change": 4}  # what moved the market first (a new BRP led
# a week of a 14,400 EUR/MWh shortfall); a product named ("anything new on batteries?") or a units-first profile:
# its units first
EU = {"news": 0, "step": 1, "event": 2, "outage": 3, "change": 4}  # a question on the EU: its news and files first
PRESS = re.compile(r"\b(?:press|presse|pers|media|médias|journaux|kranten|Zeitungen|newspapers?|headlines?)\b", re.I)
EUROPE = re.compile(r"\b(?:EU|E\.U\.|UE|Europ\w*|europ\w*)\b")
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
    lang, user = u["language"], None if u.get("brief") else u.get("user")  # the brief asked after an answer is the
    # whole period, not 'nothing new' because that answer just showed its first lines (10 Dec)
    start = since(conn, user, u, as_of)
    end = min(u.get("period_to") or as_of, as_of) if looking_back(u, as_of) else as_of  # "in 2025": not Nov 2026
    facts = dbm.visible(conn, end, f"visible_from > ? AND ({KINDS}) AND id NOT IN (SELECT fact_id FROM seen WHERE "
                        "user_id = ?) AND NOT (kind = 'news' AND (id NOT IN (SELECT lead_fact_id FROM story) OR "
                        "coalesce(json_extract(payload, '$.history'), 0) OR published <= ?))",  # press loaded as
                        (start, user or "", start))  # history, or published before the period (a new feed), is not
    # new; one story counts once: only its lead (earliest) item is shown
    if press := PRESS.search(u.get("question") or ""):  # 'what did the press say about Elia?' is its press items,
        facts, profile = [f for f in facts if f["kind"] == "news" and about(conn, f, u.get("party"))], None  # not a
        # BRP registration (10 Dec)
    searched = Searched(sorted({f["source_title"] for f in facts}) or ["registers, CREG, Elia Open Data, press"],
                        start[:10], end[:10], len(facts))
    items, silent, other = [], Counter(), 0
    for f in facts:
        if f["kind"] == "news":
            f["party_type"] = _party_type(conn, f["party_id"])
        reason = why_any(profile, f, lang, bool(u.get("named")))
        if not reason:
            silent[_kind(f)] += 1
            other += profile not in f["tags"] if profile else not f["tags"]
            continue
        if it := line(conn, f, lang):
            it.line.why = reason[0]
            items.append(it)
    if silent:  # U5: silence is logged with its reason
        dbm.log(conn, "silent", f"kept silent: {sum(silent.values())} items below the rarity threshold for profile "
                f"{profile or 'none (unfiltered)'}", by_kind=dict(silent), since=start, as_of=as_of)
    items.sort(key=lambda i: i.facts[0]["visible_from"], reverse=True)  # newest first, then largest first per kind
    order = ORDER if u.get("named") or (profile and profiles()[profile].get("units_first")) else \
        EU if EUROPE.search(u.get("question") or "") else MARKET
    items.sort(key=lambda i: (order[_kind(i.facts[0])], -abs(_size(i.facts[0]["payload"]))))
    if not u.get("named") and order is not EU:  # the largest of each kind in turn, not three of the same kind
        # (an EU question: its news first, in a row): three price events of a
        count, turn = Counter(), []  # week hid its 559 MW forced outage (h-q1-fr-imbalance); "anything new on
        for i in items:  # batteries?" is about the units first (h-q1-en-feluy)
            count[_kind(i.facts[0])] += 1
            turn.append(count[_kind(i.facts[0])])
        items = [i for _, i in sorted(zip(turn, items, strict=True), key=lambda x: x[0])]  # stable: R6 within a turn
    general = [i for i in items if profile and order is not EU and _kind(i.facts[0]) == "news"
               and not i.facts[0]["tags"]]  # the
    # market's news: after the reader's own lines, before the bid-set prices (reserves and storage got the same
    # three price lines on 10 Dec)
    spikes = [i for i in items if _kind(i.facts[0]) == "event" and not i.facts[0]["payload"]["covered"]]
    hour = recent(u, as_of)  # Q10: warnings issued since then come first; they are not facts of the record
    new = warnings(conn, lang, as_of, profile, since=start)[0] if hour else []
    ahead = [] if hour or press or looking_back(u, as_of) else next_step(conn, lang, as_of, profile, user)  # next
    items = [i for i in items if not ahead or i.key not in ahead[0].line.fact_ids]  # said once, with its quote
    left = None
    if u.get("digest") and silent:  # U8: what the digest left out, and why
        left = t(lang, "left_out", n=num(silent.total(), lang), other=num(other, lang),
                 below=num(silent.total() - other, lang),
                 profile=label(profiles()[profile], lang) if profile else word(lang, "every_profile"))[0]
    if not new + items:
        dbm.log(conn, "silent", f"nothing notable since {start} for profile {profile or 'none'}")
        text, allowed = t(lang, "q10_nothing", since=when(start, lang), sources=word(lang, "q10_sources")) if hour \
            else t(lang, "nothing_new", since=when(start, lang))
        if press and not user:
            said = no_press(conn, lang, u.get("party") or word(lang, "every_profile"))
            text, allowed = said.line.text, said.allowed
        if user and not hour and not u.get("digest") and not looking_back(u, as_of):  # asked again: the week, each
            week = search(conn, {**u, "user": None}, as_of, profile)  # line marked as shown before, never as new
            for i in week.items:
                i.line.why = word(lang, "shown_before")
            if week.items:
                return Candidates(week.items, week.searched, ordered=True, notice=text)
        return Candidates([], searched, extra=[Item(Line(kind="absence", text=text), allowed, []), *ahead],
                          left_out=left)
    nxt = [a for a in ahead if a.facts]  # a deadline ranks before the bid-set prices (B3035's 31 Dec deadline was
    # line 8 of the reserves brief)
    top = None if hour or press else biggest(conn, items, start, end, lang, user)
    spikes = [i for i in spikes if i is not top]
    rest = [i for i in items if i is not top and i not in general and i not in spikes]
    lead = rest[:0 if order is MARKET else 1]  # a units-first reader's first unit, an EU question's first story
    merged = [spiked(spikes, lang)] if len(spikes) > 1 else spikes
    items = new + lead + [top] * bool(top) + rest[len(lead):] + nxt + general + merged
    none = [a for a in ahead if not a.facts]
    if profile and not hour and not looking_back(u, as_of) and not any(_kind(i.facts[0]) == "news" for i in items):
        none.append(no_press(conn, lang, profiles()[profile]["label"]))
    return Candidates(items, searched, extra=none[:max(0, MAX_ITEMS - len(items))], ordered=True,
                      notice=DISCLAIMER if new else None, left_out=left)


def biggest(conn, items: list[Item], start: str, end: str, lang: str, user: str | None) -> Item | None:
    """The most extreme price of the period (or of the last 7 days) is in every answer on it, for every reader
    (14,400 EUR/MWh on 7 Dec 2026); one the reader saw is marked so, never dropped."""
    evs = dbm.visible(conn, end, "kind = 'measure' AND json_extract(payload, '$.template') = 'event' AND "
                      "published > ? AND json_extract(payload, '$.level') IN ('top1', 'bottom1')",
                      (min(start, shift(end, -24 * 7)),))
    if not evs:
        return None
    f = max(evs, key=lambda f: (abs(f["payload"]["price"]), f["id"]))
    if it := next((i for i in items if i.key == f["id"]), None):
        return it
    it = line(conn, f, lang)
    seen = user and conn.execute("SELECT 1 FROM seen WHERE user_id = ? AND fact_id = ?", (user, f["id"])).fetchone()
    it.line.why = word(lang, "shown_before") if seen else t(lang, "why_top")[0]
    return it


def spiked(spikes: list[Item], lang: str) -> Item:
    """Prices set by the activated bids, not by a large imbalance, are one line: how many, when, the extremes."""
    fs = [i.facts[0] for i in spikes]
    hi, lo = (max(fs, key=lambda f: (f["payload"]["price"] * s, f["id"])) for s in (1, -1))
    at = sorted(f["payload"]["at"] for f in fs)
    text, allowed = t(lang, "q1_spikes", n=num(len(fs), lang), start=day(at[0], lang), end=day(at[-1], lang),
                      high=eur(hi["payload"]["price"], lang), hday=day(hi["payload"]["price_at"], lang),
                      ht=hm(hi["payload"]["price_at"]))
    if lo["payload"]["price"] < 0:
        more, a = t(lang, "q1_spikes_low", low=eur(lo["payload"]["price"], lang), lday=day(lo["payload"]["price_at"],
                    lang), lt=hm(lo["payload"]["price_at"]))
        text, allowed = text + more, allowed + a
    it = item(hi, text, allowed, source_name="ods134", facts=[hi, *(f for f in fs if f is not hi)])
    it.line.why = next(i for i in spikes if i.facts[0] is hi).line.why
    return it


def about(conn, f: dict, party: str | None) -> bool:
    """A story about the party asked: the press classifier named it, or its name is in the headline."""
    if not party:
        return True
    p = parties.find(conn, party)
    return bool(p and p["id"] in (f["payload"].get("parties") or [f["party_id"]])) or bool(re.search(
        rf"\b{re.escape(party)}\b", f"{f['payload']['title']} {f['payload'].get('english', '')}", re.I))


def no_press(conn, lang: str, subject: str) -> Item:
    """An empty press section says so, with the feeds read and when (none read is said as never)."""
    feeds = {n: c for n, c in sources().items() if c.get("kind") == "press" and c.get("collector") == "rss"}
    last = conn.execute(f"SELECT max(last_success) FROM source WHERE name IN ({','.join('?' * len(feeds))})",
                        list(feeds)).fetchone()[0]
    text, allowed = t(lang, "q1_no_press", profile=subject,
                      sources=", ".join(sorted({c["outlet"] for c in feeds.values()})),
                      time=when(last, lang) if last else word(lang, "press_never"))
    return Item(Line(kind="absence", text=text), allowed, [])


def next_step(conn, lang: str, as_of: str, profile: str | None, user: str | None) -> list[Item]:
    """The earliest dated step still ahead on a file tagged for the profile (any file, unfiltered), as written in its
    source (Q3's data); none known is said, never a date guessed. Shown to a user once, like any item (novelty)."""
    steps = [f for f in dbm.visible(conn, as_of, "kind = 'step' AND json_extract(payload, '$.step') = 'next_step' "
                                    "AND json_extract(payload, '$.date') >= ?", (as_of[:10],))
             if not profile or profile in f["tags"]]
    if not steps:
        text, allowed = t(lang, "q1_no_next", profile=label(profiles()[profile], lang) if profile
                          else word(lang, "every_profile"))
        return [Item(Line(kind="absence", text=text), allowed, [])]
    f = min(steps, key=lambda f: (f["payload"]["date"], f["id"]))
    if user and conn.execute("SELECT 1 FROM seen WHERE user_id = ? AND fact_id = ?", (user, f["id"])).fetchone():
        return []
    d = conn.execute("SELECT title, authority FROM dossier WHERE id = ?", (f["dossier_id"],)).fetchone()
    text, allowed = t(lang, "q1_next", file=title(d["title"], lang), source=f["source_title"],
                      quote=" ".join(f["payload"]["quote"].split()), day=day(f["payload"]["date"], lang))
    it = item(f, text, allowed, source_name=d["authority"].lower())
    key = profile or next(iter(f["tags"]), None)
    it.line.why = (t(lang, "why_next", profile=label(profiles()[key], lang))[0] if key  # U6
                   else word(lang, "why_next_any"))
    return [it]


def _kind(f: dict) -> str:
    return f["payload"].get("template") if f["kind"] == "measure" else f["kind"]


def _size(p: dict) -> float:
    return p.get("imbalance") or p.get("lost_mw") or p.get("mw") or 0


def _party_type(conn, pid):
    row = pid and conn.execute("SELECT type FROM party WHERE id = ?", (pid,)).fetchone()
    return row and row["type"]


def title(text: str, lang: str) -> str:
    """A CREG file's English label in an English answer, as in Q3; its own words in the other languages."""
    return (lang == "en" and english(text)) or text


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
        d = conn.execute("SELECT title, authority FROM dossier WHERE id = ?", (f["dossier_id"],)).fetchone()
        text, allowed = t(lang, "q1_step", dossier=title(d["title"], lang) if d else f["dossier_id"],
                          step=step_name(d, p["step"], lang) if d else word(lang, f"step_{p['step']}"),
                          day=day(p["date"], lang))
    else:  # news: the outlet's own headline, verbatim
        others = conn.execute("SELECT count(DISTINCT json_extract(payload, '$.outlet')) FROM fact WHERE kind = 'news' "
                              "AND json_extract(payload, '$.outlet') != ? AND json_extract(payload, '$.story') = "
                              "(SELECT id FROM story WHERE lead_fact_id = ?)",
                              (p["outlet"], f["id"])).fetchone()[0]  # other outlets: not the same one twice
        extra, more = t(lang, "q1_repeats", n=num(others, lang)) if others else ("", [])
        text, allowed = t(lang, "q1_news", outlet=p["outlet"], title=p["title"], repeats=extra)
        allowed += more
    return item(f, text, allowed, source_name=SOURCES.get(kind))
