"""The chain of an answer (spec §11): understand → search → choose → verify → answer object."""
import importlib
import json
import re
import time
from datetime import datetime

from onrecord import analysis as analysism
from onrecord import db as dbm
from onrecord import llm, profiles
from onrecord.answer import Answer, Line, Receipt, Searched
from onrecord.collect import sources as collect_sources
from onrecord.collect import stale
from onrecord.facts import parties
from onrecord.questions import Candidates, Item, counts, proof, q1, titled
from onrecord.questions.figure import HORIZON
from onrecord.questions.q3 import NAMED
from onrecord.questions.route import WHY, cue, cues, gap, route, unnamed_file
from onrecord.questions.when import hours_back, impossible, named_day
from onrecord.render import day, labels, num, t, word
from onrecord.render.text import reading as read_back
from onrecord.tags import label as tag_label
from onrecord.tags import profiles as tag_profiles
from onrecord.tags import tag
from onrecord.verify import NUMBER, check_line, dates_ok, model_counts, names_person, quote_ok

MAX_QUESTION = 500
MAX_ITEMS = llm.MAX_ITEMS
DIGEST = re.compile(r"^\s*(?:digest|résumé|resume|samenvatting|zusammenfassung)\s+"
                    r"(daily|weekly|off|stop|now|maintenant|nu|jetzt)\s*$", re.I)
CARD = re.compile(r"^\s*(?:(?:(?:send|give) me )?(?:the )?(?:meeting )?card|(?:envoie[sz]?-moi )?(?:la )?fiche"
                  r"(?: de réunion)?|(?:stuur me )?de (?:vergader)?kaart|(?:schick mir )?die (?:Meeting-)?Karte)\W*$",
                  re.I)  # F16
CHOICE = re.compile(r"^\s*([123])\W*$")  # F15: the reading chosen after an ask back
YES = re.compile(r"^\s*(yes|yes please|y|oui|ja|jawel|graag|bitte|the full brief|full brief|tell me more|more details?|"
                 r"dis-m'en plus|plus de détails|vertel me meer|meer details|erzähl mir mehr|mehr details)\W*$", re.I)
# F13: the question asks for a view, advice, an impact or a what-if; said in few words after an answer, it is about
# that answer's question
ADVICE = re.compile(
    r"\b(?:advi[cs]e|recommend\w*|should (?:we|elia)|what should i (?:do|say|ask|raise|expect|propose)|what if|if we|"
    r"good idea|pros and cons|what do you think|(?:your|our) (?:view|take|opinion|analysis|reading)|"
    r"would be the impact|analysis|"
    r"conseil\w*|recommand\w*|devrions|devrait-on|faut-il|et si|si (?:on|nous)|bonne idée|qu'en pense\w*|"
    r"(?:ton|votre) (?:avis|analyse)|quel serait l'impact|analyse|"
    r"advies|adviseer\w*|aanbevel\w*|aanrad\w*|moeten we|wat als|als we|goed idee|wat denk\w*|(?:uw|jouw) mening|"
    r"empfehl\w*|sollten wir|was wäre,? wenn|wenn wir|gute idee|was denk\w*|einschätzung)\b", re.I)
FOLLOW_UP_WORDS = 6
CARRY_WORDS = 8  # F11: a longer question carries the previous one's company, file or period only if it points back
BACK = re.compile(r"\b(?:they|them|their|ils|elles|leurs?|zij|hun|ihnen)\b", re.I)
BRIEF = ("Q1", "Q2", "Q3", "Q4", "Q5", "Q6")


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
    profile = profile or (urow and (urow["profile"] or _channel_profile(conn, urow["id"])))
    prev = json.loads(urow["last_question"]) if urow and urow["last_question"] else None
    lang = language or (urow and urow["language"]) or "en"
    if not qtype and user and proof.ERROR.search(question) and (gone := proof.failure(conn, user, prev, as_of, lang)):
        u = {"type": "proof", "party": None, "topic": None, "period_from": None, "period_to": None, "language": lang,
             "follow_up": True, "country": "BE", "metric": None, "fuel": None}  # no model call: the journal says it
        return _finish(conn, question, u, lang, as_of, [gone], Candidates([], Searched(["journal"], as_of[:10],
                       as_of[:10], 1)), rejected, meta, timings, t0, channel, profile, urow)
    if CARD.match(question):  # F16: "send me the card" after a company brief
        from onrecord import meeting

        lang = language or (urow and urow["language"]) or "en"
        return (prev and meeting.card(conn, prev["answer"], channel)) or Answer(
            type="card", language=lang, as_of=as_of, lines=[], searched=Searched([], as_of[:10], as_of[:10], 0),
            receipt=Receipt(), notice=t(lang, "card_none")[0])
    advise, only, asked, raw, filed = bool(ADVICE.search(question)), False, question, None, True
    carried = again = False
    if prev and prev.get("choices") and (m := CHOICE.match(question)) and int(m[1]) <= len(prev["choices"]):  # F15
        question, u = prev["question"], prev["choices"][int(m[1]) - 1]
    elif prev and YES.match(question):  # F2: "yes" after an answer returns the full brief
        question, u, brief = prev["question"], {**prev["understood"], "brief": True}, True  # Q1: the whole period
    elif prev and advise and len(question.split()) <= FOLLOW_UP_WORDS:  # F13: the analysis of the previous question
        question, u, only, asked = prev["question"], prev["understood"], True, f"{prev['question']} {question}"
    elif qtype:
        u = {"type": qtype, "party": None, "topic": None, "period_from": None, "period_to": None,
             "language": language or (urow and urow["language"]) or "en", "follow_up": False, "country": "BE",
             "metric": None, "fuel": None, **(given or {})}
    else:
        u = llm.understand(question, as_of, prev and prev["question"])
        meta.append(u.pop("_meta"))
        if u["follow_up"] and prev and (len(question.split()) <= CARRY_WORDS or BACK.search(question)):  # F11: one
            filed = prev["understood"]["type"] in ("Q3", "Q5", "Q6")  # "this proposal" is the file just discussed
            new = {k: v for k, v in u.items() if v is not None and not (k == "type" and v == "other")}
            if filed and prev["understood"].get("topic") and new.get("topic") and not NAMED.search(question) \
                    and not titled(conn, new["topic"], as_of):
                del new["topic"]  # "go-live date?" asks a detail of that file: its words name no other file
            u = {**prev["understood"], **new}  # one level of memory, for a short follow-up only
            u["first"] = prev["understood"].get("first") or prev["question"]  # its words: a price, a market
            carried = True
        else:
            if prev and u.get("party") and u["party"] == prev["understood"].get("party") \
                    and not set(parties.norm(u["party"]).split()) & set(parties.norm(question).split()):
                u = {**u, "party": None}  # the last company leaked into a new question (Engie, jury pass 10 Dec 2026)
            raw = u["type"]
    bad = next((x[:10] for x in (u.get("period_from"), u.get("period_to")) if x and not _instant(x)), None)
    if bad := bad or (not qtype and impossible(question)):  # or read it as another week (dev run, 10 Dec 2026)
        text, allowed = t(u["language"], "no_such_day", day=bad)  # "30 February 2026": the model wrote it as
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
    # F15: the question's own words name another of the brief's questions than the model's reading, before and after
    # the code's rules ("other", a figure, a person or a check are not asked back: their handlers say what they lack)
    if raw and (c := cue(question)) and c not in (raw, u["type"]) and u["type"] in BRIEF:
        lang = language or u["language"]
        return _finish(conn, question, u, lang, as_of, [], Candidates([], Searched([], as_of[:10], as_of[:10], 0)),
                       rejected, meta, timings, t0, channel, profile, urow, notice=t(lang, "clarify")[0],
                       choices=[u, {**u, "type": c}])
    # data we do not collect: said, with where we looked, and nothing else in its place
    if not qtype and u["type"] in ("Q1", "Q2", "figure", "other") and (missing := gap(question)):
        lang = language or u["language"]
        text, allowed = t(lang, missing, sources=num(len(collect_sources()), lang), hours=num(HORIZON, lang))
        return _finish(conn, question, u, lang, as_of, [Item(Line(kind="absence", text=text), allowed, [])],
                       Candidates([], Searched([], as_of[:10], as_of[:10], 0)), rejected, meta, timings, t0, channel,
                       profile, urow, read=t(lang, "read_as", reading=read_back(u, lang))[0])
    if (raw or not filed) and u["type"] in ("Q1", "Q3", "Q4", "Q5", "Q6", "other") and (
            files := unnamed_file(conn, question, profile, as_of)):  # "this proposal": the reader's newest files
        lang = language or u["language"]
        return _finish(conn, question, u, lang, as_of, [], Candidates([], Searched([], as_of[:10], as_of[:10], 0)),
                       rejected, meta, timings, t0, channel, profile, urow, notice=t(lang, "which_file")[0],
                       choices=[{**u, "type": "Q3", "topic": f, "party": None} for f in files])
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
    if not only and u["type"] in ("Q1", "Q2", "figure"):  # negative prices only, or the premise refuted
        cands = counts.negative(conn, {**u, "question": question}, as_of, cands)
    if only and u["type"] == "Q1":  # what was new then is no longer new now: the lines that answer showed
        cands = analysism.logged(conn, prev.get("answer")) or cands
    rejected += cands.rejected
    step("search")

    reading, items = None, cands.items
    limit = cands.limit or MAX_ITEMS
    chosen = [] if only else items if brief or len(items) <= limit else items[:limit] if cands.ordered else None
    # a full-text hit is shown only if the model says it answers
    if u["type"] == "other" and items and not brief and not only:
        chosen = None
    # F11: a follow-up whose search gives the previous card again asks something that card did not answer ("go-live
    # date?", "what concretely changed?": 7 of 9 follow-ups got the same card, testers, 10 Dec 2026): the model picks,
    # among every line found, those that answer it; none: said, never the same card
    if carried and not brief and not only and u["type"] != "proof" and chosen is not None \
            and _shown_before(conn, prev, chosen + cands.extra):
        chosen, again = (None if items else []), True
    if chosen is None:
        out = llm.choose(f"{question} (a follow-up to: {prev['question']})" if carried else question,
                         [{"id": i.key, "text": i.line.text} for i in items])
        meta.append(out.pop("_meta"))
        by_key = {i.key: i for i in items}
        chosen, reading = [by_key[x["fact_id"]] for x in out["lines"]], out["reading"]
        if not chosen and not again:
            chosen = cands.sure[:limit]
        rejected += [{"fact_ids": [r["fact_id"]], "text": f"model chose {r['fact_id']}", "reasons": [r["reason"]]}
                     for r in out["rejected"]]
    step("choose")

    names = names + [i.line.text for i in items]
    extra = [] if only or again else cands.extra + ([cands.reading] if cands.reading else [])
    if again and not chosen:
        text, allowed = t(lang, "follow_up_none", previous=prev["question"])
        extra = [Item(Line(kind="absence", text=text), allowed, [])]
    # unless the handler wrote its own
    if not only and not chosen and not any(i.line.kind in ("absence", "fact", "prediction") for i in extra):
        extra.append(_absence(cands.searched, lang))
    kept = []
    for it in chosen + extra:
        reasons = _reasons(conn, it, names, lang)
        if reasons:
            rejected.append({"fact_ids": it.line.fact_ids, "text": it.line.text, "reasons": reasons})
            continue
        kept.append(it)
        step("verify", it.line)
    if reading and (reasons := check_line(reading, kind="reading", names=names, language=lang) + model_counts(reading)):
        rejected.append({"fact_ids": [], "text": reading, "reasons": reasons})
        reading = None
    written, cited = None, []
    if advise and u["type"] != "proof":  # F13: asked for, so the answer waits for it
        written, deleted, m, cited = analysism.write(conn, asked, u, cands, names, lang, as_of,
                                              lambda it: not _reasons(conn, it, names, lang))
        meta += m
        rejected += deleted
        if cited and all(i.line.kind == "absence" for i in kept):  # "nothing found" is no longer true as shown
            kept = []
        if only and not written and not deleted:  # nothing in the record to reason on: said, with where it looked
            kept.append(_absence(cands.searched, lang))
        step("analysis")

    notice = cands.notice
    if not chosen and u["type"] == "other":  # F7; the model may find none of the items relevant
        notice = t(lang, "not_covered")[0]
        if u.get("market"):
            notice += " " + t(lang, "not_covered_market")[0]
        elif subject := u.get("party") or u.get("topic"):
            notice += " " + t(lang, "offer_collect", topic=subject)[0]
    if len(named) == 1:
        read = t(lang, "profile_read", label=tag_label(tag_profiles()[profile], lang))[0]
        notice = " ".join(filter(None, [read, cands.notice]))  # a handler's notice stays (Q8: the feed's disclaimer)
    elif urow and not profile and (first or u["type"] == "Q1"):  # U7: only Q1 is filtered by profile; said there
        hint = t(lang, "no_profile", profiles=", ".join(tag_profiles()))[0]
        notice = " ".join(filter(None, [t(lang, "first_contact")[0] if first else None, hint, notice]))
    if only:
        notice = t(lang, "analysis_of", question=question)[0]
    if advise and not written and deleted:
        notice = " ".join(filter(None, [notice, t(lang, "analysis_dropped")[0]]))
    if not qtype and not only and (part := left_out(question, u["type"])):  # a second part no handler answers
        notice = " ".join(filter(None, [notice, t(lang, "part_left", part=part)[0]]))
    brief_available = not brief and 0 < len(chosen) < len(items)
    read = None if qtype else t(lang, "read_as", reading=read_back(u, lang, cands.searched))[0]  # F14
    return _finish(conn, question, u, lang, as_of, kept, cands, rejected, meta, timings, t0, channel, profile, urow,
                   notice=notice, reading=reading, brief_available=brief_available, analysis=written, only=only,
                   cited=cited, read=read)


def left_out(question: str, qtype: str) -> str | None:
    """The words of a second part the answer's type does not answer ("… and why?" under a count, "compared to last
    year" under an event): named, never dropped in silence (jury pass, 10 Dec 2026)."""
    if qtype == "figure" and (m := WHY.search(question)):
        return m.group()
    hits = {k: w for k, w in cues(question).items() if (qtype, k) != ("Q3", "Q5")}  # Q3 says who said what
    if len(hits) > 1 and qtype in hits:  # "brief me on Luminus and how will they react to …"
        return next(words for k, words in hits.items() if k != qtype)
    if qtype not in ("figure", "proof") and counts.VERSUS.search(question) and (m := counts.LAST_YEAR.search(question)):
        return m.group()
    return None


def _shown_before(conn, prev: dict, lines: list[Item]) -> bool:
    """Every one of these lines was in the previous answer: the same card again."""
    row = conn.execute("SELECT answer FROM answer_log WHERE id = ?", (prev.get("answer"),)).fetchone()
    before = {x["text"] for x in json.loads(row[0])["lines"]} if row else set()
    return bool(lines) and all(i.line.text in before for i in lines)


def mark_seen(conn, user: str, as_of: str | None, fact_ids) -> None:
    conn.execute("UPDATE user SET last_update = coalesce(?, last_update) WHERE id = ?", (as_of, user))
    conn.executemany("INSERT OR IGNORE INTO seen (user_id, fact_id) VALUES (?, ?)", [(user, f) for f in fact_ids])
    conn.commit()


def _channel_id(uid: str) -> str:
    """A Teams channel thread ('teams:19:…@thread.tacv2;messageid=…'): its channel, where a profile is kept for every
    thread (testers, 10 Dec: 'profile storage' was forgotten in the next thread)."""
    return uid.split(";messageid=")[0]


def _channel_profile(conn, uid: str) -> str | None:
    row = conn.execute("SELECT profile FROM user WHERE id = ?", (_channel_id(uid),)).fetchone()
    return row and row["profile"]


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
        conn.execute("UPDATE user SET profile = ? WHERE id IN (?, ?)", (key, urow["id"], _channel_id(urow["id"])))
        conn.execute("INSERT OR IGNORE INTO user (id, channel, profile) VALUES (?, ?, ?)",
                     (_channel_id(urow["id"]), urow["channel"], key))
        conn.commit()
        notice = t(lang, "profile_set", label=tag_label(tag_profiles()[key], lang))[0]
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
    conn.commit()  # an open write would lock every other visitor out while the model answers
    return conn.execute("SELECT * FROM user WHERE id = ?", (user,)).fetchone()


def _instant(x: str) -> bool:
    try:
        return bool(datetime.fromisoformat(x.replace("Z", "+00:00")))
    except ValueError:
        return False


def _absence(s: Searched, lang: str) -> Item:
    """R4/V8: nothing found, here is where we looked."""
    said = {v["en"]: v[lang] for k, v in labels().items() if k.startswith("src_")}  # FR, NL, DE: no English
    text, allowed = t(lang, "absence_line", sources=", ".join(said.get(x, x) for x in s.sources) or "-",
                      start=day(s.start, lang),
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


# V11: months after which a source of this kind of fact is old; market data has none (its date is the moment it
# describes, and D7 says when its collection stopped)
OLD = {"news": 6, "change": 12, "step": 12, "quote": 24}


def _months(published: str, as_of: str) -> int:
    a, b = datetime.fromisoformat(published[:10]), datetime.fromisoformat(as_of[:10])
    return (b.year - a.year) * 12 + b.month - a.month - (b.day < a.day)


def _finish(conn, question, u, lang, as_of, kept, cands, rejected, meta, timings, t0, channel, profile, urow,
            notice=None, reading=None, brief_available=False, analysis=None, only=False, cited=(), read=None,
            choices=None) -> Answer:
    late = stale(conn, {i.source_name for i in kept if i.source_name})
    dead = {r[0] for r in conn.execute("SELECT url FROM link_check WHERE ok = 0")}
    for it in kept:
        if src := it.line.source:
            src.stale_since = late.get(it.source_name)
            src.dead_link = src.url in dead
            kinds = {f["kind"] for f in it.facts}
            if kinds and "measure" not in kinds and (m := _months(src.published, as_of)) >= 1:  # V11
                it.line.age_months, it.line.old = m, m >= min(OLD[k] for k in kinds)
    shown = list({id(i.line): i for i in [*kept, *cited]}.values())  # F13: a line under a point is a line shown
    receipt = Receipt(
        links_ok=sum(1 for i in shown if i.line.source and not i.line.source.dead_link),
        quotes_verified=sum(1 for i in shown for f in i.facts if f["kind"] == "quote"),
        figures_recomputed=sum(len(NUMBER.findall(a)) for i in shown if i.line.kind != "quote"
                               for a in i.allowed if a in i.line.text),
        lines_rejected=len(rejected), seconds=round(time.monotonic() - t0, 1),
        sources=sorted({i.line.source.title for i in shown if i.line.source}))
    answer = Answer(type="clarify" if choices else u["type"], language=lang, as_of=as_of, lines=[i.line for i in kept],
                    searched=cands.searched,
                    receipt=receipt, reading=reading, brief_available=brief_available,
                    chart=None if only else cands.chart, notice=notice, analysis=analysis, read=read,
                    left_out=cands.left_out, choices=choices and [read_back(c, lang) for c in choices])
    tokens = sum(m.get("input_tokens", 0) + m.get("output_tokens", 0) for m in meta)
    answer.id = conn.execute(
        "INSERT INTO answer_log (at, question, profile, channel, type, facts, rejected, timings, tokens, answer)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)",
        (dbm.now(), question, profile, channel, answer.type, json.dumps([i.line.fact_ids for i in kept]),
         json.dumps(rejected), json.dumps({**timings, "models": meta}), tokens, json.dumps(answer.to_dict()))).lastrowid
    for r in rejected:
        dbm.log(conn, "rejected", r["text"][:200], reasons=r["reasons"])
    if urow:
        if u["type"] != "proof":  # "are you sure?" twice checks the same answer; "yes" still opens its brief
            conn.execute("UPDATE user SET last_question = ? WHERE id = ?",
                         (json.dumps({"question": question, "understood": u, "answer": answer.id,
                                      **({"choices": choices} if choices else {})}), urow["id"]))
        conn.execute("UPDATE user SET language = ? WHERE id = ?", (lang, urow["id"]))
        # U4: last update and shown facts change only with a Q1 answer or a digest
        if u["type"] == "Q1" and not only and not choices:
            # a product named, or a look back over months: the rest stays new, so the instant does not move
            mark_seen(conn, urow["id"],
                      None if u.get("named") or q1.looking_back(u, as_of) or q1.recent(u, as_of) else as_of,
                      [f for i in kept for f in i.line.fact_ids])
    dbm.log(conn, "said", f"{answer.type} answer on {channel}: {len(kept)} lines, {len(rejected)} rejected")
    return answer
