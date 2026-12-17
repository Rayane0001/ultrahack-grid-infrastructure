"""Q4: "I meet Company X on Thursday. What should I know?" What it did (registers first, press second), what it said
(its opening position per file, quoted), what was not found; the full brief adds assets and every file."""
import json
import re
from datetime import datetime, timedelta

from onrecord import db as dbm
from onrecord.answer import Line, Searched
from onrecord.collect import ondemand
from onrecord.collect.elia import PAGE
from onrecord.facts import parties
from onrecord.facts.events import api
from onrecord.facts.registers import label
from onrecord.questions import Candidates, Item, item, match, quote_item
from onrecord.questions.q1 import line
from onrecord.questions.q5 import opening
from onrecord.render import day, eur, hm, mw, num, t, when, word
from onrecord.tags import tag

MW = re.compile(r"(\d+(?:[.,]\d+)?)\s?MW\b")
OUTAGE_MW, MAX_OUTAGES, MAX_EVENTS = 300, 5, 3  # the outage-alert threshold (spec §5.4); the latest few
MIN_UNIT_MW = 25  # a smaller unit change is trivia in a meeting brief (a 3 MW wind turbine); profiles' new_unit_mw


def search(conn, u: dict, as_of: str, profile: str | None) -> Candidates:
    lang, name = u["language"], u.get("party") or ""
    year_ago = (datetime.fromisoformat(as_of.replace("Z", "+00:00")) - timedelta(days=365)).strftime(
        "%Y-%m-%dT%H:%M:%SZ")
    party = parties.find(conn, name)
    letters = conn.execute("SELECT count(*) FROM doc WHERE title LIKE '%response%' AND published <= ?",
                           (as_of,)).fetchone()[0]
    searched = Searched(["Elia registers (ods179, ods196, ods202)", "consultation responses (CREG annexes, ACER)",
                         "press"],
                        year_ago[:10], as_of[:10], letters)
    notice = None
    if not party and name and as_of >= dbm.now()[:10]:  # D8, only for questions about today: replays stay honest
        got = ondemand.organisation(conn, name)
        party, key = got["party"], "ondemand_failed" if got["error"] else "ondemand"
        notice = t(lang, key, party=name, units=num(got["units"], lang), press=num(got["press"], lang))[0]
    if not party:  # absent from the record: ask writes where it looked
        return Candidates([], searched, notice=notice)
    # a group is its entities too: 'TotalEnergies' holds nothing, its three BRPs hold the register lines
    family = [party] + [dict(r) for r in conn.execute("SELECT * FROM party WHERE name LIKE ? AND id != ?",
                                                      (party["name"] + " %", party["id"]))]
    pid, items = json.dumps([m["id"] for m in family]), []
    mine = "party_id IN (SELECT value FROM json_each(?))"
    changes = [f for f in dbm.visible(conn, as_of, f"{mine} AND visible_from >= ? AND kind = 'change'",
                                      (pid, year_ago)) if f["payload"].get("mw", MIN_UNIT_MW) >= MIN_UNIT_MW]
    changes.sort(key=lambda f: profile not in tag(f"{f['payload'].get('name')} {f['payload'].get('fuel')}"))
    hit = market_events(conn, pid, year_ago, as_of, lang)  # Tihange 3 tripped on 9 Nov (1,234 EUR/MWh): the 5 latest
    outages = [f for f in dbm.visible(conn, as_of, f"{mine} AND visible_from >= ? AND json_extract(payload, "  # trips
               "'$.template') = 'outage' AND json_extract(payload, '$.lost_mw') >= ?", (pid, year_ago, OUTAGE_MW))
               if f["id"] not in {x.key for x in hit}][:MAX_OUTAGES]  # of Engie were smaller ones after it
    press = dbm.visible(conn, as_of, "kind = 'news' AND visible_from >= ? AND id IN (SELECT lead_fact_id FROM story) "
                        "AND EXISTS (SELECT 1 FROM json_each(payload, '$.parties') WHERE value IN "
                        "(SELECT value FROM json_each(?)))",
                        (year_ago, pid))
    quotes = dbm.visible(conn, as_of, f"kind = 'quote' AND {mine}", (pid,))
    by_file: dict[str, list[dict]] = {}
    for f in quotes:
        by_file.setdefault(f["dossier_id"], []).append(f)
    said = sorted((opening(conn, fs) for fs in by_file.values()), key=lambda f: f["published"], reverse=True)
    # the brief's example order (Elia's challenge brief): the asset that matters for the reader's product, the company's
    # units in market events, its register status, press, dated positions; one of each first, then the rest
    groups = [[line(conn, f, lang) for f in changes] + [assets_item(conn, party, as_of, lang)],
              hit + [line(conn, f, lang) for f in outages], [brp_item(conn, m, as_of, lang) for m in family],
              [line(conn, f, lang) for f in press], [quote_item(f, lang) for f in said],
              disagreements(conn, party, press, as_of, lang)]
    groups = [[i for i in g if i] for g in groups]  # every one is about the company asked
    items = [g[0] for g in groups if g] + [i for g in groups for i in g[1:]]
    extra = [absence(conn, party, u.get("topic"), quotes, year_ago, as_of, lang)]
    return Candidates(items, searched, extra=[e for e in extra if e], notice=notice, sure=items, ordered=True)


def market_events(conn, pid: str, year_ago: str, as_of: str, lang: str) -> list[Item]:
    """The company's units among the drivers of the market events of the last 12 months: events whose main driver
    was an outage first (Tihange 3, not a 115 MW unit beside a solar shortfall), then the highest price."""
    events = dbm.visible(conn, as_of, "kind = 'measure' AND json_extract(payload, '$.template') = 'event' AND "
                         "visible_from >= ?", (year_ago,))
    out = []
    for e in sorted(events, key=lambda e: (e["payload"]["main_driver"] != "outages", -e["payload"]["price"])):
        ids = [u["fact_id"] for u in e["payload"].get("units", [])]
        for o in dbm.visible(conn, as_of, f"id IN ({','.join('?' * len(ids))}) AND party_id IN (SELECT value FROM "
                             "json_each(?))", (*ids, pid)) if ids else []:
            p, c = o["payload"], e["payload"]
            outage, allowed = t(lang, "q2_outage", unit=p["unit"], time=when(p["start"], lang),
                                mw=mw(p["lost_mw"], lang), notice=when(p["notice"], lang))
            text, more = t(lang, "q4_event", outage=outage, direction=word(lang, c["direction"]),
                           si=mw(abs(c["imbalance"]), lang), t=hm(c["at"]), price=eur(c["price"], lang),
                           pt=hm(c["price_at"]))
            if c.get("price_quality") not in ("Validated", None):  # 14,400 EUR/MWh, 7 Dec: Elia's flag, as Q2 says it
                text += f" ({word(lang, 'flag_' + c['price_quality'])})"
            out.append(item(o, text, allowed + more, facts=[o, e], source_name="ods202",  # the price is ods134's
                            links=[[e["source_title"], e["query"]]] if e["query"] else []))
    return out[:MAX_EVENTS]


def absence(conn, party, topic, quotes, year_ago, as_of, lang) -> Item | None:
    """One "not found" line, the first that applies: the topic asked, no letter at all, nothing in 12 months."""
    name = party["name"]
    if topic and quotes and not match(conn, topic, as_of, "f.kind = 'quote' AND f.party_id = ?", (party["id"],)):
        text, allowed = t(lang, "q4_no_topic", party=name, topic=topic, n=num(len({f["dossier_id"] for f in quotes}),
                                                                               lang))
    elif not quotes:
        n = conn.execute("SELECT count(DISTINCT dossier_id) FROM fact WHERE kind = 'quote' AND visible_from <= ?",
                         (as_of,)).fetchone()[0]
        text, allowed = t(lang, "q4_no_letter", party=name, n=num(n, lang))
    elif max(f["published"] for f in quotes) < year_ago:
        text, allowed = t(lang, "q4_no_statement", party=name, months=num(12, lang),
                          day=day(max(f["published"] for f in quotes), lang))
    else:
        return None
    return Item(Line(kind="absence", text=text), allowed, [])


def brp_item(conn, party, as_of, lang) -> Item | None:
    """Listed in Elia's BRP register (ods196 has no listing date: the date shown is when we first saw it)."""
    if not party["eic"]:
        return None
    r = conn.execute("SELECT first_seen, visible_from FROM elia_ods196 WHERE eiccode = ? AND visible_from <= ?",
                     (party["eic"], as_of)).fetchone()
    if not r:
        return None
    f = {"id": f"ods196:{party['eic']}", "kind": "change", "source_title": "Elia Open Data ods196",
         "url": f"{PAGE}/ods196/", "published": r["first_seen"], "first_seen": r["first_seen"],
         "query": api("ods196", f'eiccode="{party["eic"]}"', "displayname,officialname,eiccode")}
    text, allowed = t(lang, "q4_brp", party=party["name"], day=day(r["first_seen"], lang))
    return item(f, text, allowed, source_name="ods196")


def units(conn, party, as_of) -> tuple[str | None, list]:
    snap = conn.execute("SELECT max(date) FROM elia_ods179 WHERE visible_from <= ?", (as_of,)).fetchone()[0]
    rows = conn.execute("SELECT technicalunit, technicalpmax, fueltypepublication, visible_from, first_seen FROM "
                        "elia_ods179 WHERE date = ? ORDER BY technicalpmax DESC", (snap,)).fetchall() if snap else []
    return snap, [r for r in rows if parties.owner_of_unit(r["technicalunit"]) == party["id"]]


def assets_item(conn, party, as_of, lang) -> Item | None:
    """Its units in the latest register snapshot, the 5 largest named, the total summed by code."""
    snap, own = units(conn, party, as_of)
    if not own:
        return None
    f = {"id": f"ods179:{party['id']}:{snap[:10]}", "kind": "change", "source_title": "Elia Open Data ods179",
         "url": f"{PAGE}/ods179/", "published": own[0]["visible_from"], "first_seen": own[0]["first_seen"],
         "query": api("ods179", f"date=date'{snap}'", "technicalunit,technicalpmax,fueltypepublication")}
    largest = ", ".join(f"{label(r['technicalunit'])} {mw(r['technicalpmax'], lang)}" for r in own[:5])
    more = t(lang, "q4_more", n=num(len(own) - 5, lang)) if len(own) > 5 else ("", [])
    text, allowed = t(lang, "q4_assets", party=party["name"], n=num(len(own), lang),
                      total=mw(sum(r["technicalpmax"] for r in own), lang), day=day(snap, lang), units=largest,
                      more=more[0])
    return item(f, text, allowed + more[1], source_name="ods179")


def disagreements(conn, party, press, as_of, lang) -> list[Item]:
    """F4: a headline giving a unit's MW that differs from Elia's register: both values, each with its source."""
    _, own = units(conn, party, as_of)
    out = []
    for f in press:
        title = f["payload"]["title"]
        for r in own:
            name = label(r["technicalunit"])
            stated = [float(x.replace(",", ".")) for x in MW.findall(title)]
            if name.lower() in title.lower() and stated and r["technicalpmax"] not in stated:
                text, allowed = t(lang, "q4_disagree", unit=name, outlet=f["payload"]["outlet"],
                                  stated=MW.search(title).group(0), register=mw(r["technicalpmax"], lang))
                reg = {"id": f"ods179:{r['technicalunit']}", "source_title": "Elia Open Data ods179",
                       "url": f"{PAGE}/ods179/", "published": r["visible_from"], "first_seen": r["first_seen"],
                       "query": api("ods179", f'technicalunit="{r["technicalunit"]}"')}
                out.append(item(reg, text, allowed, facts=[f, reg], source_name="ods179"))
    return out
