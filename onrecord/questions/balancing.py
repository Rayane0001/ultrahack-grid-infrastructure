"""Balancing figures of a past period (Q7, D18), computed by code from Elia's ods134 and ods132, each line with the
Elia query that returns the same figures: alpha and the marginal prices behind an imbalance price, the aFRR and mFRR
volumes activated. Tester 2, 10 Dec 2026: three questions on them got "the record lacks SI, MIP and alpha"."""
import re
from datetime import timedelta

from onrecord.answer import Searched
from onrecord.collect import elia, sources
from onrecord.facts.events import api, iso, ts
from onrecord.questions import Candidates, reserves
from onrecord.questions.counts import belgian, fact, none
from onrecord.questions.when import window
from onrecord.render import eur, mw, num, t, when

ALPHA = re.compile(r"\balpha\b|\balfa\b", re.I)
MARGINAL = re.compile(r"\bMIP\b|\bMDP\b|marginal\w* (?:incremental|decremental|price|prix)|prix marginal|"
                      r"incr[ée]mental|d[ée]cr[ée]mental|marginale (?:incrementele |decrementele )?prijs|grenzpreis",
                      re.I)
ACTIVATED = re.compile(r"activat\w*|\bactiv[ée]e?s?\b|geactiveerd\w*|activering\w*|aktivier\w*|abgerufen\w*|"
                       r"\babruf", re.I)
RESERVE = re.compile(r"\b[am]?FRR\b|r[ée]serve|balancing energy|[ée]nergie d'[ée]quilibrage|balanceringsenergie|"
                     r"regelenergie", re.I)
AMOUNT = re.compile(r"volumes?|how (?:much|many)|combien|hoeveel|wie ?viel|\bMW\b|quantit|menge|average|moyen|"
                    r"gemiddeld|durchschnitt|highest|maxim|hoogste|höchste", re.I)
WHY = re.compile(r"\b(?:why|pourquoi|waarom|warum)\b", re.I)
DAYS = 7  # none asked: the week up to now


def asked(question: str) -> list[str]:
    """The balancing figures a question names: alpha, marginal, activated. Not a rule, a decision or a party's view
    on activation ("who supports the FRR activation strategy?"), nor why a price moved (Q2 explains the event)."""
    if WHY.search(question) or reserves.RULES.search(question):
        return []
    return [k for k, hit in (("alpha", ALPHA.search(question)), ("marginal", MARGINAL.search(question)),
                             ("activated", ACTIVATED.search(question) and RESERVE.search(question)
                              and AMOUNT.search(question))) if hit]


def alpha(conn, lang: str, start: str, end: str, as_of: str):
    rows = "FROM elia_ods134 WHERE datetime >= ? AND datetime < ? AND visible_from <= ? AND alpha IS NOT NULL"
    r = conn.execute(f"SELECT count(*) n, sum(alpha != 0) nz, min(datetime) lo, max(datetime) hi, max(visible_from) "
                     f"seen {rows}", (start, end, as_of)).fetchone()
    if not r["n"]:
        return none(lang, "ods134", start, end)
    span = dict(start=when(r["lo"], lang), end=when(r["hi"], lang), n=num(r["n"], lang))
    where = f"datetime >= date'{r['lo']}' and datetime <= date'{r['hi']}'"
    if not r["nz"]:
        text, allowed = t(lang, "bal_alpha_zero", **span)
    else:
        hi = conn.execute(f"SELECT datetime, alpha {rows} ORDER BY alpha DESC, datetime LIMIT 1", (start, end, as_of)
                          ).fetchone()
        text, allowed = t(lang, "bal_alpha", **span, nz=num(r["nz"], lang), high=eur(hi["alpha"], lang),
                          high_at=when(hi["datetime"], lang))
    return fact(text, allowed, "ods134", api("ods134", f"alpha != 0 and {where}",
                                             "count(*) as quarter_hours_alpha_not_zero, max(alpha) as highest")
                + "&limit=1", r["seen"])


def marginal(conn, lang: str, start: str, end: str, as_of: str):
    rows = ("FROM elia_ods134 WHERE datetime >= ? AND datetime < ? AND visible_from <= ? AND marginalincrementalprice "
            "IS NOT NULL AND marginaldecrementalprice IS NOT NULL")
    r = conn.execute(f"SELECT count(*) n, avg(marginalincrementalprice) mip, avg(marginaldecrementalprice) mdp, "
                     f"min(datetime) lo, max(datetime) hi, max(visible_from) seen {rows}", (start, end, as_of)
                     ).fetchone()
    if not r["n"]:
        return none(lang, "ods134", start, end)
    up = conn.execute(f"SELECT datetime, marginalincrementalprice v {rows} ORDER BY v DESC, datetime LIMIT 1",
                      (start, end, as_of)).fetchone()
    down = conn.execute(f"SELECT datetime, marginaldecrementalprice v {rows} ORDER BY v, datetime LIMIT 1",
                        (start, end, as_of)).fetchone()
    text, allowed = t(lang, "bal_marginal", start=when(r["lo"], lang), end=when(r["hi"], lang), n=num(r["n"], lang),
                      mip=eur(r["mip"], lang), mip_high=eur(up["v"], lang), mip_at=when(up["datetime"], lang),
                      mdp=eur(r["mdp"], lang), mdp_low=eur(down["v"], lang), mdp_at=when(down["datetime"], lang))
    where = (f"marginalincrementalprice is not null and marginaldecrementalprice is not null and "
             f"datetime >= date'{r['lo']}' and datetime <= date'{r['hi']}'")
    return fact(text, allowed, "ods134", api(
        "ods134", where, "count(*) as quarter_hours, avg(marginalincrementalprice) as mip_average, "
        "max(marginalincrementalprice) as mip_highest, avg(marginaldecrementalprice) as mdp_average, "
        "min(marginaldecrementalprice) as mdp_lowest") + "&limit=1", r["seen"])


UP, DOWN = "coalesce(mfrrbesaup, 0) + coalesce(mfrrbedaup, 0)", "coalesce(mfrrbesadown, 0) + coalesce(mfrrbedadown, 0)"


def activated(conn, lang: str, start: str, end: str, as_of: str):
    """MW per quarter-hour, as Elia publishes them; mFRR is its scheduled plus its direct activations."""
    elia.table(conn, "ods132")
    rows = "FROM elia_ods132 WHERE datetime >= ? AND datetime < ? AND visible_from <= ? AND afrrbeup IS NOT NULL"
    r = conn.execute(f"SELECT count(*) n, avg(afrrbeup) aup, avg(afrrbedown) adn, avg({UP}) mup, avg({DOWN}) mdn, "
                     f"min(datetime) lo, max(datetime) hi, max(visible_from) seen {rows}", (start, end, as_of)
                     ).fetchone()
    if not r["n"]:
        return none(lang, "ods132", start, end)
    up, down = (conn.execute(f"SELECT datetime, {x} v {rows} ORDER BY v DESC, datetime LIMIT 1", (start, end, as_of)
                             ).fetchone() for x in (UP, DOWN))
    text, allowed = t(lang, "bal_activated", start=when(r["lo"], lang), end=when(r["hi"], lang), n=num(r["n"], lang),
                      aup=mw(r["aup"], lang), mup=mw(r["mup"], lang), mup_high=mw(up["v"], lang),
                      mup_at=when(up["datetime"], lang), adn=mw(r["adn"], lang), mdn=mw(r["mdn"], lang),
                      mdn_high=mw(down["v"], lang), mdn_at=when(down["datetime"], lang))
    where = f"afrrbeup is not null and datetime >= date'{r['lo']}' and datetime <= date'{r['hi']}'"
    return fact(text, allowed, "ods132", api(
        "ods132", where, "count(*) as quarter_hours, avg(afrrbeup) as afrr_up, avg(mfrrbesaup + mfrrbedaup) as "
        "mfrr_up, max(mfrrbesaup + mfrrbedaup) as mfrr_up_highest, avg(afrrbedown) as afrr_down, "
        "avg(mfrrbesadown + mfrrbedadown) as mfrr_down, max(mfrrbesadown + mfrrbedadown) as mfrr_down_highest")
                + "&limit=1", r["seen"])


def search(conn, u: dict, as_of: str) -> Candidates:
    lang, q = u["language"], f"{u.get('first') or ''} {u.get('question') or ''}"
    elia.table(conn, "ods134")  # a database made before alpha was collected: its column exists, empty until then
    end = min(belgian(u.get("period_to")) or as_of, as_of)
    start = belgian(u.get("period_from")) or end
    if ts(end) - ts(start) < timedelta(minutes=15):  # none asked: the week up to now
        start = iso(ts(end) - timedelta(days=DAYS))
    elif ts(end) - ts(start) <= timedelta(hours=25) and (w := window(q, start)):  # "between 19:00 and 20:30"
        start, end = w
    kinds = asked(q) or ["activated"]
    items = [{"alpha": alpha, "marginal": marginal, "activated": activated}[k](conn, lang, start, end, as_of)
             for k in kinds]
    names = list(dict.fromkeys(sources()["ods132" if k == "activated" else "ods134"]["title"] for k in kinds))
    return Candidates([], Searched(names, start[:10], end[:10], 1), extra=items)
