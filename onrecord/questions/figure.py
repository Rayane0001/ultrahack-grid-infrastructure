"""Question type "figure" (Q7): one number, count, ranking or trend from market data, computed by code."""
import bisect
import os
import re
from datetime import timedelta

from onrecord.answer import Line, Searched, Source
from onrecord.collect import elia, sources
from onrecord.facts.events import api, iso, ts
from onrecord.questions import HISTORY_START, Candidates, Item, counts
from onrecord.render import day, eur, hm, mw, num, t, when, word
from onrecord.render.chart import outlook_chart

HOURS = re.compile(r"(\d{1,2})\s*(?:h\b|hours?|heures?|uur|stunden?)", re.I)
OUTLOOK_HOURS, PRICE_HOURS, FORECASTS = 6, 3, {"ods002_da": "fc_load", "ods086_da": "fc_wind", "ods210_da": "fc_solar"}
HORIZON, DAY_VIEW = 36, 12  # hours: nothing is shown further ahead; from 12 hours on, the day view (Q9)
ALERT_FROM = 95  # alerts.train(): an alert is among the 5% riskiest quarter-hours of the test


def score(conn, as_of: str):
    """The latest spike-risk score computed by as_of (P1), or None."""
    has = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'spike_score'").fetchone()
    return has and conn.execute("SELECT at, risk, scored_at FROM spike_score WHERE scored_at <= ? ORDER BY at DESC "
                                "LIMIT 1", (as_of,)).fetchone()


def rank(m: dict, risk: float) -> int:
    """The share of the test's quarter-hours this risk is above, in percent."""
    return max(0, bisect.bisect_left(m["ranks"], risk) - 1)


def running(s, as_of: str) -> bool:
    """A score says something about now only while the 90 minutes it scored still run."""
    from onrecord.facts import alerts

    return ts(s["at"]) + timedelta(minutes=15 * alerts.proof().AHEAD) > ts(as_of)


def scoreboard(s) -> Source:
    return Source("Scoreboard (ours)", os.environ.get("PUBLIC_URL", "") + "/scoreboard", s["scored_at"], s["scored_at"])


def inputs(conn, lang: str, s) -> tuple[str, list[str]]:
    """The age of what a score read: when it was computed, and when Elia's day-ahead forecasts for its quarter-hour
    were last collected; a forecast that is not stored is named (on 9 Dec 2026 they had not been refreshed since 7)."""
    seen, missing = [], []
    for ds, name in FORECASTS.items():
        has = conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (f"elia_{ds}",)).fetchone()
        r = has and conn.execute(f"SELECT first_seen FROM elia_{ds} WHERE datetime = ? AND dayaheadforecast IS NOT "
                                 "NULL", (s["at"],)).fetchone()
        (seen if r else missing).append(r[0] if r else word(lang, name))
    if missing:
        return t(lang, "figure_spike_inputs_missing", scored=when(s["scored_at"], lang), missing=", ".join(missing))
    return t(lang, "figure_spike_inputs", scored=when(s["scored_at"], lang), seen=when(min(seen), lang))


def spike_risk(conn, lang: str, as_of: str) -> Item:
    """The latest live score of the spike model (P1), ranked against its 2026 test, with its measured hit rate and
    the age of its inputs: a prediction, marked as one (R5)."""
    from onrecord.facts import alerts

    s = score(conn, as_of)
    if not s:
        text, allowed = t(lang, "figure_spike_none")
        return Item(Line(kind="absence", text=text), allowed, [], source_name="ods162")
    m = alerts.model()
    text, allowed = t(lang, "figure_spike_risk", quarter=when(s["at"], lang),
                      minutes=num(15 * alerts.proof().AHEAD, lang),
                      alert_from=num(ALERT_FROM, lang), rank=num(rank(m, s["risk"]), lang),
                      test_from=day(m["test_from"], lang), test_to=day(m["test_to"], lang),
                      precision=num(100 * m["precision"], lang), threshold=eur(m["threshold"], lang),
                      baseline=num(100 * m["baseline"], lang))
    more, origins = inputs(conn, lang, s)
    from onrecord.evals.scoreboard import _alerts

    if (live := _alerts(conn)["spike"])["graded"]:  # measured live, once alerts are graded (P1)
        rate, also = t(lang, "figure_spike_live", since=day(live["since"], lang), right=num(live["right"], lang),
                       graded=num(live["graded"], lang), precision=num(100 * live["right"] / live["graded"], lang))
        more, origins = f"{more} {rate}", origins + also
    return Item(Line(kind="prediction", text=f"{text} {more}", source=scoreboard(s)), allowed + origins, [],
                source_name="ods162")


def forecast_rows(conn, ds: str, start: str, end: str, as_of: str) -> list:
    table = elia.table(conn, ds)  # creates the table, or the column, on a database collected before it existed
    return conn.execute(f"SELECT datetime, mostrecentforecast v, first_seen FROM {table} WHERE datetime >= ? AND "
                        "datetime < ? AND first_seen <= ? AND mostrecentforecast IS NOT NULL ORDER BY datetime",
                        (start, end, as_of)).fetchall()


def forecast(conn, ds: str, lang: str, start: str, end: str, as_of: str, clock=hm) -> Item:
    """One series of Elia's most recent forecast over the window, as known at as_of, with the query that returns it.
    clock writes the end and the peak: the hour alone, or with its day when the window runs past midnight (Q9)."""
    cfg, what = elia.DATASETS[ds], word(lang, FORECASTS[ds])
    rows = forecast_rows(conn, ds, start, end, as_of)
    span = dict(what=what, start=when(start, lang), end=clock(end))
    if not rows:
        text, allowed = t(lang, "figure_outlook_none", **span)
        return Item(Line(kind="absence", text=text), allowed, [], source_name=ds)
    peak, low = max(rows, key=lambda r: r["v"]), min(r["v"] for r in rows)
    text, allowed = t(lang, "figure_outlook", **span, low=mw(low, lang), high=mw(peak["v"], lang),
                      peak=clock(peak["datetime"])) if round(low) != round(peak["v"]) else \
        t(lang, "figure_outlook_flat", **span, value=mw(low, lang))  # solar at night: "0 MW throughout"
    where = " and ".join([f"datetime >= date'{start}' and datetime < date'{end}'"] + [cfg["where"]] * ("where" in cfg))
    query = api(cfg["api"], where, cfg["select"]) + "&limit=100" + "&group_by=datetime" * ("group_by" in cfg)
    seen = max(r["first_seen"] for r in rows)  # rows are replaced at each collection: the forecast's age
    if ts(seen) < ts(as_of) - timedelta(days=1):  # 7-9 Dec 2026: the collection stopped, the old forecast stayed
        old, also = t(lang, "figure_outlook_old", seen=when(seen, lang))
        text, allowed = f"{text} {old}", allowed + also
    src = Source(sources()[ds]["title"], f"{elia.PAGE}/{cfg['api']}/", seen, seen)
    return Item(Line(kind="fact", text=text, source=src, query=query), allowed, [], source_name=ds)


def window(u: dict, as_of: str):
    """(start, end) of what is asked: the hours written in the question, else the period the model read, else 6
    hours; from the next quarter-hour, never past the horizon."""
    now = ts(as_of)
    start = now.replace(second=0, microsecond=0) + timedelta(minutes=-now.minute % 15)
    limit = start + timedelta(hours=HORIZON)
    if m := HOURS.search(u.get("question") or ""):
        return start, min(start + timedelta(hours=int(m[1])), limit)
    if (hi := u.get("period_to")) and hi > as_of:
        return max(start, min(ts(u.get("period_from") or as_of), limit)), min(ts(hi), limit)
    return start, start + timedelta(hours=OUTLOOK_HOURS)


def outlook(conn, u: dict, as_of: str, start, end) -> list[Item]:
    """The window asked: Elia's forecasts, then our spike risk, then tomorrow's risky hours (P9) if one is inside."""
    from onrecord.questions import risky

    return [forecast(conn, ds, u["language"], iso(start), iso(end), as_of) for ds in FORECASTS] + [
        spike_risk(conn, u["language"], as_of)] + risky.lines(conn, u["language"], as_of, iso(start), iso(end), True)[0]


def chart(conn, lang: str, as_of: str, start, end) -> dict | None:
    """Q7's chart: the stored rows behind its lines, the last hours of imbalance price, the 90 minutes scored."""
    from onrecord.facts import alerts

    series = [{"time": r["datetime"], "series": word(lang, FORECASTS[ds]), "mw": r["v"]}
              for ds in FORECASTS for r in forecast_rows(conn, ds, iso(start), iso(end), as_of)]
    prices = [{"time": r[0], "price": r[1]} for r in conn.execute(
        f"SELECT datetime, imbalanceprice FROM {elia.table(conn, 'ods162')} WHERE datetime >= ? AND visible_from <= ?"
        " AND imbalanceprice IS NOT NULL ORDER BY datetime", (iso(ts(as_of) - timedelta(hours=PRICE_HOURS)), as_of))]
    s = score(conn, as_of)
    scored = s and (s["at"], iso(ts(s["at"]) + timedelta(minutes=15 * alerts.proof().AHEAD)))
    if not series and not prices:
        return None
    title = {"text": t(lang, "figure_outlook_chart")[0], "subtitle": [t(lang, k)[0] for k in (
        "figure_outlook_dashed", "figure_outlook_shaded")[:1 + bool(scored)]]}
    return outlook_chart(series, prices, scored or None, lang, title)


def search(conn, u: dict, as_of: str, profile: str | None) -> Candidates:
    if u.get("metric") == "critical_now":
        from onrecord.questions.outlook import critical

        return critical(conn, u, as_of, profile)
    if u.get("metric") in ("capacity_prices", "net_position"):
        from onrecord.questions import netpos, reserves

        return (reserves if u["metric"] == "capacity_prices" else netpos).search(conn, u, as_of)
    if u.get("metric") in counts.METRICS:
        return counts.search(conn, u, as_of)
    lang, limit = u["language"], ts(as_of) + timedelta(hours=HORIZON)
    if (lo := u.get("period_from")) and ts(lo) > limit:  # R4: nothing is predicted beyond what is published
        text, allowed = t(lang, "figure_beyond", hours=num(HORIZON, lang), limit=when(iso(limit), lang))
        return Candidates([], Searched(["Elia day-ahead forecasts", "day-ahead prices"], as_of[:10], as_of[:10], 0),
                          extra=[Item(Line(kind="absence", text=text), allowed, [])])
    if u.get("metric") == "grid_outlook":
        start, end = window(u, as_of)
        if end - start >= timedelta(hours=DAY_VIEW):
            from onrecord.questions.outlook import ahead

            return ahead(conn, u, as_of, start, end)
        return Candidates([], Searched(["Elia day-ahead forecasts", "spike model scores"], as_of[:10], as_of[:10],
                                       len(FORECASTS) + 1), extra=outlook(conn, u, as_of, start, end),
                          chart=chart(conn, lang, as_of, start, end), notice=u.get("alert"))
    if u.get("metric") == "spike_risk":
        return Candidates([], Searched(["spike model scores"], as_of[:10], as_of[:10], 1),
                          extra=[spike_risk(conn, lang, as_of)], chart=chart(conn, lang, as_of, *window(u, as_of)))
    text, allowed = t(u["language"], "figure_none")
    return Candidates([], Searched(["Elia Open Data", "day-ahead prices"], HISTORY_START, as_of[:10], 0),
                      extra=[Item(Line(kind="absence", text=text), allowed, [])])
