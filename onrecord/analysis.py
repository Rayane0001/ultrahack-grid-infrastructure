"""F13 "our analysis": the model reasons freely over the record of a question; code keeps the facts locked.

Reasoning needs no source: mechanisms, incentives, what to do. Facts do. The model writes no quantity here either
(two real figures put together wrongly read as a fact: seen on 9 Dec 2026): a point shows the line that holds it. A
sentence with a quantity, or with a date, a year, an organisation or a person absent from the record, is deleted."""
import json
import re

from onrecord import db as dbm
from onrecord import llm
from onrecord.answer import Answer, Line, Source
from onrecord.collect.elia import PAGE
from onrecord.facts import parties
from onrecord.questions import HISTORY_START, Candidates, Item, match, q5, quote_item
from onrecord.render import day, num, t, word
from onrecord.render.text import MONTHS, NOT_FIGURE
from onrecord.verify import NUMBER, VOCAB, names_person, stray_names

MAX_CHARS, TOPIC_QUOTES, BASIS_CHARS = 60_000, 40, 160
# market words a reasoning may use: they name a mechanism or a rule, not an organisation, and state no fact
DOMAIN = ("PICASSO MARI TERRE IGCC BESS EBGL CACM SOGL REMIT CEP LFC FRCE ACE DSR PPA EV EVs BSPs BRPs TSOs DSOs "
          "CCGT CCGTs OCGT VoLL FRR aFRR mFRR FCR ID DA IDA SDAC SIDC CWE Core Nordic Iberian Baltic")
SENTENCE = re.compile(r"(?<=[.!?])\s+")
DATE, YEAR = re.compile(rf"\d{{1,2}}\.? (?:{MONTHS}) \d{{4}}"), re.compile(r"\b(?:19|20)\d\d\b")
WORD = re.compile(r"[\w&'-]+")
ARTICLE = re.compile(r"\b[IVX]+(?:\.\d+)+")  # "Section II.13.4" names a place in a text: no quantity
# a trend is a fact: stated only on a point resting on a line code counted (backdrop), else deleted (live, 10 Dec)
TREND = re.compile(r"\b(?:trend\w*|tendan\w*|tendenz\w*|increasingly|decreasingly|more and more|fewer and fewer|"
                   r"(?:each|every) year|year after year|year[- ]on[- ]year|steadily|on the rise|rising|falling|"
                   r"growing|declining|widening|narrowing|worsening|"
                   r"(?:has|have) (?:fallen|risen|grown|dropped|declined|increased|decreased)|"
                   r"de plus en plus|de moins en moins|chaque année|d'année en année|en hausse|en baisse|"
                   r"steeds (?:meer|minder)|elk jaar|jaar na jaar|toenemend\w*|afnemend\w*|stijgend\w*|dalend\w*|"
                   r"immer (?:mehr|weniger)|jedes Jahr|von Jahr zu Jahr|zunehmend\w*|abnehmend\w*|steigend\w*|"
                   r"sinkend\w*)\b", re.I)


def backdrop(conn, lang: str, as_of: str) -> list[Item]:
    """The market trend lines, counted by code from the stored events: what "does the market confirm it?" rests on."""
    rows = conn.execute("SELECT substr(day, 1, 4) AS y, direction, coalesce(main_driver, 'none') AS d, count(*) AS n "
                        "FROM event WHERE visible_from <= ? GROUP BY 1, 2, 3 ORDER BY 1", (as_of,)).fetchall()
    if not rows:
        return []
    years, drivers = {}, {}
    for r in rows:
        years.setdefault(r["y"], {"shortfall": 0, "surplus": 0})[r["direction"]] += r["n"]
        drivers[r["d"]] = drivers.get(r["d"], 0) + r["n"]
    per_year = "; ".join(f"{y}: {num(d['shortfall'], lang)} {word(lang, 'shortfall')}, {num(d['surplus'], lang)} "
                         f"{word(lang, 'surplus')}" for y, d in years.items())
    split = ", ".join(f"{word(lang, f'd_{d}')} {num(n, lang)}" for d, n in sorted(drivers.items(), key=lambda x: -x[1]))
    last = conn.execute("SELECT max(day) FROM event WHERE visible_from <= ?", (as_of,)).fetchone()[0]
    src = Source("Elia Open Data ods134, ods202 (our count)", f"{PAGE}/ods134/", last, last)
    out = []
    for key, values in (("trend_days", {"start": day(HISTORY_START, lang), "end": day(last, lang), "years": per_year}),
                        ("trend_drivers", {"drivers": split})):
        text, allowed = t(lang, key, **values)
        out.append(Item(Line(kind="fact", text=text, fact_ids=[key], source=src), allowed, []))
    return out


def record(conn, u: dict, cands: Candidates, lang: str, as_of: str) -> dict[str, Item]:
    """Everything the model reads, by id: every line the question found (with what was not found), every quote of the
    party asked about, the quotes nearest the topic, the market backdrop. The question's own lines come first; the
    whole stops at MAX_CHARS."""
    out = {}
    for i in cands.items:  # Q6's prediction rests on its first quote's id: both lines are read
        if i.line.fact_ids:
            out[f"{i.line.kind}:{i.key}" if i.key in out else i.key] = i
    out |= {f"n{n}": i for n, i in enumerate([*cands.extra, *([cands.reading] if cands.reading else [])], 1)}
    party = u.get("party") and parties.find(conn, u["party"])
    quotes = dbm.visible(conn, as_of, "party_id = ? AND kind = 'quote'", (party["id"],)) if party else []
    quotes += match(conn, u.get("topic") or "", as_of, "f.kind = 'quote'", limit=TOPIC_QUOTES)
    if u.get("topic"):  # a quote of another file says nothing on this one (the same test as Q5 and Q6)
        quotes = list(filter(q5.on_topic(conn, u["topic"], as_of), quotes))
    for f in quotes:
        out.setdefault(f["id"], quote_item(f, lang))
    out |= {i.key: i for i in backdrop(conn, lang, as_of)}
    kept, size = {}, 0
    for key, it in out.items():
        size += len(it.line.text)
        if size > MAX_CHARS:
            break
        kept[key] = it
    return kept


def logged(conn, answer_id) -> Candidates | None:
    """The lines an earlier answer showed, as candidates: what was new then is no longer found as new (Q1)."""
    row = answer_id and conn.execute("SELECT answer FROM answer_log WHERE id = ?", (answer_id,)).fetchone()
    if not row:
        return None
    a = Answer.from_dict(json.loads(row["answer"]))
    return Candidates([Item(line, [line.text], []) for line in a.lines if line.fact_ids], a.searched)


def shown(key: str, it: Item, lang: str) -> dict:
    """A record line as the model reads it: its kind, source and date in front, our English summary behind a quote."""
    s, line = it.line.source, it.line
    head = f"[{line.kind} · {s.title} · {day(s.published, lang)}]" if s else f"[{line.kind}]"
    return {"id": key, "text": f"{head} {line.text}" + (f" (summary: {line.summary})" if line.summary else "")}


def basis(it: Item) -> dict:
    s, text = it.line.source, it.line.text
    cut = text if len(text) <= BASIS_CHARS else text[:BASIS_CHARS].rsplit(" ", 1)[0] + "…"
    return {"kind": it.line.kind, "text": cut, "fact_ids": it.line.fact_ids, "title": s.title if s else None,
            "url": s.url if s else None, "published": s.published if s else None}


def write(conn, question: str, u: dict, cands: Candidates, names: list[str], lang: str, as_of: str, ok):
    """(analysis or None, deleted sentences with their reasons, the model calls' meta, the record lines its points
    rest on). ok(item): the line passes the answer's own checks (V1, V2, V5), asked before it is shown under a point;
    those lines count on the receipt like any line shown."""
    rec = record(conn, u, cands, lang, as_of)
    if not any(it.line.kind != "absence" and not k.startswith("trend_") for k, it in rec.items()):
        return None, [], [], []  # nothing found on the subject: no reasoning on air, the answer says where it looked
    lines = [shown(k, it, lang) for k, it in rec.items()]
    text = " ".join([question, *(x["text"] for x in lines)])
    years, vocab = set(YEAR.findall(text)), {w.lower() for w in WORD.findall(f"{text} {DOMAIN}")}
    # stray_names skips a sentence's first word (any sentence starts with a capital): a party of the table that the
    # record does not name is searched for by name. shortcut: an organisation outside the table, as first word, passes
    absent = [n for n in parties.names(conn) if n not in VOCAB and n.lower() not in text.lower()]
    deleted, metas = [], []

    def keep(passage: str, counted: bool = False) -> str:
        """The passage without the sentences that hold a fact the record does not. counted: it rests on a trend line
        written by code."""
        good = []
        for s in filter(None, (x.strip() for x in SENTENCE.split(passage))):
            bare = ARTICLE.sub(" ", NOT_FIGURE.sub(" ", s))  # without dates, years, unit names, identifiers
            reasons = [f"figure written by the model: {n}" for n in NUMBER.findall(bare)]
            reasons += [f"date not in the record: {d}" for d in DATE.findall(s) if d not in text]
            reasons += [f"year not in the record: {y}" for y in YEAR.findall(s) if y not in years]
            reasons += [f"identifier not in the record: {n}" for n in dict.fromkeys(re.findall(r"\d{3,}", s))
                        if n not in text and n not in YEAR.findall(s)]  # "(B)2899", "ods202": as the record has them
            words = WORD.findall(s)  # a capital inside a word of the record ("iCAROS") starts no new name
            strays = [w for w in stray_names(s, [text, DOMAIN], lang)
                      if not all(x.lower() in vocab for x in words if w in x)]
            strays += [n for n in absent if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", s)]
            reasons += [f"name not in the record: {w}" for w in dict.fromkeys(strays)]
            if names_person(s, names):
                reasons.append("names a person (R7)")
            if not counted and (m := TREND.search(s)):
                reasons.append(f"trend not on a line counted by code: {m[0]}")
            if reasons:
                deleted.append({"fact_ids": [], "text": f"analysis: {s}", "reasons": reasons})
            else:
                good.append(s)
        return " ".join(good)

    for _ in range(2):  # a position deleted whole is asked once more, the model told what was deleted and why
        out = llm.advise(question, lines, lang, [f"{d['text'][10:]} ({'; '.join(d['reasons'])})" for d in deleted])
        metas.append(out.pop("_meta"))
        if position := keep(out["position"]):
            break
    else:  # points without the position they argue for would mislead
        return None, deleted, metas, []
    points, cited = [], {}
    for p in out["points"]:
        if kept := keep(p["text"], any(k.startswith("trend_") for k in p["based_on"])):
            under = {k: rec[k] for k in p["based_on"] if ok(rec[k])}
            cited |= under
            points.append({"kind": p["kind"], "text": kept, "basis": [basis(it) for it in under.values()]})
    return {"position": position, "points": points, "confidence": out["confidence"],
            "least_sure": keep(out["least_sure"]) or None, "model": metas[-1].get("model"), "read": len(rec),
            "deleted": len(deleted)}, deleted, metas, list(cited.values())
