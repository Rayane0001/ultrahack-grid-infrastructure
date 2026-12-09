"""Routing by code after the model's reading: the model's type alone sent a German question to Belgian price events
and "latest news on Luminus" to the general feed (F7)."""
import re

from onrecord.facts import parties
from onrecord.questions import STOP
from onrecord.tags import tag

HOME = ("BE", "EU")
# words that name no subject: "the most impressive event of 2025" is what's new over that year, not a search
GENERIC = set("my our me product products market markets news update updates energy electricity power belgium belgian "
              "week this last recent recently latest thing things anything everything important matters matter "
              "happened new developments today yesterday month year grid balancing event events most biggest big major "
              "key main top notable impressive remarkable significant".split())


def route(conn, u: dict, as_of: str) -> dict:
    """Another market: only what the record holds on it ("other", market set). What's new about a company: its brief
    (a regulator or TSO stays what's new). What's new on a topic no profile follows: the full-text search. A forecast
    of a period already over is what happened then (the model read "ya eu koi le 20/11/2025" as a grid outlook); "right
    now" (Q8) is not over, even when the model gives the instant asked as the period's end."""
    if u["type"] == "figure" and u.get("period_to") and u["period_to"] <= as_of \
            and u.get("metric") not in ("critical_now", "spike_risk"):  # both are about now, never over
        return {**u, "type": "Q2", "metric": None}
    country = u.get("country") or "BE"  # answers logged before 9 Dec 2026 have no country: they were Belgian
    keeps_party = u["type"] in ("Q4", "Q6") and u.get("party")
    if country not in HOME and not keeps_party:
        return {**u, "type": "other", "market": country}
    if u["type"] == "Q1" and u.get("party"):
        p = parties.find(conn, u["party"])
        if not p or p["type"] not in ("regulator", "TSO"):
            return {**u, "type": "Q4"}
    if u["type"] == "Q1" and u.get("topic") and not tag(u["topic"]) \
            and set(re.findall(r"[^\W\d]+", u["topic"].lower())) - STOP - GENERIC:  # a year is a period
        return {**u, "type": "other"}
    return u
