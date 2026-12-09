"""The chain of an answer (spec §11): understand → search → choose → verify → answer object."""
import importlib
import json
import re
import time
from datetime import datetime

from onrecord import db as dbm
from onrecord import llm, profiles
from onrecord.answer import Answer, Line, Receipt, Searched
from onrecord.collect import stale
from onrecord.facts import parties
from onrecord.questions import Candidates, Item, q1
from onrecord.questions.route import route
from onrecord.questions.when import hours_back, named_day
from onrecord.render import day, num, t, word
from onrecord.tags import profiles as tag_profiles
from onrecord.tags import tag
from onrecord.verify import NUMBER, check_line, dates_ok, names_person, quote_ok

MAX_QUESTION = 500
MAX_ITEMS = llm.MAX_ITEMS
DIGEST = re.compile(r"^\s*(?:digest|résumé|resume|samenvatting|zusammenfassung)\s+"
                    r"(daily|weekly|off|stop|now|maintenant|nu|jetzt)\s*$", re.I)
YES = re.compile(r"^\s*(yes|yes please|y|oui|ja|jawel|graag|bitte|the full brief|full brief)\W*$", re.I)


def handler(qtype: str):
    return importlib.import_module(f"onrecord.questions.{qtype.lower()}").search


def ask(question: str, *, conn=None, user: str | None = None, channel: str = "cli", profile: str | None = None,
        language: str | None = None, as_of: str | None = None, brief: bool = False, progress=None,
        qtype: str | None = None, given: dict | None = None) -> Answer:
    """user: channel identifier (Teams id, email, cookie). progress(step, line=None) feeds the live page.
    qtype: the question type is known (a digest is Q1, an MCP tool): no model call to understand it; given: its
    party, topic or period."""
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
    first = bool(user) and not conn.execute("SELECT 1 FROM user WHERE id = ?", (user,)).fetchone()
    urow = _user(conn, user, channel)
    if urow and (chosen := _profile_command(conn, question, urow, language)
                 or _digest_command(conn, question, urow, language, as_of)):  # U7, P3
        return chosen
    profile = profile or (urow and urow["profile"])
    prev = json.loads(urow["last_question"]) if urow and urow["last_question"] else None
    if prev and YES.match(question):  # F2: "yes" after an answer returns the full brief
        question, u, brief = prev["question"], prev["understood"], True
    elif qtype:
        u = {"type": qtype, "party": None, "topic": None, "period_from": None, "period_to": None,
             "language": language or (urow and urow["language"]) or "en", "follow_up": False, "country": "BE",
             "metric": None, "fuel": None, **(given or {})}
    else:
        u = llm.understand(question, as_of, prev and prev["question"])
        meta.append(u.pop("_meta"))
        if u["follow_up"] and prev:  # F11: one level of memory
            u = {**prev["understood"], **{k: v for k, v in u.items()
                                           if v is not None and not (k == "type" and v == "other")}}
    if bad := next((x for x in (u.get("period_from"), u.get("period_to")) if x and not _instant(x)), None):
        text, allowed = t(u["language"], "no_such_day", day=bad[:10])  # "30 February 2026": the model wrote it as
        return _finish(conn, question, u, u["language"], as_of, [Item(Line(kind="absence", text=text), allowed, [])],
                       Candidates([], Searched([], as_of[:10], as_of[:10], 0)), rejected, meta, timings, t0, channel,
                       profile, urow)  # asked; it crashed the answer (VM model, dev run of 9 Dec)
    if not qtype and (d := named_day(question, as_of, u["language"])):  # weekdays read by code, in Belgian time
        u = {**u, "period_from": d[0], "period_to": d[1]}
    if not qtype and (h := hours_back(question, as_of)):  # "the last hour" (Q10): read by code, like the weekdays
        u = {**u, "period_from": h[0], "period_to": h[1]}
        if u["type"] == "figure":  # the model read a forecast: what changed in hours already over is what is new
            u = {**u, "type": "Q1", "metric": None, "topic": None}
    if not qtype:
        u = route(conn, u, as_of, question)
    if u["type"] == "proof":  # F12: the checks of the previous answer, all of them
        u, brief = {**u, "answer": prev and prev.get("answer")}, True
    lang = language or u["language"]
    names = parties.names(conn)
    step("understand")

    if u["type"] == "person" or names_person(question, names):  # V10
        return _finish(conn, question, u, lang, as_of, [], Candidates([], Searched([], as_of[:10], as_of[:10], 0)),
                       rejected, meta, timings, t0, channel, profile, urow, notice=t(lang, "person")[0])

    named = tag(question) if u["type"] == "Q1" and not profile else []
    if len(named) == 1:  # "what matters for mFRR?": the question names the product, for this answer only
        profile, u = named[0], {**u, "named": True}
    cands = handler(u["type"])(conn, {**u, "user": user, "question": question}, as_of, profile)
    step("search")

    reading, items = None, cands.items
    limit = cands.limit or MAX_ITEMS
    chosen = items if brief or len(items) <= limit else items[:limit] if cands.ordered else None
    if u["type"] == "other" and items and not brief:  # a full-text hit is shown only if the model says it answers
        chosen = None
    if chosen is None:
        out = llm.choose(question, [{"id": i.key, "text": i.line.text} for i in items])
        meta.append(out.pop("_meta"))
        by_key = {i.key: i for i in items}
        chosen, reading = [by_key[x["fact_id"]] for x in out["lines"]], out["reading"]
        if not chosen and u["type"] in ("Q2", "Q4"):  # every item is the price events or the company asked: the model
            chosen = items[:limit]  # finding none left "nothing found" (the Ringvaart owner's brief; "why were prices
            # high last week?" with its 14,400 EUR/MWh shortfall)
        rejected += [{"fact_ids": [r["fact_id"]], "text": f"model chose {r['fact_id']}", "reasons": [r["reason"]]}
                     for r in out["rejected"]]
    step("choose")

    names = names + [i.line.text for i in items]
    extra = cands.extra + ([cands.reading] if cands.reading else [])
    if not chosen and not any(i.line.kind in ("absence", "fact", "prediction") for i in extra):  # the handler's own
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

    notice = cands.notice
    if not chosen and u["type"] == "other":  # F7; the model may find none of the items relevant
        notice = t(lang, "not_covered")[0]
        if u.get("market"):
            notice += " " + t(lang, "not_covered_market")[0]
        elif subject := u.get("party") or u.get("topic"):
            notice += " " + t(lang, "offer_collect", topic=subject)[0]
    if len(named) == 1:
        read = t(lang, "profile_read", label=tag_profiles()[profile]["label"])[0]
        notice = " ".join(filter(None, [read, cands.notice]))  # a handler's notice stays (Q8: the feed's disclaimer)
    elif urow and not profile and (first or u["type"] == "Q1"):  # U7: only Q1 is filtered by profile; said there
        hint = t(lang, "no_profile", profiles=", ".join(tag_profiles()))[0]
        notice = " ".join(filter(None, [t(lang, "first_contact")[0] if first else None, hint, notice]))
    brief_available = not brief and 0 < len(chosen) < len(items)
    return _finish(conn, question, u, lang, as_of, kept, cands, rejected, meta, timings, t0, channel, profile, urow,
                   notice=notice, reading=reading, brief_available=brief_available)


def mark_seen(conn, user: str, as_of: str | None, fact_ids) -> None:
    conn.execute("UPDATE user SET last_update = coalesce(?, last_update) WHERE id = ?", (as_of, user))
    conn.executemany("INSERT OR IGNORE INTO seen (user_id, fact_id) VALUES (?, ?)", [(user, f) for f in fact_ids])
    conn.commit()


def _profile_command(conn, question, urow, language) -> Answer | None:
    """'profile mFRR' (or a bare product name while none is set) sets the user's profile."""
    lang = language or urow["language"] or "en"
    try:
        key = profiles.command(question, bool(urow["profile"]))
    except ValueError:
        key, notice = None, t(lang, "no_profile", profiles=", ".join(tag_profiles()))[0]
    else:
        if not key:
            return None
        conn.execute("UPDATE user SET profile = ? WHERE id = ?", (key, urow["id"]))
        conn.commit()
        notice = t(lang, "profile_set", label=tag_profiles()[key]["label"])[0]
    dbm.log(conn, "said", f"profile command on {urow['channel']}: {key or 'unknown profile'}")
    return Answer(type="profile", language=lang, as_of=dbm.now(), lines=[],
                  searched=Searched([], dbm.now()[:10], dbm.now()[:10], 0), receipt=Receipt(), notice=notice)


def _digest_command(conn, question, urow, language, as_of) -> Answer | None:
    """'digest daily', 'digest weekly', 'digest off' (P3): the digest is Q1 sent unprompted on this channel.
    'digest now': the digest the 07:00 run would send, as the reply."""
    m = DIGEST.match(question)
    if not m:
        return None
    if m.group(1).lower() in ("now", "maintenant", "nu", "jetzt"):
        from onrecord.surfaces import digest

        return digest.run(conn, dict(urow), as_of)
    lang = language or urow["language"] or "en"
    cadence = {"off": None, "stop": None}.get(m.group(1).lower(), m.group(1).lower())
    conn.execute("UPDATE user SET cadence = ? WHERE id = ?", (cadence, urow["id"]))
    conn.commit()
    dbm.log(conn, "said", f"digest command on {urow['channel']}: {cadence or 'off'}")
    notice = t(lang, "digest_set", cadence=word(lang, f"cadence_{cadence or 'off'}"))[0]
    return Answer(type="digest", language=lang, as_of=dbm.now(), lines=[],
                  searched=Searched([], dbm.now()[:10], dbm.now()[:10], 0), receipt=Receipt(), notice=notice)


def _user(conn, user, channel):
    if not user:
        return None
    conn.execute("INSERT OR IGNORE INTO user (id, channel) VALUES (?, ?)", (user, channel))
    return conn.execute("SELECT * FROM user WHERE id = ?", (user,)).fetchone()


def _instant(x: str) -> bool:
    try:
        return bool(datetime.fromisoformat(x.replace("Z", "+00:00")))
    except ValueError:
        return False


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
        if u["type"] != "proof":  # "are you sure?" twice checks the same answer; "yes" still opens its brief
            conn.execute("UPDATE user SET last_question = ? WHERE id = ?",
                         (json.dumps({"question": question, "understood": u, "answer": answer.id}), urow["id"]))
        conn.execute("UPDATE user SET language = ? WHERE id = ?", (lang, urow["id"]))
        if u["type"] == "Q1":  # U4: last update and shown facts change only with a Q1 answer or a digest
            # a product named, or a look back over months: the rest stays new, so the instant does not move
            mark_seen(conn, urow["id"],
                      None if u.get("named") or q1.looking_back(u, as_of) or q1.recent(u, as_of) else as_of,
                      [f for i in kept for f in i.line.fact_ids])
    dbm.log(conn, "said", f"{u['type']} answer on {channel}: {len(kept)} lines, {len(rejected)} rejected")
    return answer
