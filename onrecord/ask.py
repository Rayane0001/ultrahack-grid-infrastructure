"""The chain of an answer (spec §11): understand → search → choose → verify → answer object."""
import importlib
import json
import re
import time
from datetime import datetime

from onrecord import db as dbm
from onrecord import llm
from onrecord.answer import Answer, Line, Receipt, Searched
from onrecord.collect import stale
from onrecord.facts import parties
from onrecord.questions import Candidates, Item
from onrecord.render import day, num, t
from onrecord.verify import NUMBER, check_line, dates_ok, names_person, quote_ok

MAX_QUESTION = 500
MAX_ITEMS = llm.MAX_ITEMS
YES = re.compile(r"^\s*(yes|yes please|y|oui|ja|jawel|graag|bitte|the full brief|full brief)\W*$", re.I)


def handler(qtype: str):
    return importlib.import_module(f"onrecord.questions.{qtype.lower()}").search


def ask(question: str, *, conn=None, user: str | None = None, channel: str = "cli", profile: str | None = None,
        language: str | None = None, as_of: str | None = None, brief: bool = False, progress=None) -> Answer:
    """user: channel identifier (Teams id, email, cookie). progress(step, line=None) feeds the live page."""
    t0, timings, meta, rejected = time.monotonic(), {}, [], []

    def step(name, line=None):
        timings[name] = round(time.monotonic() - t0, 2)
        if progress:
            progress(name, line)

    conn = conn or dbm.connect()
    as_of = as_of or dbm.now()
    question = " ".join(question.split())
    if not question or len(question) > MAX_QUESTION:
        raise ValueError(f"question must be 1 to {MAX_QUESTION} characters")
    urow = _user(conn, user, channel)
    profile = profile or (urow and urow["profile"])
    prev = json.loads(urow["last_question"]) if urow and urow["last_question"] else None
    if prev and YES.match(question):  # F2: "yes" after an answer returns the full brief
        question, u, brief = prev["question"], prev["understood"], True
    else:
        u = llm.understand(question, as_of, prev and prev["question"])
        meta.append(u.pop("_meta"))
        if u["follow_up"] and prev:  # F11: one level of memory
            u = {**prev["understood"], **{k: v for k, v in u.items()
                                           if v is not None and not (k == "type" and v == "other")}}
    lang = language or u["language"]
    names = parties.names(conn)
    step("understand")

    if u["type"] == "person" or names_person(question, names):  # V10
        return _finish(conn, question, u, lang, as_of, [], Candidates([], Searched([], as_of[:10], as_of[:10], 0)),
                       rejected, meta, timings, t0, channel, profile, urow, notice=t(lang, "person")[0])

    cands = handler(u["type"])(conn, u, as_of, profile)
    step("search")

    reading, items = None, cands.items
    chosen = items if brief or len(items) <= MAX_ITEMS else None
    if chosen is None:
        out = llm.choose(question, [{"id": i.key, "text": i.line.text} for i in items])
        meta.append(out.pop("_meta"))
        by_key = {i.key: i for i in items}
        chosen, reading = [by_key[x["fact_id"]] for x in out["lines"]], out["reading"]
        rejected += [{"fact_ids": [r["fact_id"]], "text": f"model chose {r['fact_id']}", "reasons": [r["reason"]]}
                     for r in out["rejected"]]
    step("choose")

    names = names + [i.line.text for i in items]
    extra = cands.extra + ([cands.reading] if cands.reading else [])
    if not items:
        extra.append(_absence(cands.searched, lang))
    kept = []
    for it in chosen + extra:
        reasons = _reasons(conn, it, names, lang)
        if reasons:
            rejected.append({"fact_ids": it.line.fact_ids, "text": it.line.text, "reasons": reasons})
            continue
        kept.append(it)
        step("verify", it.line)
    if reading and (reasons := check_line(reading, kind="reading", names=names, language=lang)):
        rejected.append({"fact_ids": [], "text": reading, "reasons": reasons})
        reading = None

    notice = None
    if not items and u["type"] == "other":  # F7
        notice = t(lang, "not_covered")[0]
        if subject := u.get("party") or u.get("topic"):
            notice += " " + t(lang, "offer_collect", topic=subject)[0]
    brief_available = not brief and len(items) > len(chosen)
    return _finish(conn, question, u, lang, as_of, kept, cands, rejected, meta, timings, t0, channel, profile, urow,
                   notice=notice, reading=reading, brief_available=brief_available)


def _user(conn, user, channel):
    if not user:
        return None
    conn.execute("INSERT OR IGNORE INTO user (id, channel) VALUES (?, ?)", (user, channel))
    return conn.execute("SELECT * FROM user WHERE id = ?", (user,)).fetchone()


def _absence(s: Searched, lang: str) -> Item:
    """R4/V8: nothing found, here is where we looked."""
    text, allowed = t(lang, "absence_line", sources=", ".join(s.sources) or "-", start=day(s.start, lang),
                      end=day(s.end, lang), documents=num(s.documents, lang))
    return Item(Line(kind="absence", text=text), allowed, [])


def _reasons(conn, it: Item, names, lang) -> list[str]:
    reasons = check_line(it.line.text, kind=it.line.kind, allowed=it.allowed, names=names, language=lang)
    for f in it.facts:
        if not dates_ok(f):
            reasons.append("missing publication or first-seen date (V5)")
        if f["kind"] == "quote" and not quote_ok(conn, f):
            reasons.append("quote not found word for word (V1)")
    return reasons


def _months(published: str, as_of: str) -> int:
    a, b = datetime.fromisoformat(published[:10]), datetime.fromisoformat(as_of[:10])
    return (b.year - a.year) * 12 + b.month - a.month - (b.day < a.day)


def _finish(conn, question, u, lang, as_of, kept, cands, rejected, meta, timings, t0, channel, profile, urow,
            notice=None, reading=None, brief_available=False) -> Answer:
    late = stale(conn, {i.source_name for i in kept if i.source_name})
    dead = {r[0] for r in conn.execute("SELECT url FROM link_check WHERE ok = 0")}
    for it in kept:
        if src := it.line.source:
            src.stale_since = late.get(it.source_name)
            src.dead_link = src.url in dead
            if (m := _months(src.published, as_of)) > 12:  # F5
                it.line.age_months = m
    receipt = Receipt(
        links_ok=sum(1 for i in kept if i.line.source and not i.line.source.dead_link),
        quotes_verified=sum(1 for i in kept for f in i.facts if f["kind"] == "quote"),
        figures_recomputed=sum(len(NUMBER.findall(a)) for i in kept if i.line.kind != "quote"
                               for a in i.allowed if a in i.line.text),
        lines_rejected=len(rejected), seconds=round(time.monotonic() - t0, 1),
        sources=sorted({i.line.source.title for i in kept if i.line.source}))
    answer = Answer(type=u["type"], language=lang, as_of=as_of, lines=[i.line for i in kept], searched=cands.searched,
                    receipt=receipt, reading=reading, brief_available=brief_available, chart=cands.chart,
                    notice=notice)
    tokens = sum(m.get("input_tokens", 0) + m.get("output_tokens", 0) for m in meta)
    answer.id = conn.execute(
        "INSERT INTO answer_log (at, question, profile, channel, type, facts, rejected, timings, tokens, answer)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)",
        (dbm.now(), question, profile, channel, u["type"], json.dumps([i.line.fact_ids for i in kept]),
         json.dumps(rejected), json.dumps({**timings, "models": meta}), tokens, json.dumps(answer.to_dict()))).lastrowid
    for r in rejected:
        dbm.log(conn, "rejected", r["text"][:200], reasons=r["reasons"])
    if urow:
        conn.execute("UPDATE user SET last_question = ? WHERE id = ?",
                     (json.dumps({"question": question, "understood": u}), urow["id"]))
    dbm.log(conn, "said", f"{u['type']} answer on {channel}: {len(kept)} lines, {len(rejected)} rejected")
    return answer
