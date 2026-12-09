"""Register changes (D5): new, removed and resized units from ods179's daily snapshots; new and removed BRPs from our
own daily snapshot of ods196 (which keeps no history). Each change is a fact of kind `change`."""
import re
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from onrecord import db as dbm
from onrecord.collect.elia import PAGE
from onrecord.facts.events import api
from onrecord.facts.parties import find, owner_of_unit
from onrecord.tags import tag


def label(unit: str) -> str:
    return re.sub(r"\s*_\s*", " ", unit).strip()


def _fact(conn, key, payload, text, when, visible, query, party_id, dataset):
    return dbm.add_fact(conn, kind="change", key=key, payload={"template": "change", **payload}, query=query,
                        source_title=f"Elia Open Data {dataset}", url=f"{PAGE}/{dataset}/", published=when,
                        visible_from=visible, party_id=party_id, tags=tag(text, dataset), search=text)


def units(conn) -> int:
    """Walk each unit's snapshots: first listing (unless in the first snapshot), capacity changes, removal."""
    rows = conn.execute("SELECT date, technicalunit, unittype, technicalpmax, fueltypepublication, visible_from"
                        " FROM elia_ods179 WHERE technicalunit IS NOT NULL ORDER BY technicalunit, date").fetchall()
    if not rows:
        return 0
    dates = sorted({r["date"] for r in rows})
    nxt = dict(zip(dates, dates[1:], strict=False))
    by_unit: dict[str, list] = {}
    for r in rows:
        by_unit.setdefault(r["technicalunit"], []).append(r)
    found = []  # (unit, change, snapshot row, day, visible_from, extra payload)
    for unit, rs in by_unit.items():
        if rs[0]["date"] != dates[0]:
            f = rs[0]
            found.append((unit, "new_unit", f, f["date"], f["visible_from"], {"mw": f["technicalpmax"]}))
        for a, b in zip(rs, rs[1:], strict=False):
            if a["technicalpmax"] != b["technicalpmax"]:
                found.append((unit, "capacity_change", b, b["date"], b["visible_from"],
                              {"mw": b["technicalpmax"], "old_mw": a["technicalpmax"]}))
        if rs[-1]["date"] != dates[-1]:
            gone = nxt[rs[-1]["date"]]
            found.append((unit, "removed_unit", rs[-1], gone, _visible(conn, gone), {"mw": rs[-1]["technicalpmax"]}))
    for unit, change, r, when, visible, extra in found:
        last = by_unit[unit][-1]
        p = {"unit": unit, "name": label(unit), "fuel": last["fueltypepublication"], "type": last["unittype"],
             "change": change, "day": when, **extra}
        text = f"{change.replace('_', ' ')} {p['name']} {p['mw']:g} MW {p['fuel']} in the unit register"
        _fact(conn, ("ods179", change, unit, when), p, text, when, visible,
              api("ods179", f"technicalunit=\"{unit}\" and date=date'{r['date']}'"), owner_of_unit(unit), "ods179")
    conn.commit()
    return len(found)


def _visible(conn, date: str) -> str:
    return conn.execute("SELECT min(visible_from) FROM elia_ods179 WHERE date = ?", (date,)).fetchone()[0]


def snapshot(conn, now: datetime | None = None) -> int:
    """Today's ods196 BRP list, kept per Belgian day; diffed against the previous snapshot."""
    now = now or datetime.now(UTC)
    day = now.astimezone(ZoneInfo("Europe/Brussels")).date().isoformat()
    conn.execute("CREATE TABLE IF NOT EXISTS register_snapshot (day TEXT NOT NULL, dataset TEXT NOT NULL,"
                 " key TEXT NOT NULL, name TEXT, PRIMARY KEY (day, dataset, key))")
    conn.executemany("INSERT OR IGNORE INTO register_snapshot VALUES (?, 'ods196', ?, ?)",
                     [(day, r[0], r[1]) for r in conn.execute("SELECT eiccode, displayname FROM elia_ods196")])
    prev = conn.execute("SELECT max(day) FROM register_snapshot WHERE dataset = 'ods196' AND day < ?",
                        (day,)).fetchone()[0]
    if not prev:  # the first snapshot is the baseline
        conn.commit()
        return 0
    snap = {d: dict(conn.execute("SELECT key, name FROM register_snapshot WHERE dataset = 'ods196' AND day = ?",
                                 (d,)).fetchall()) for d in (prev, day)}
    seen, n = now.strftime("%Y-%m-%dT%H:%M:%SZ"), 0
    for change, keys, names in (("new_brp", snap[day].keys() - snap[prev].keys(), snap[day]),
                                ("removed_brp", snap[prev].keys() - snap[day].keys(), snap[prev])):
        for eic in sorted(keys):
            party = find(conn, names[eic])
            _fact(conn, ("ods196", change, eic, day), {"change": change, "name": names[eic], "eic": eic, "day": day},
                  f"{change.replace('_', ' ')} {names[eic]} in the BRP register", seen, seen,
                  api("ods196", f'eiccode="{eic}"', "displayname,officialname,eiccode"),
                  party and party["id"], "ods196")
            n += 1
    conn.commit()
    return n


def build(conn, now: datetime | None = None) -> int:
    return units(conn) + snapshot(conn, now)
