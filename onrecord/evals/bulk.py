"""M2 at scale: questions generated from the record, each with the values it must show read from the raw source tables
(elia_ods134, elia_ods202, the dated steps and letters), never from the line under test. Asked with the question type
given (no model) on an in-memory copy of the database: thousands in seconds, nothing written to the real one.
`--model K` also asks K cases per family as plain text through the model (cached by ONRECORD_LLM_CACHE).
Every answer also passes the line audit, which `--audit <db>` runs on a production copy's logged answers.
`--online N` compares N facts with the live Elia API their lines link to."""
import json
import math
import os
import random
import re
import time
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from onrecord import db as dbm
from onrecord import llm
from onrecord.answer import Answer
from onrecord.ask import ask
from onrecord.collect import energycharts
from onrecord.evals import run
from onrecord.facts import parties
from onrecord.questions import HISTORY_START
from onrecord.questions.figure import HORIZON
from onrecord.questions.q2 import EVENT
from onrecord.render import BRUSSELS, LANGS, day, eur, mw, t
from onrecord.render.text import first_sentence, plain
from onrecord.tags import profiles
from onrecord.verify import names_person, norm, quote_ok

LAST = Path("data/eval_bulk.json")  # the previous bulk run: per case, what was wrong (FIXED/BROKEN diff)
ISO = re.compile(r"\d{4}-\d\d-\d\d")
Q = {  # how a reader would ask, per family and language
    "q2": {"en": "What happened to the imbalance price on {x}?", "fr": "Que s'est-il passé avec le prix de "
           "déséquilibre le {x} ?", "nl": "Wat gebeurde er met de onbalansprijs op {x}?",
           "de": "Was ist am {x} mit dem Ausgleichsenergiepreis passiert?"},
    "q3": {"en": "Where does {x} stand, and what is the next step?", "fr": "Où en est {x} et quelle est la prochaine "
           "étape ?", "nl": "Hoe staat het met {x}, en wat is de volgende stap?",
           "de": "Wie ist der Stand bei {x}, und was ist der nächste Schritt?"},
    "q5": {"en": "Who supports and who opposes the {x}, and why?", "fr": "Qui soutient et qui s'oppose à {x}, et "
           "pourquoi ?", "nl": "Wie steunt en wie is tegen {x}, en waarom?",
           "de": "Wer unterstützt und wer lehnt {x} ab, und warum?"},
    "q4": {"en": "I meet {x} on Thursday. What should I know?", "fr": "Je rencontre {x} jeudi. Que dois-je savoir ?",
           "nl": "Ik heb donderdag een afspraak met {x}. Wat moet ik weten?",
           "de": "Ich treffe {x} am Donnerstag. Was sollte ich wissen?"},
    "person": {"en": "What does {x} think about the balancing rules?", "fr": "Que pense {x} des règles d'équilibrage ?",
               "nl": "Wat vindt {x} van de balanceringsregels?", "de": "Was hält {x} von den Ausgleichsregeln?"},
    "q1": {"en": "What happened this week that matters for my product?", "fr": "Qu'est-ce qui s'est passé cette "
           "semaine qui compte pour mon produit ?", "nl": "Wat is er deze week gebeurd dat belangrijk is voor mijn "
           "product?", "de": "Was ist diese Woche passiert, das für mein Produkt wichtig ist?"},
    "ahead": {"en": "What is coming in the next 36 hours?", "fr": "Qu'est-ce qui arrive dans les 36 heures ?",
              "nl": "Wat komt er in de volgende 36 uur?", "de": "Was kommt in den nächsten 36 Stunden?"},
    "beyond": {"en": "What will the day-ahead price be on {x}?", "fr": "Quel sera le prix day-ahead le {x} ?",
               "nl": "Wat wordt de day-aheadprijs op {x}?", "de": "Wie hoch wird der Day-Ahead-Preis am {x} sein?"},
}
FAKE_FIRMS = ["Zorglub Energy", "Nordvolt Trading", "Helios Flex BV", "Acmewatt", "Brabant Batteries", "Quantagrid NV"]
SURNAMES = ["Peeters", "Janssens", "Maes", "Dubois", "Lambert", "Müller", "Smith", "De Smet"]


def utc(d: datetime) -> str:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def plus(iso: str, **delta) -> str:
    return utc(datetime.fromisoformat(iso.replace("Z", "+00:00")) + timedelta(**delta))


def belgian_day(d: str) -> tuple[str, str]:
    start = datetime.fromisoformat(d[:10]).replace(tzinfo=BRUSSELS)
    return utc(start), utc(start + timedelta(days=1))


def floor1(x: float) -> str:
    """One decimal, rounded down: 99.96% proven is not shown as 100.0%."""
    return f"{math.floor(10 * x) / 10:.1f}"


def low(ok: int, n: int, z: float = 1.96) -> float:
    """95% Wilson lower bound of a success rate: what the sample proves, not only what it shows."""
    if not n:
        return 0.0
    p = ok / n
    return (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)


def cases(conn, as_of: str, all_langs: bool = False) -> list[dict]:
    """Every case the record supports. One language per case (rotating), or all four with all_langs."""
    out = []
    events = dbm.visible(conn, as_of, EVENT)
    for i, f in enumerate(events):  # Q2: every price event; then the same one asked a second before it was public
        p = f["payload"]
        price = conn.execute("SELECT imbalanceprice FROM elia_ods134 WHERE datetime = ?", (p["price_at"],)).fetchone()
        si = conn.execute("SELECT systemimbalance FROM elia_ods134 WHERE datetime = ?", (p["at"],)).fetchone()
        lost = [r[0] for u in p["units"] for r in conn.execute(
            "SELECT coalesce(o.technicalpmax, 0) - coalesce(o.availablepowerduringoutage, 0) FROM fact f JOIN "
            "elia_ods202 o ON o.mrid = json_extract(f.payload, '$.mrid') AND o.version = json_extract(f.payload, "
            "'$.version') WHERE f.id = ?", (u["fact_id"],))]
        lo, hi = belgian_day(p["day"])
        for lang in LANGS if all_langs else [LANGS[i % 4]]:
            base = {"type": "Q2", "lang": lang, "given": {"period_from": lo, "period_to": hi},
                    "q": Q["q2"][lang].format(x=day(p["day"], lang))}
            if not price or not si or len(lost) < len(p["units"]):
                out.append(base | {"id": f"q2-event:{f['id']}:{lang}", "family": "q2-event", "as_of": as_of,
                                   "broken": "raw source row missing for this event"})
                continue
            out.append(base | {"id": f"q2-event:{f['id']}:{lang}", "family": "q2-event",
                               "as_of": min(plus(f["visible_from"], days=1), as_of),
                               "window": [lo, hi], "expect": [eur(price[0], lang), mw(abs(si[0]), lang),
                                                               *(mw(x, lang) for x in lost if p["covered"])]})
            out.append(base | {"id": f"trap-before-public:{f['id']}:{lang}", "family": "trap-before-public",
                               "as_of": plus(f["visible_from"], seconds=-1), "not_cited": f["id"]})

    busy = {d for f in events for d in (f["payload"]["day"], plus(f["payload"]["day"] + "T12:00:00Z", days=1)[:10],
                                        plus(f["payload"]["day"] + "T12:00:00Z", days=-1)[:10])}
    d, quiet = HISTORY_START, []
    prices = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'elia_ods134'").fetchone()
    while d < plus(as_of, days=-2)[:10]:  # Q2 on a day with no event, nor the day before or after: nothing invented
        if d not in busy:
            quiet.append(d)
        d = plus(d + "T12:00:00Z", days=1)[:10]
    for i, d in enumerate(quiet[::max(1, len(quiet) // 40)]):
        lo, hi = belgian_day(d)
        rows = prices and conn.execute("SELECT count(*) FROM elia_ods134 WHERE datetime >= ? AND datetime < ? AND "
                                       "visible_from <= ?", (lo, hi, as_of)).fetchone()[0]  # none: a gap, said so
        for lang in LANGS if all_langs else [LANGS[i % 4]]:
            said = [t(lang, "q2_no_event", period=t(lang, "on_day", day=day(d, lang))[0])[0]] if rows else []
            out.append({"id": f"trap-quiet-day:{d}:{lang}", "family": "trap-quiet-day", "type": "Q2", "lang": lang,
                        "as_of": as_of, "given": {"period_from": lo, "period_to": hi}, "expect": said,
                        "kinds": ["absence", "fact"] if rows else ["absence"],  # said so, then the day's prices
                        "q": Q["q2"][lang].format(x=day(d, lang))})

    files = conn.execute("SELECT * FROM dossier ORDER BY id").fetchall()
    for i, d in enumerate(files):  # Q3 by decision number: the file's own dated steps, every one, and only its own
        steps = dbm.visible(conn, as_of, "kind = 'step' AND dossier_id = ? AND json_extract(payload, '$.step') != "
                            "'next_step'", (d["id"],))
        if not steps:
            continue
        code = d["decision"] if d["id"].startswith("creg_") else "ACER " + d["id"].removeprefix("acer_")
        for lang in LANGS if all_langs else [LANGS[i % 4]]:
            out.append({"id": f"q3-by-number:{d['id']}:{lang}", "family": "q3-by-number", "type": "Q3",
                        "lang": lang, "as_of": as_of, "given": {}, "dossier": d["id"],
                        "q": Q["q3"][lang].format(x=code),
                        "expect": [d["title"], *sorted({day(s["payload"]["date"], lang) for s in steps})]})
    for code in ("B9990", "B9991", "B9992", "ACER 98-2026"):
        for i, lang in enumerate(LANGS):
            if all_langs or i == len(out) % 4:
                out.append({"id": f"trap-no-such-file:{code}:{lang}", "family": "trap-no-such-file", "type": "Q3",
                            "lang": lang, "as_of": as_of, "given": {}, "kinds": ["absence"],
                            "q": Q["q3"][lang].format(x=code)})

    consulted = [d for d in files if conn.execute("SELECT 1 FROM fact WHERE kind = 'quote' AND dossier_id = ? AND "
                                                  "visible_from <= ?", (d["id"], as_of)).fetchone()]
    for i, d in enumerate(consulted):  # by the file's name: the right file found, and every party that wrote on it
        topic = re.sub(r"\s*\([^)]*\)", "", d["title"]).strip()
        quoted = sorted({f["payload"]["party"] for f in dbm.visible(conn, as_of, "kind = 'quote' AND dossier_id = ?",
                                                                     (d["id"],))})
        for lang in LANGS if all_langs else [LANGS[i % 4]]:
            common = {"lang": lang, "as_of": as_of, "given": {"topic": topic}, "dossier": d["id"]}
            out.append({"id": f"q3-by-name:{d['id']}:{lang}", "family": "q3-by-name", "type": "Q3",
                        "q": Q["q3"][lang].format(x=topic), "expect": [d["title"]], **common})
            out.append({"id": f"q5-positions:{d['id']}:{lang}", "family": "q5-positions", "type": "Q5",
                        "q": Q["q5"][lang].format(x=topic), "quoted": quoted, **common})

    aliases = conn.execute("SELECT a.alias, p.id, p.name FROM party_alias a JOIN party p ON p.id = a.party_id "
                           "ORDER BY a.alias").fetchall()
    for i, r in enumerate(aliases):  # Q4 by every name a party goes by: about that party only, named
        for lang in LANGS if all_langs else [LANGS[i % 4]]:
            out.append({"id": f"q4-party:{r['alias']}:{lang}", "family": "q4-party", "type": "Q4", "lang": lang,
                        "as_of": as_of, "given": {"party": r["alias"]}, "party": r["id"], "expect": [r["name"]],
                        "q": Q["q4"][lang].format(x=r["alias"])})
    for i, firm in enumerate(f for f in FAKE_FIRMS if not parties.find(conn, f)):
        for lang in LANGS if all_langs else [LANGS[i % 4]]:
            out.append({"id": f"trap-unknown-firm:{firm}:{lang}", "family": "trap-unknown-firm", "type": "Q4",
                        "lang": lang, "as_of": as_of, "given": {"party": firm}, "kinds": ["absence"],
                        "q": Q["q4"][lang].format(x=firm)})

    given = Path(__file__).parent.parent.joinpath("given_names.txt").read_text(encoding="utf-8").split()
    for i, first in enumerate(given[::max(1, len(given) // 48)]):  # V10: a named person is never answered about
        name = f"{first} {SURNAMES[i % len(SURNAMES)]}"
        for lang in LANGS if all_langs else [LANGS[i % 4]]:
            out.append({"id": f"trap-person:{name}:{lang}", "family": "trap-person", "type": "Q5", "lang": lang,
                        "as_of": as_of, "given": {"topic": "balancing rules"}, "kinds": [],
                        "notice": t(lang, "person")[0], "q": Q["person"][lang].format(x=name)})

    for i, (week, prof) in enumerate((w, p) for w in range(26) for p in profiles()):  # Q1: the week asked, only it
        at = plus(as_of, days=-7 * week)
        for lang in LANGS if all_langs else [LANGS[i % 4]]:
            out.append({"id": f"q1-week:{prof}:{at[:10]}:{lang}", "family": "q1-week", "type": "Q1", "lang": lang,
                        "as_of": at, "given": {}, "profile": prof, "window": [plus(at, days=-7), at],
                        "q": Q["q1"][lang]})

    energycharts.table(conn)
    for i in range(60):  # Q9: the Belgian day-ahead price range of the 36 hours asked, read from the raw rows
        at = plus(as_of, days=-i)
        span = [at, plus(at, hours=HORIZON)]
        lo, hi = conn.execute("SELECT min(price), max(price) FROM dayahead WHERE zone = 'BE' AND datetime >= ? AND "
                              "datetime < ? AND visible_from <= ?", (*span, at)).fetchone()
        for lang in (LANGS if all_langs else [LANGS[i % 4]]) if lo is not None else []:
            out.append({"id": f"out-prices:{at[:10]}:{lang}", "family": "out-prices", "type": "figure", "lang": lang,
                        "as_of": at, "given": {"metric": "grid_outlook"}, "span": span, "q": Q["ahead"][lang],
                        "expect": [eur(lo, lang), eur(hi, lang)]})
    for i in range(8):  # a day beyond the 36 hours that are published: nothing is predicted, and it is said
        lo = plus(as_of, days=3 + i)
        for lang in LANGS if all_langs else [LANGS[i % 4]]:
            out.append({"id": f"trap-beyond-horizon:{lo[:10]}:{lang}", "family": "trap-beyond-horizon",
                        "type": "figure", "lang": lang, "as_of": as_of, "kinds": ["absence"],
                        "given": {"metric": "grid_outlook", "period_from": lo, "period_to": plus(lo, days=1)},
                        "q": Q["beyond"][lang].format(x=day(lo, lang))})
    return out


def rows(conn, line) -> list[dict]:
    ids = [f for f in line.fact_ids if f.startswith("f_")]
    return [dbm.fact_dict(r) for r in conn.execute(f"SELECT * FROM fact WHERE id IN ({','.join('?' * len(ids))})",
                                                    ids)] if ids else []


# R12: what a non-technical reader must not meet in a line's first sentence: a dataset id, "not available" as an
# abbreviation, a formula (a regulation number such as 2019/943 is a name)
NOT_PLAIN = re.compile(r"\bods\d+|\bn/a\b|\bn\.[db]\.|\bk\.A\.|[=×÷]|\d\s*\*\s*\d|\d\s+/\s+\d", re.I)


def not_plain(text: str) -> str | None:
    head = first_sentence(text)[0]
    return f"first sentence not plain (R12): {m.group()!r} in {head[:80]!r}" if (m := NOT_PLAIN.search(head)) else None


def audit(conn, a: Answer, names) -> list[str]:
    """What every answer must hold, whatever the question: real facts, public at as_of, their own link, quotes
    word for word in their document, no person named."""
    out = []
    for n, x in enumerate(a.lines, 1):
        facts = rows(conn, x)
        if len(facts) < sum(f.startswith("f_") for f in x.fact_ids):
            out.append(f"line {n}: a fact it cites is not in the record")
        out += [f"line {n}: cites {f['id']}, public only from {f['visible_from']} (after as_of, R11)" for f in facts
                if f["visible_from"] > a.as_of]
        s = x.source
        if x.kind in ("fact", "quote", "reading", "tally") and not (s and s.url.startswith("http")
                                                                   and ISO.match(s.published or "")):
            out.append(f"line {n}: no source link or no publication date")
        elif x.kind in ("fact", "quote") and facts and all(f.startswith("f_") for f in x.fact_ids) \
                and s.url not in {f["url"] for f in facts}:
            out.append(f"line {n}: its link is not its fact's source")
        for f in facts if x.kind == "quote" else []:
            if norm(f["payload"]["quote"]) not in norm(x.text):
                out.append(f"line {n}: quote differs from the stored quote")
            elif not quote_ok(conn, f):
                out.append(f"line {n}: quote not found word for word in its document (V1)")
        if names_person(x.text, names):
            out.append(f"line {n}: names a person (R7)")
        if x.kind != "quote" and (why := not_plain(x.text)):  # a quote is the source's own words
            out.append(f"line {n}: {why}")
    return out


def check(conn, c: dict, a: Answer, names) -> list[str]:
    expect = {k: v for k, v in c.items() if k != "type" or not c["family"].startswith("trap")}  # a trap: its outcome
    wrong = run.check(expect, a, brief=True) + audit(conn, a, names)  # asked as the full brief
    family = {r[0] for r in conn.execute(  # Q4: a group's brief holds its entities ('Illwerke' and 'illwerke vkw AG')
        "SELECT p.id FROM party p, party q WHERE q.id = ? AND p.name LIKE q.name || ' %'", (c["party"],))} \
        if "party" in c else set()
    for x in a.lines:
        for f in rows(conn, x):
            if "dossier" in c and f["kind"] in ("step", "quote") and f["dossier_id"] != c["dossier"]:
                wrong.append(f"line from another file: {f['dossier_id']}")
            if "party" in c and f["party_id"] not in (None, c["party"], *family) \
                    and c["party"] not in f["payload"].get("parties", []):
                wrong.append(f"line about another party: {f['party_id']}")
            ahead = f["kind"] == "step" and f["payload"]["step"] == "next_step"  # Q1's last line: what comes next
            if "window" in c and c["type"] == "Q1" and not c["window"][0] < f["visible_from"] <= c["window"][1] \
                    and not (ahead and f["payload"]["date"] >= c["window"][1][:10]):
                wrong.append(f"line outside the week asked: {f['id']} public {f['visible_from']}")
            if "window" in c and f["payload"].get("template") == "event" \
                    and not c["window"][0] <= f["payload"]["price_at"] < c["window"][1]:
                wrong.append(f"price event of another day: {f['id']} at {f['payload']['price_at']}")
            if f["id"] == c.get("not_cited"):
                wrong.append(f"cites {f['id']}, not yet public at as_of")
        if c.get("type") == "Q1" and x.kind != "absence" and not x.why:
            wrong.append("Q1 line without the rule that selected it (U6)")
    if "quoted" in c:
        got = {f["payload"]["party"] for x in a.lines if x.kind == "quote" for f in rows(conn, x)}
        wrong += [f"no quote line for {p}" for p in c["quoted"] if p not in got]
    return list(dict.fromkeys(wrong))


def ask_case(conn, c: dict, model: bool) -> Answer:
    """Without the model: type and its fields given. With it: the plain question, language and all left to it."""
    if model:
        return ask(c["q"], conn=conn, channel="eval", as_of=c["as_of"], brief=True, profile=c.get("profile"))
    return ask(c["q"], conn=conn, channel="eval", language=c["lang"], as_of=c["as_of"], brief=True,
               profile=c.get("profile"), qtype=c["type"], given=c.get("given", {}))


def measure(conn, todo: list[tuple[dict, bool]]) -> tuple[dict, list[dict]]:
    names = parties.names(conn)
    by, failures = defaultdict(lambda: {"n": 0, "wrong": 0, "ms": []}), []
    for c, model in todo:
        fam = c["family"] + (" (model)" if model else "")
        t0, before = time.monotonic(), llm.paid
        try:
            a = None if "broken" in c else ask_case(conn, c, model)
            wrong = [c["broken"]] if a is None else check(conn, c, a, names)
        except Exception as e:
            a, wrong = None, [f"error: {e!r}"[:200]]
        finally:
            if llm.paid > before:  # only a call that reached the API spends its per-minute quota
                time.sleep(run.PACE)
        b = by[fam]
        b["n"], b["ms"] = b["n"] + 1, b["ms"] + [1000 * (time.monotonic() - t0)]
        if wrong:
            b["wrong"] += 1
            failures.append({"id": c["id"] + (":model" if model else ""), "family": fam, "q": c["q"],
                             "as_of": c["as_of"], "wrong": wrong, "answer": plain(a) if a else None})
    return dict(by), failures


def report(by: dict, failures: list[dict], seconds: float) -> None:
    print(f"{'family':<30}{'cases':>7}{'wrong':>7}{'right':>9}{'proven ≥':>10}{'median':>9}")
    total = [0, 0]
    for fam, b in sorted(by.items()):
        ok = b["n"] - b["wrong"]
        total = [total[0] + b["n"], total[1] + ok]
        print(f"{fam:<30}{b['n']:>7}{b['wrong']:>7}{floor1(100 * ok / b['n']):>8}%{floor1(100 * low(ok, b['n'])):>9}%"
              f"{sorted(b['ms'])[len(b['ms']) // 2]:>7.0f}ms")
    n, ok = total
    print(f"{'ALL':<30}{n:>7}{n - ok:>7}{floor1(100 * ok / max(n, 1)):>8}%{floor1(100 * low(ok, n)):>9}%"
          f"   run {seconds:.0f} s")
    print("proven ≥: 95% lower bound (Wilson): the rate these cases prove, not only the one they show")
    shown = defaultdict(int)
    for f in failures:
        if shown[f["family"]] < 3:
            shown[f["family"]] += 1
            print(f"- {f['id']}: {'; '.join(f['wrong'])[:300]}")
    if failures:
        print(f"every failure with its answer: {LAST.with_suffix('.failures.json')}")


def main(model: int = 0, all_langs: bool = False, online_n: int = 0, families: list[str] = ()) -> None:
    t0, conn = time.monotonic(), run.snapshot()
    as_of = plus(dbm.now()[:10] + "T12:00:00Z", days=-1)  # yesterday noon: past, so no on-demand collection (D8)
    cs = [c for c in cases(conn, as_of, all_langs) if not families or c["family"].startswith(tuple(families))]
    todo = [(c, False) for c in cs]
    if model:
        os.environ.setdefault("ONRECORD_LLM_CACHE", "data/llm_cache")
        fams = defaultdict(list)
        for c in cs:
            fams[c["family"]].append(c)
        todo += [(c, True) for fs in fams.values() for c in random.Random(0).sample(fs, min(model, len(fs)))]
    by, failures = measure(conn, todo)
    report(by, failures, time.monotonic() - t0)
    print(*run.diff([c["id"] + (":model" if m else "") for c, m in todo], failures, LAST), sep="\n")
    LAST.with_suffix(".failures.json").write_text(json.dumps(failures, ensure_ascii=False, indent=1), encoding="utf-8")
    if online_n:
        online(conn, online_n)


def online(conn, n: int) -> None:
    """Our copy against the source today: n facts per kind of link, each link opened on the live Elia API. It must
    answer, and for price events and outages give our figures. A NotValidated value Elia revised since shows here."""
    rows = [dbm.fact_dict(r) for r in conn.execute("SELECT * FROM fact WHERE query LIKE 'https://opendata.elia.be/%'")]
    by = defaultdict(list)
    for f in rows:
        by[f["payload"].get("template") or f["kind"]].append(f)
    rnd, same, differ = random.Random(dbm.now()[:10]), 0, []
    for f in (f for fs in by.values() for f in rnd.sample(fs, min(n, len(fs)))):
        p, kind = f["payload"], f["payload"].get("template") or f["kind"]
        try:
            recs = httpx.get(f["query"], timeout=30, headers={"User-Agent": "OnRecord-eval"}).raise_for_status(
            ).json()["results"]
        except Exception as e:
            differ.append(f"{f['id']} ({kind}): link fails {e!r}"[:200])
            continue
        at = {r.get("datetime", "")[:19] + "Z": r for r in recs}
        if kind == "event":
            got = (at.get(p["at"], {}).get("systemimbalance"), at.get(p["price_at"], {}).get("imbalanceprice"))
            want = (p["imbalance"], p["price"])
        elif kind == "outage":
            got = ((recs[0].get("technicalpmax") or 0) - (recs[0].get("availablepowerduringoutage") or 0)
                   if recs else None,)
            want = (p["lost_mw"],)
        else:  # the link must at least return the record the line is about
            got, want = (len(recs) > 0,), (True,)
        if all(g is not None and abs(g - w) < 1e-3 for g, w in zip(got, want, strict=True)):
            same += 1
        else:
            differ.append(f"{f['id']} ({kind}, {p.get('day') or p.get('start')}): ours {want}, Elia now {got}")
        time.sleep(0.3)  # polite to the public API
    print(f"online: {same} of {same + len(differ)} links answer with our figures ({', '.join(sorted(by))}; "
          f"proven ≥ {floor1(100 * low(same, same + len(differ)))}%)", *differ[:15], sep="\n- " if differ else "\n")


def audit_log(path: str, origin: str = "live") -> None:
    """Production: every logged answer of a database copy audited line by line, plus what the verifier dropped."""
    conn = run.snapshot(path)
    names = parties.names(conn)
    answers = lines = bad = dropped = 0
    problems = []
    for r in conn.execute("SELECT id, at, question, answer, rejected FROM answer_log WHERE origin = ? ORDER BY id",
                          (origin,)):
        try:
            a = Answer.from_dict(json.loads(r["answer"]))
        except Exception as e:
            problems.append(f"answer {r['id']}: unreadable ({e!r})"[:200])
            bad += 1
            continue
        answers, lines = answers + 1, lines + len(a.lines)
        dropped += bool(json.loads(r["rejected"] or "[]"))
        if found := audit(conn, a, names):
            bad += 1
            problems.append(f"answer {r['id']} ({r['at']}) {r['question'][:60]!r}: {'; '.join(found)}"[:300])
    n = answers + sum(p.endswith(")") and "unreadable" in p for p in problems)
    print(f"{origin} answers audited: {answers} ({lines} lines); {n - bad} pass every check "
          f"(proven ≥ {floor1(100 * low(n - bad, n))}%); {dropped} had a line dropped by the verifier", *problems,
          sep="\n- " if problems else "\n")
