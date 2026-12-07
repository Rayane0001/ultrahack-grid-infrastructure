"""Replay (S7, E1): a Belgian day played forward in steps; each step reads only what became public up to its instant,
and asserts it. Lines come from the same code templates as answers; no model is called."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from onrecord import db as dbm
from onrecord.questions import quote_item
from onrecord.questions.q1 import KINDS, line
from onrecord.render import eur, hm, mw

STEP = timedelta(minutes=15)
ALERT_MW = 300  # P2 rule
PRICES = ("elia_ods134", "elia_ods162")  # validated history, then the near-real-time feed for recent days
APPROXIMATION = ("Prices and imbalance: Elia's values, placed 30 minutes after the start of their quarter-hour, when "
                 "the near-real-time feed publishes them (for past days the validated value is shown). Outage notices: "
                 "the time Elia's register records for the notice. Register changes: the Belgian day of listing. "
                 "Decisions, letters and press: their publication date or the time we first saw them.")


def instants(date: str) -> list[str]:
    """Quarter-hour instants of a Belgian calendar day, in UTC."""
    start = datetime.fromisoformat(date).replace(tzinfo=ZoneInfo("Europe/Brussels"))
    end = start + timedelta(days=1)
    out, t = [], start
    while t < end:
        t += STEP
        out.append(t.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ"))
    return out


def frame(conn, after: str, upto: str, lang: str = "en") -> dict:
    """What became public in (after, upto]: price quarters and record lines. Nothing later is read (E1)."""
    quarters = {}
    for table in reversed(PRICES):  # the validated value wins when both exist
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchone():
            quarters |= {r["datetime"]: dict(r) for r in conn.execute(
                f"SELECT datetime, imbalanceprice AS price, systemimbalance AS imbalance, visible_from FROM {table} "
                "WHERE visible_from > ? AND visible_from <= ?", (after, upto))}
    prices = [quarters[k] for k in sorted(quarters)]
    facts = dbm.visible(conn, upto, f"visible_from > ? AND ({KINDS} OR kind = 'quote')", (after,))
    assert all(x["visible_from"] <= upto for x in prices + facts), "replay read data published after its instant"
    items = []
    for f in reversed(facts):  # oldest first
        it = quote_item(f, lang) if f["kind"] == "quote" else line(conn, f, lang)
        if not it:
            continue
        p = f["payload"]
        items.append({"at": f["visible_from"], "time": hm(f["visible_from"]), "kind": it.line.kind,
                      "text": it.line.text, "source": it.line.source and it.line.source.title,
                      "url": it.line.source and it.line.source.url,
                      "alert": p.get("template") == "outage" and p.get("lost_mw", 0) >= ALERT_MW})
    return {"at": upto, "time": hm(upto),
            "prices": [{"at": x["datetime"], "time": hm(x["datetime"]), "price": x["price"],
                        "imbalance": x["imbalance"], "text": f"{eur(x['price'], lang)}, {mw(x['imbalance'], lang)}"}
                       for x in prices if x["price"] is not None],
            "items": items}


def frames(conn, date: str, lang: str = "en"):
    prev = instants(date)[0]
    prev = (datetime.fromisoformat(prev.replace("Z", "+00:00")) - STEP).strftime("%Y-%m-%dT%H:%M:%SZ")
    for t in instants(date):
        yield frame(conn, prev, t, lang)
        prev = t


def main(date: str) -> None:
    conn = dbm.connect()
    print(f"Replay of {date} (Belgian time). {APPROXIMATION}")
    for f in frames(conn, date):
        for x in f["items"]:
            print(f"{x['time']}  {'ALERT ' if x['alert'] else ''}{x['text']}")
        for x in f["prices"]:
            print(f"{f['time']}  quarter-hour of {x['time']}: {x['text']}")
