"""Question type "figure" (Q7): one number, count, ranking or trend from market data, computed by code."""
import bisect
import os
import re
from datetime import timedelta

from onrecord.answer import Line, Searched, Source
from onrecord.collect import elia, sources
from onrecord.facts.events import api, iso, ts
from onrecord.questions import HISTORY_START, Candidates, Item
from onrecord.render import day, eur, hm, mw, num, t, when, word

HOURS = re.compile(r"(\d{1,2})\s*(?:h\b|hours?|heures?|uur|stunden?)", re.I)
OUTLOOK_HOURS, FORECASTS = 6, {"ods002_da": "fc_load", "ods086_da": "fc_wind", "ods210_da": "fc_solar"}


def spike_risk(conn, lang: str, as_of: str) -> Item:
    """The latest live score of the spike model (P1), ranked against its 2026 test, with its measured hit rate."""
    from onrecord.facts import alerts

    has = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'spike_score'").fetchone()
    s = has and conn.execute("SELECT at, risk, scored_at FROM spike_score WHERE scored_at <= ? ORDER BY at DESC "
                             "LIMIT 1", (as_of,)).fetchone()
    if not s:
        text, allowed = t(lang, "figure_spike_none")
        return Item(Line(kind="absence", text=text), allowed, [], source_name="ods162")
    m = alerts.model()
    text, allowed = t(lang, "figure_spike_risk", quarter=when(s["at"], lang),
                      minutes=num(15 * alerts.proof().AHEAD, lang),
                      alert_from=num(95, lang),  # train(): an alert is among the 5% riskiest of the test
                      rank=num(max(0, bisect.bisect_left(m["ranks"], s["risk"]) - 1), lang),
                      test_from=day(m["test_from"], lang), test_to=day(m["test_to"], lang),
                      precision=num(100 * m["precision"], lang), threshold=eur(m["threshold"], lang),
                      baseline=num(100 * m["baseline"], lang))
    src = Source("Scoreboard (ours)", os.environ.get("PUBLIC_URL", "") + "/scoreboard", s["scored_at"], s["scored_at"])
    return Item(Line(kind="fact", text=text, source=src), allowed, [], source_name="ods162")


def forecast(conn, ds: str, lang: str, start: str, end: str, as_of: str) -> Item:
    """One series of Elia's most recent forecast over the window, as known at as_of, with the query that returns it."""
    cfg, what = elia.DATASETS[ds], word(lang, FORECASTS[ds])
    has = conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (f"elia_{ds}",)).fetchone()
    rows = has and conn.execute(f"SELECT datetime, mostrecentforecast v, first_seen FROM elia_{ds} WHERE datetime >= ? "
                                "AND datetime < ? AND first_seen <= ? AND mostrecentforecast IS NOT NULL "
                                "ORDER BY datetime",
                                (start, end, as_of)).fetchall()
    span = dict(what=what, start=when(start, lang), end=hm(end))
    if not rows:
        text, allowed = t(lang, "figure_outlook_none", **span)
        return Item(Line(kind="absence", text=text), allowed, [], source_name=ds)
    peak, low = max(rows, key=lambda r: r["v"]), min(r["v"] for r in rows)
    text, allowed = t(lang, "figure_outlook", **span, low=mw(low, lang), high=mw(peak["v"], lang),
                      peak=hm(peak["datetime"])) if round(low) != round(peak["v"]) else \
        t(lang, "figure_outlook_flat", **span, value=mw(low, lang))  # solar at night: "0 MW throughout"
    where = " and ".join([f"datetime >= date'{start}' and datetime < date'{end}'"] + [cfg["where"]] * ("where" in cfg))
    query = api(cfg["api"], where, cfg["select"]) + "&limit=100" + "&group_by=datetime" * ("group_by" in cfg)
    seen = max(r["first_seen"] for r in rows)
    src = Source(sources()[ds]["title"], f"{elia.PAGE}/{cfg['api']}/", seen, seen)
    return Item(Line(kind="fact", text=text, source=src, query=query), allowed, [], source_name=ds)


def outlook(conn, u: dict, as_of: str) -> list[Item]:
    """The next hours asked (6 if none), from the next quarter-hour: Elia's forecasts, then our spike risk."""
    hours = int(m[1]) if (m := HOURS.search(u.get("question") or "")) else OUTLOOK_HOURS
    now = ts(as_of)
    start = now.replace(second=0, microsecond=0) + timedelta(minutes=-now.minute % 15)
    end = iso(start + timedelta(hours=min(hours, 24)))
    return [forecast(conn, ds, u["language"], iso(start), end, as_of) for ds in FORECASTS] + [
        spike_risk(conn, u["language"], as_of)]


def search(conn, u: dict, as_of: str, profile: str | None) -> Candidates:
    if u.get("metric") == "grid_outlook":
        return Candidates([], Searched(["Elia day-ahead forecasts", "spike model scores"], as_of[:10], as_of[:10],
                                       len(FORECASTS) + 1), extra=outlook(conn, u, as_of))
    if u.get("metric") == "spike_risk":
        return Candidates([], Searched(["spike model scores"], as_of[:10], as_of[:10], 1),
                          extra=[spike_risk(conn, u["language"], as_of)])
    text, allowed = t(u["language"], "figure_none")
    return Candidates([], Searched(["Elia Open Data", "day-ahead prices"], HISTORY_START, as_of[:10], 0),
                      extra=[Item(Line(kind="absence", text=text), allowed, [])])
