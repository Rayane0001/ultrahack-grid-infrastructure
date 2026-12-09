"""M11, nothing important missed, measured against lists complete by construction: every day with a top-1% or
bottom-1% imbalance price (raw `elia_ods134`, the events' own threshold), every forced outage of 300 MW or more (raw
`elia_ods202`, first notice), every CREG and ACER decision, in a period. Each must reach the replayed 07:00 digest of at
least one profile it touches (its tags); one that touches no profile is listed apart, not counted."""
import json
import sqlite3
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from onrecord import db as dbm
from onrecord.facts.events import FMT, bday
from onrecord.questions import q1
from onrecord.tags import tag

BE, OUTAGE_MW, DAYS = ZoneInfo("Europe/Brussels"), 300, 30


def items(conn, start: str, end: str) -> list[dict]:
    """What a colleague must hear about in [start, end): (what, expected fact id, profiles it touches)."""
    th = json.loads(conn.execute("SELECT data FROM event_threshold ORDER BY at DESC LIMIT 1").fetchone()[0])
    days: dict[str, list[float]] = {}
    for r in conn.execute("SELECT datetime, imbalanceprice FROM elia_ods134 WHERE datetime >= ? AND datetime < ? AND "
                          "imbalanceprice IS NOT NULL", (start, end)):
        days.setdefault(bday(r[0]), []).append(r[1])
    out = []
    for d, ps in sorted(days.items()):
        for direction, hit, price in (("shortfall", max(ps) >= th["p99"], max(ps)),
                                      ("surplus", min(ps) <= th["p01"], min(ps))):
            if hit:
                out.append({"what": f"{d}: imbalance price {price:.0f} EUR/MWh ({direction})",
                            "fact": dbm.fact_id("measure", "event", d, direction), "profiles": tag("", "ods134")})
    seen = set()
    for r in conn.execute("SELECT * FROM elia_ods202 WHERE type = 'Forced' AND startdatetime >= ? AND "
                          "startdatetime < ? ORDER BY startdatetime, version", (start, end)):
        lost = (r["technicalpmax"] or 0) - (r["availablepowerduringoutage"] or 0)
        if r["mrid"] not in seen and lost >= OUTAGE_MW:
            out.append({"what": f"{r['startdatetime'][:16]}: forced outage {r['productionunitname']} {lost:.0f} MW",
                        "fact": dbm.fact_id("measure", "outage", r["mrid"]), "profiles": tag("", "ods202")})
        seen.add(r["mrid"])  # its first notice decides, as for the outage alert (P2)
    for f in dbm.visible(conn, end, "kind = 'step' AND json_extract(payload, '$.step') = 'decision' AND "
                         "json_extract(payload, '$.date') >= ? AND json_extract(payload, '$.date') < ?",
                         (start[:10], end[:10])):
        out.append({"what": f"{f['payload']['date']}: decision {f['dossier_id']}", "fact": f["id"],
                    "profiles": f["tags"]})
    return out


def digest_at(visible_from: str) -> datetime:
    """The first 07:00 Belgian-time digest after a fact became public."""
    t = datetime.fromisoformat(visible_from.replace("Z", "+00:00")).astimezone(BE)
    seven = datetime.combine(t.date(), time(7), BE)
    return seven if t < seven else seven + timedelta(days=1)


def measure(conn, end: str | None = None, days: int = DAYS) -> dict:
    """Replayed on a copy in memory: Q1 journals its silences, and replayed digests are not the journal of the day."""
    end = end or dbm.now()
    start = (datetime.fromisoformat(end.replace("Z", "+00:00")) - timedelta(days=days)).strftime(FMT)
    copy = sqlite3.connect(":memory:")
    conn.backup(copy)
    copy.row_factory = sqlite3.Row
    shown, found, missed, apart, pending = {}, 0, [], [], 0
    for it in items(copy, start, end):
        if not it["profiles"]:
            apart.append(it["what"])
            continue
        f = copy.execute("SELECT visible_from FROM fact WHERE id = ?", (it["fact"],)).fetchone()
        if not f:
            missed.append(f"{it['what']} (no fact in the record)")
            continue
        at = digest_at(f[0]).astimezone(ZoneInfo("UTC")).strftime(FMT)
        if at > end:
            pending += 1  # its digest is not due yet
            continue
        for p in it["profiles"]:
            if (at, p) not in shown:
                c = q1.search(copy, {"language": "en", "user": None}, at, p)
                shown[at, p] = {x for i in c.items for x in i.line.fact_ids}
        if any(it["fact"] in shown[at, p] for p in it["profiles"]):
            found += 1
        else:
            missed.append(f"{it['what']} (not in the {at[:10]} digest of {', '.join(it['profiles'])})")
    return {"from": start, "to": end, "items": found + len(missed), "found": found, "missed": missed,
            "no_profile": apart, "pending": pending}


def main(conn=None, days: int = DAYS) -> None:
    conn = conn or dbm.connect()
    m = measure(conn, days=days)
    text = f"M11 recall: {m['found']} of {m['items']} price events, outages and decisions in the digests"
    dbm.log(conn, "eval", text, **m)
    print(f"{text} ({m['from'][:10]} to {m['to'][:10]})" + "".join(f"\n  missed {x}" for x in m["missed"])
          + "".join(f"\n  touches no profile: {x}" for x in m["no_profile"]))
