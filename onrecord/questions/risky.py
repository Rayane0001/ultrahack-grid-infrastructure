"""Tomorrow's risky hours in the day view (P9): the stored forecast of each Belgian day the window touches, a
prediction marked as one, with its measured hit rate and, once hours are graded, its live one."""
from datetime import timedelta

from onrecord.answer import Line
from onrecord.facts import risky_hours
from onrecord.facts.events import iso, ts
from onrecord.questions import Item, figure
from onrecord.render import day, eur, hm, num, t, when, word


def spans(hours: list[str]) -> list[tuple[str, str]]:
    """Consecutive hour starts merged into (start, end) spans."""
    out = []
    for h in hours:
        if out and out[-1][1] == h:
            out[-1] = (out[-1][0], iso(ts(h) + timedelta(hours=1)))
        else:
            out.append((h, iso(ts(h) + timedelta(hours=1))))
    return out


def lines(conn, lang: str, as_of: str, lo: str, hi: str, flagged_only: bool = False) -> tuple[list[Item], list[Item]]:
    """(predictions, the line saying tomorrow's is not decided yet, if it is not). flagged_only: a day only if one of
    its flagged hours overlaps the window (the short outlook, Q7)."""
    local = ts(as_of).astimezone(risky_hours.BRU).date()
    first, last = (ts(x).astimezone(risky_hours.BRU).date() for x in (lo, iso(ts(hi) - timedelta(seconds=1))))
    items, extra = [], []
    for d in (first + timedelta(days=i) for i in range((last - first).days + 1)):
        rows = risky_hours.forecast(conn, d.isoformat(), as_of)
        if not rows:
            if d == local + timedelta(days=1) and not flagged_only:
                text, allowed = t(lang, "risky_later", at=risky_hours.DECIDE.strftime("%H:%M"))
                extra.append(Item(Line(kind="absence", text=text), allowed, []))
            continue
        m, decided = risky_hours.model(), rows[0]["decided_at"]
        common = dict(decided=when(decided, lang), day=day(d.isoformat(), lang), threshold=eur(m["threshold"], lang),
                      test_from=day(m["test_from"], lang), test_to=day(m["test_to"], lang),
                      precision=num(100 * m["right"] / m["alerts"], lang), alerts=num(m["alerts"], lang),
                      baseline=num(100 * m["baseline"] / m["alerts"], lang))
        flagged = [r["hour"] for r in rows if r["flagged"]]
        if flagged_only and not [h for h in flagged if h < hi and iso(ts(h) + timedelta(hours=1)) > lo]:
            continue
        if flagged:
            text, allowed = t(lang, "risky_hours", hours=", ".join(f"{hm(a)}–{hm(b)}" for a, b in spans(flagged)),
                              tz=word(lang, "belgian_time"), **common)
        else:
            top = max(rows, key=lambda r: r["risk"])["hour"]
            text, allowed = t(lang, "risky_hours_none", top=hm(top), tz=word(lang, "belgian_time"), **common)
        if (live := risky_hours.live(conn))["graded"]:
            more, also = t(lang, "risky_live", since=day(live["since"], lang), right=num(live["right"], lang),
                           graded=num(live["graded"], lang))
            text, allowed = f"{text} {more}", allowed + also
        src = figure.scoreboard({"scored_at": decided})
        items.append(Item(Line(kind="prediction", text=text, source=src), allowed, [], source_name="energycharts"))
    return items, extra
