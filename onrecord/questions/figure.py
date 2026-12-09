"""Question type "figure" (Q7): one number, count, ranking or trend from market data, computed by code."""
import bisect
import os

from onrecord.answer import Line, Searched, Source
from onrecord.questions import HISTORY_START, Candidates, Item
from onrecord.render import day, eur, num, t, when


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


def search(conn, u: dict, as_of: str, profile: str | None) -> Candidates:
    if u.get("metric") == "spike_risk":
        return Candidates([], Searched(["spike model scores"], as_of[:10], as_of[:10], 1),
                          extra=[spike_risk(conn, u["language"], as_of)])
    text, allowed = t(u["language"], "figure_none")
    return Candidates([], Searched(["Elia Open Data", "day-ahead prices"], HISTORY_START, as_of[:10], 0),
                      extra=[Item(Line(kind="absence", text=text), allowed, [])])
