#!/usr/bin/env python3
"""Reproducible proof for the submission. Stdlib only, no API key, public Elia Open Data.

  python3 elia_proof.py spike 2026-11-09T18:15   # what happened + has it happened before
  python3 elia_proof.py units 2026-11-01         # storage units first seen since a date
  python3 elia_proof.py rule                     # what the new imbalance price formula changes
  python3 elia_proof.py check                    # self-check on a known event

No LLM anywhere: every number printed is read from the dataset named next to it.
Spike times are UTC; unit listing dates are Belgian calendar days.
"""
import csv, io, json, statistics, sys, urllib.parse, urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

API = "https://opendata.elia.be/api/explore/v2.1/catalog/datasets"
PAGE = "https://opendata.elia.be/explore/dataset"
FMT = "%Y-%m-%dT%H:%M:%S"


def q(ds, **params):
    url = f"{API}/{ds}/records?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r)["results"]


def at(ds, t, select, extra=""):
    s = t.strftime(FMT)
    rows = q(ds, where=f'datetime>="{s}" and datetime<="{s}"{extra}', select=select, limit=1)
    return rows[0] if rows else {}


def causes(t):
    """MW contribution of each public driver at quarter-hour t (negative = shortfall)."""
    out, notes = {}, []
    lo = (t - timedelta(hours=3)).strftime(FMT)
    seen = {}
    for r in q("ods202", limit=50, order_by="startdatetime,version",
               where=f'type="Forced" and startdatetime>="{lo}" and startdatetime<="{t.strftime(FMT)}"'):
        seen.setdefault(r["productionunitname"], r)  # first notice per unit
    for name, r in seen.items():
        lost = r["technicalpmax"] - (r["availablepowerduringoutage"] or 0)
        if lost >= 100:
            out[f"forced outage {name}"] = -lost
            notes.append(f'{name}: {r["outagereason"]}, start {r["startdatetime"][:16]}, '
                         f'notice published {r["lastupdated"][:16]} (ods202)')
    w = at("ods031", t, "sum(measured) as m,sum(mostrecentforecast) as f")
    if w.get("m") is not None and w.get("f") is not None:
        out["wind vs latest forecast"] = w["m"] - w["f"]
    if t >= datetime(2026, 10, 26):  # Elia replaced the solar dataset on 26/10/2026
        s = at("ods209", t, "measured_upscaled as m,mostrecentforecast as f",
               ' and region="Belgium" and gridconnectiontype="Total"')
    else:
        s = at("ods032", t, "measured as m,mostrecentforecast as f", ' and region="Belgium"')
    if s.get("m") is not None and s.get("f") is not None:
        out["solar vs latest forecast"] = s["m"] - s["f"]
    l = at("ods001", t, "totalload as m,mostrecentforecast as f")
    if l.get("m") is not None and l.get("f") is not None:
        out["load vs latest forecast"] = -(l["m"] - l["f"])
    return out, notes


def dominant(c, sgn):
    name, mw = max(c.items(), key=lambda kv: sgn * kv[1], default=("none found", 0))
    return (name, mw) if sgn * mw >= 200 else ("no public driver above 200 MW", mw)


def spike(when):
    t0 = datetime.fromisoformat(when)
    win = q("ods134", limit=40, order_by="datetime",
            select="datetime,imbalanceprice,systemimbalance",
            where=f'datetime>="{(t0 - timedelta(hours=2)).strftime(FMT)}" and '
                  f'datetime<="{(t0 + timedelta(hours=2)).strftime(FMT)}"')
    if not win:
        print(f"Nothing found: ods134 has no rows around {when}.")
        return None
    top = max(win, key=lambda r: abs(r["imbalanceprice"]))  # the price event that was asked about
    sgn = 1 if top["systemimbalance"] > 0 else -1  # +1 surplus, -1 shortfall
    deep = max(win, key=lambda r: sgn * r["systemimbalance"])
    t = datetime.fromisoformat(deep["datetime"]).replace(tzinfo=None)
    c, notes = causes(t)
    print(f"FACTS (Elia Open Data, {PAGE}/ods134 and datasets named below)")
    print(f"- Largest system imbalance {deep['systemimbalance']:+.0f} MW at {deep['datetime'][:16]} UTC "
          f"({'surplus' if sgn > 0 else 'shortfall'}).")
    print(f"- Most extreme imbalance price {top['imbalanceprice']:.2f} EUR/MWh at {top['datetime'][:16]} UTC.")
    for k, v in sorted(c.items(), key=lambda kv: -sgn * kv[1]):
        print(f"- {k}: {v:+.0f} MW")
    for n in notes:
        print(f"  ({n})")
    rest = deep["systemimbalance"] - sum(c.values())
    print(f"- Not explained by these four public drivers: {rest:+.0f} MW")

    if abs(deep["systemimbalance"]) < 300:
        print("\nNOT COVERED: the imbalance was small, so its size does not explain this price. "
              "The price of the activated bids (ods166, ods156) is not analysed here.")
        return c
    print("\nHAS THIS HAPPENED BEFORE? (up to 5 largest days at 80% of this size or more, same direction, since 22/05/2024)")
    thr = deep["systemimbalance"] * 0.8
    days = {}
    for r in q("ods134", limit=100, order_by="systemimbalance" + (" desc" if sgn > 0 else ""),
               select="datetime,imbalanceprice,systemimbalance",
               where=f"systemimbalance{'>' if sgn > 0 else '<'}{thr:.0f}"):
        d = r["datetime"][:10]
        if d != deep["datetime"][:10] and d not in days and len(days) < 5:  # 5 largest days
            days[d] = r
    if not days:
        print("- Nothing found: no other day with an imbalance this large.")
    for d, r in sorted(days.items()):
        pt = datetime.fromisoformat(r["datetime"]).replace(tzinfo=None)
        pc, _ = causes(pt)
        name, mw = dominant(pc, sgn)
        peak = q("ods134", select=f"{'min' if sgn > 0 else 'max'}(imbalanceprice) as p",
                 where=f'datetime>="{(pt - timedelta(hours=2)).strftime(FMT)}" and '
                       f'datetime<="{(pt + timedelta(hours=3)).strftime(FMT)}"')[0]["p"]
        print(f"- {r['datetime'][:16]}: {r['systemimbalance']:+.0f} MW, "
              f"price extreme {peak:.0f} EUR/MWh, main driver: {name} ({mw:+.0f} MW)")
    print("\nINTERPRETATION (ours, not a source): compare the drivers above, not only the price.")
    return c


def units(since):
    rows = q("ods179", limit=100, order_by="first",
             where='fueltypepublication="Energy Storage"', group_by="technicalunit",
             select="min(date) as first,max(technicalpmax) as mw")
    for r in rows:  # ods179 dates are Belgian calendar days published as UTC instants
        r["first"] = datetime.fromisoformat(r["first"]).astimezone(ZoneInfo("Europe/Brussels")).date().isoformat()
    new = [r for r in rows if r["first"] >= since]
    print(f"Storage units first listed in ods179 since {since} ({PAGE}/ods179):")
    for r in new:
        print(f"- {r['technicalunit']}: {r['mw']:g} MW, first listed {r['first']}")
    if not new:
        print("- Nothing found.")
    print(f"Total listed today: {len(rows)} storage units, {sum(r['mw'] for r in rows):.0f} MW.")
    return new


def series(ds, where=None):
    params = {"select": "datetime,imbalanceprice,systemimbalance", "delimiter": ";"}
    if where:
        params["where"] = where
    url = f"{API}/{ds}/exports/csv?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=120) as r:
        rows = csv.DictReader(io.StringIO(r.read().decode("utf-8-sig")), delimiter=";")
        return {x["datetime"][:16]: (float(x["imbalanceprice"]), float(x["systemimbalance"]))
                for x in rows if x["imbalanceprice"] and x["systemimbalance"]}


def rule():
    """Actual prices (ods134) against Elia's simulation of the new formula (ods212)."""
    sim = series("ods212")
    lo, hi = min(sim), max(sim)
    act = series("ods134", f'datetime>="{lo}:00" and datetime<="{hi}:00"')
    k = sorted(set(sim) & set(act))
    mean = lambda d, ks: statistics.mean(d[x][0] for x in ks)
    short = [x for x in k if act[x][1] < 0]
    long_ = [x for x in k if act[x][1] > 0]
    print(f"FACTS ({PAGE}/ods134 actual, {PAGE}/ods212 simulated by Elia for the consultation of 18/05/2026)")
    print(f"- {len(k)} quarter-hours compared, {lo} to {hi} UTC.")
    print(f"- Average price: actual {mean(act, k):.1f}, simulated {mean(sim, k):.1f} EUR/MWh.")
    print(f"- System short ({len(short)} QH): actual {mean(act, short):.1f}, simulated {mean(sim, short):.1f}.")
    print(f"- System long ({len(long_)} QH): actual {mean(act, long_):.1f}, simulated {mean(sim, long_):.1f}.")
    for x in sorted(k, key=lambda x: -abs(act[x][0]))[:3] + sorted(k, key=lambda x: -abs(sim[x][0]))[:1]:
        print(f"- {x}: actual {act[x][0]:.0f}, simulated {sim[x][0]:.0f} EUR/MWh")
    print("\nINTERPRETATION (ours, not a source): the average barely moves; the gap between short and "
          "long prices narrows. The last line above is a simulated value far from the actual one: check it.")
    return mean(act, k), mean(sim, k)


def coverage(n=30):
    """How often do the four public drivers explain an extreme shortfall? Run over the n deepest days."""
    days = {}
    for k, (_, si) in series("ods134").items():
        if si < days.get(k[:10], (0, ""))[0]:
            days[k[:10]] = (si, k)
    found, shares = 0, []
    for day, (si, k) in sorted(days.items(), key=lambda kv: kv[1][0])[:n]:
        c, _ = causes(datetime.fromisoformat(k))
        name, mw = dominant(c, -1)
        explained = sum(v for v in c.values() if v < 0)
        shares.append(min(1, explained / si))
        found += mw <= -200
        print(f"{day}  SI {si:7.0f} MW  main driver: {name} ({mw:.0f} MW)  explained {shares[-1]:.0%}")
    shares.sort()
    print(f"\nDays with a public driver of 200 MW or more: {found} of {n}")
    print(f"Median share of the shortfall explained by the four drivers: {shares[len(shares)//2]:.0%}")


def alert(mw=300):
    """What follows a forced-outage notice? Share followed by a top-5% / top-1% price within 90 min, vs any 90 min."""
    P = series("ods134")
    url = f"{API}/ods202/exports/csv?" + urllib.parse.urlencode({"delimiter": ";", "where":
          'type="Forced" and version=1 and startdatetime>="2024-05-22T00:00:00Z"'})
    with urllib.request.urlopen(url, timeout=120) as r:
        rows = sorted(csv.DictReader(io.StringIO(r.read().decode("utf-8-sig")), delimiter=";"),
                      key=lambda x: x["startdatetime"])
    ranked = sorted(p for p, _ in P.values())
    p95, p99 = ranked[int(.95 * len(ranked))], ranked[int(.99 * len(ranked))]

    def window(t0):  # the quarter-hour of t0 and the six after it
        ks = [(t0 + timedelta(minutes=15 * i)).strftime("%Y-%m-%dT%H:%M") for i in range(7)]
        return [(k, P[k][0]) for k in ks if k in P]

    utc = lambda x: datetime.fromisoformat(x).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    last, ev = {}, []
    for x in rows:
        if float(x["technicalpmax"] or 0) - float(x["availablepowerduringoutage"] or 0) < mw:
            continue
        t, u = utc(x["startdatetime"]), x["productionunitname"]
        if u in last and t - last[u] < timedelta(hours=6):
            continue  # same unit again within 6 h: one event
        last[u] = t
        w = window(t.replace(minute=t.minute // 15 * 15, second=0))
        if len(w) == 7:
            k, p = max(w, key=lambda kv: kv[1])
            ev.append((p, (datetime.fromisoformat(k) - utc(x["lastupdated"])).total_seconds() / 60))
    base = [max(p for _, p in w) for w in (window(datetime.fromisoformat(k)) for k in P) if len(w) == 7]
    print(f"Forced-outage notices of {mw} MW or more since 22/05/2024 (ods202, first version): {len(ev)}")
    for name, th in (("top 5%", p95), ("top 1%", p99)):
        a, b = sum(p >= th for p, _ in ev) / len(ev), sum(p >= th for p in base) / len(base)
        print(f"  {name} price ({th:.0f} EUR/MWh or more) within 90 min: {a:.0%} after a notice, "
              f"{b:.0%} in any 90 min: {a / b:.1f} times")
    lead = sorted(m for p, m in ev if p >= p95)
    print(f"  When it happens, the notice is published a median of {lead[len(lead) // 2]:.0f} min before "
          f"the price peak ({sum(m > 0 for m in lead)} of {len(lead)} before the peak).")
    print("INTERPRETATION: lost MW is registered capacity minus available capacity, not measured output.")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "spike":
        spike(sys.argv[2])
    elif cmd == "units":
        units(sys.argv[2])
    elif cmd == "rule":
        rule()
    elif cmd == "coverage":
        coverage()
    elif cmd == "alert":
        alert()
    else:
        c = spike("2026-11-09T18:15")
        assert c.get("forced outage TIHANGE 3") == -1030, c
        print("\nself-check ok")
