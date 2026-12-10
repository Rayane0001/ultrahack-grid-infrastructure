"""Q3: "Where does this regulatory change stand, what would it mean for us, and what is the next step?" The dated
timeline of the file (CREG or ACER), the next step as written in a source or "not found", who said what, and the
quantified effect when Elia published a simulation (ods212 against ods134)."""
import json
import re
import textwrap

from onrecord import db as dbm
from onrecord import llm
from onrecord.answer import Line, Searched
from onrecord.facts.dossiers import draft, english, timeline
from onrecord.facts.events import api
from onrecord.questions import HISTORY_START, Candidates, Item, item, quote_item, titled
from onrecord.questions.q5 import STANCES, opening
from onrecord.render import day, eur, num, t, word
from onrecord.render.chart import timeline_chart
from onrecord.tags import profiles, tag

FORMULA = re.compile(r"imbalance price|prix de d[ée]s[ée]quilibre|onbalansprijs|Ausgleichsenergiepreis|"
                     r"tarif de d[ée]s[ée]quilibre|imbalance (?:tariff|formula)", re.I)
BOILERPLATE = re.compile(r"^Décision (?:relative|portant sur)(?: à)?(?: la)?(?: demande d’approbation d(?:e|’une))?"
                         r"(?: la)? proposition(?: révisée)?(?: de la SA| d’| de)? ?Elia Transmission Belgium"
                         r"(?: SA| S\.A\.)?|^ACER Decision No ", re.I)  # shorter list for the model, same meaning
ELIA_PAGE = "https://www.elia.be/en/public-consultation"  # for the reader to open: elia.be is never fetched by script
MAX_LATEST = 5  # days
ACER_NO = re.compile(r"^ACER Decision No [\d-]+ (?:on )?(?:the )?")  # its number follows in brackets
GO_LIVE = re.compile(r"go[- ]live|implement|into force", re.I)  # a sentence of Elia's page about when it applies
NAMED = re.compile(r"(?<!\w)\(?B\)?\s?(\d{4})\b|ACER\D{0,15}(\d{1,2})[-/](20\d\d)", re.I)


def dossier(conn, text: str, as_of: str, topic: str | None = None) -> str | None:
    """A decision named in the question (B3047, ACER 13-2026), else the file named by its title, else the file whose
    steps and quotes rank best."""
    if m := NAMED.search(text):
        did = f"creg_B{m.group(1)}" if m.group(1) else f"acer_{int(m.group(2)):02d}-{m.group(3)}"
        return did if conn.execute("SELECT 1 FROM dossier WHERE id = ?", (did,)).fetchone() else None
    if did := titled(conn, topic, as_of):
        return did
    # French titles, questions in any language: full-text ranking picked the files with the most quotes (dev run,
    # 11 of 196 wrong); the model reads the titles, code keeps only an offered id
    files = [{"id": r[0], "date": r[1], "title": BOILERPLATE.sub("", r[2])} for r in conn.execute(
        "SELECT d.id, max(json_extract(f.payload, '$.date')) last, d.title FROM dossier d JOIN fact f ON "
        "f.dossier_id = d.id AND f.kind = 'step' AND f.visible_from <= ? AND json_extract(f.payload, '$.date') <= ? "
        "GROUP BY d.id ORDER BY last DESC", (as_of, as_of[:10]))]  # a step announced for later is not its date
    return llm.pick_file(text, files)[0] if files else None


def search(conn, u: dict, as_of: str, profile: str | None) -> Candidates:
    lang, text = u["language"], " ".join(filter(None, [u.get("topic"), u.get("question")]))
    files = conn.execute("SELECT count(*) FROM dossier").fetchone()[0]
    searched = Searched(["CREG decisions", "ACER decisions", "consultation letters"], HISTORY_START, as_of[:10], files)
    items, extra, chart = [], [], None
    if u.get("latest"):  # "what did the CREG decide recently?": its newest decisions, one line per file
        rows = dbm.visible(conn, as_of, "kind = 'step' AND json_extract(payload, '$.step') = 'decision' AND "
                           "json_extract(payload, '$.date') <= ? AND dossier_id IN (SELECT id FROM dossier WHERE "
                           "authority = ?)", (as_of[:10], u["latest"]))
        rows.sort(key=lambda f: f["payload"]["date"], reverse=True)
        return Candidates(latest(conn, rows, lang)[:MAX_LATEST], searched, ordered=True)
    formula = bool(FORMULA.search(text))
    about = u.get("topic") if u.get("follow_up") and u.get("topic") and not NAMED.search(text) else text
    did = dossier(conn, about, as_of, u.get("topic")) if not formula or NAMED.search(text) else None  # a follow-up
    # ("no, CREG approved it in 2024") is about the file discussed: the user's claim does not choose the file
    if formula and not did:  # Elia's open consultation on the formula has no regulator file in the record yet
        line, allowed = t(lang, "q3_no_file", n=num(files, lang))
        extra.append(Item(Line(kind="absence", text=line), allowed, []))
    if did:
        d = conn.execute("SELECT * FROM dossier WHERE id = ?", (did,)).fetchone()
        steps = timeline(conn, did, as_of)
        if steps:
            items.append(timeline_item(d, steps, lang))
            chart = timeline_chart([{"step": step_name(d, f["payload"]["step"], lang), "date": f["payload"]["date"],
                                     "next": f["payload"]["step"] == "next_step"} for f in steps], lang,
                                   word(lang, "q3_chart"),
                                   textwrap.wrap(f"{(lang == 'en' and english(d['title'])) or d['title']} "
                                                 f"({d['id'].split('_', 1)[1]})", 56))
        nxt = [f for f in steps if f["payload"]["step"] == "next_step"]
        if nxt:
            f = nxt[-1]
            line, allowed = t(lang, "q3_next", source=f["source_title"], quote=" ".join(f["payload"]["quote"].split()),
                              day=day(f["payload"]["date"], lang))
            if f["payload"]["date"] < as_of[:10] and f["payload"]["date"] == max(s["payload"]["date"] for s in steps):
                more, also = t(lang, "q3_next_passed", day=day(f["payload"]["date"], lang))  # said, not left for
                line, allowed = f"{line} {more}", allowed + also  # the reader to notice
                if d["authority"] == "CREG":  # Elia consults on its proposals before CREG decides
                    more, also = t(lang, "q3_elia_page", url=ELIA_PAGE)
                    line, allowed = f"{line} {more}", allowed + also
            items.append(item(f, line, allowed, source_name=d["authority"].lower()))
        elif draft(d["title"]):
            line, allowed = t(lang, "q3_draft_next", n=num(len(steps), lang))
            extra.append(Item(Line(kind="absence", text=line), allowed, []))
        else:
            line, allowed = t(lang, "q3_no_next", n=num(len(steps), lang), file=d["title"])
            extra.append(Item(Line(kind="absence", text=line), allowed, []))
        same = [] if NAMED.search(text) else siblings(conn, d, steps, as_of)  # a file named by number is that one
        extra[:0] = [timeline_item(s, sib, lang) for s in same if (sib := timeline(conn, s["id"], as_of))]
        quotes = dbm.visible(conn, as_of, "kind = 'quote' AND dossier_id = ?", (did,))  # who said what on the file
        by_party: dict[str, list] = {}
        for f in quotes:
            by_party.setdefault(f["payload"]["party"], []).append(f)
        firsts = sorted((opening(conn, fs) for fs in by_party.values()),
                        key=lambda f: (STANCES.index(f["payload"]["stance"]), f["payload"]["party"]))
        items += [quote_item(f, lang) for f in firsts]
    fx, pct = effect(conn, as_of, lang) if formula else (None, None)
    if fx:
        items.insert(0, fx)
    if formula and (live := go_live(conn, as_of, lang)):  # what comes next, in Elia's own words
        items.insert(bool(fx), live)
    src = fx.facts[0] if fx else steps[-1] if did and steps else None  # the line it reads, as its source
    reading = meaning(conn, did, text if formula else "", pct, profile, lang, src) if src else None
    return Candidates(items, searched, extra=extra, ordered=True, chart=chart, reading=reading)


def meaning(conn, did: str | None, text: str, pct: str | None, profile: str | None, lang: str, src: dict) -> Item:
    """What the change means for the reader, written by code and shown as our reading: the profiles its title, steps
    or question touch, and Elia's simulation or that no impact assessment is in the record."""
    touched = set(tag(text))
    if did:
        d = conn.execute("SELECT title, products FROM dossier WHERE id = ?", (did,)).fetchone()
        touched |= {*json.loads(d["products"]), *tag(f"{d['title']} {english(d['title']) or ''}")}
        touched |= {p for (tags,) in conn.execute("SELECT tags FROM fact WHERE kind = 'step' AND "
                                                    "dossier_id = ?", (did,))
                    for p in json.loads(tags)}
    if touched:
        names = ", ".join(profiles()[p]["label"] for p in sorted(touched))
        yours = t(lang, "q3_yours" if profile in touched else "q3_not_yours")[0] if profile else ""
        touches, allowed = t(lang, "q3_touches", profiles=names + yours)
    else:
        touches, allowed = t(lang, "q3_touches_none")
    impact, more = t(lang, "q3_sim", pct=pct) if pct else t(lang, "q3_no_assessment")
    text, also = t(lang, "q3_meaning", touches=touches, impact=impact)
    return item(src, text, allowed + more + also, kind="reading")


def latest(conn, rows: list[dict], lang: str) -> list[Item]:
    """The regulator's decisions, newest first, one line per day, each file with its English label (code-made from known
    terms; the French title when none matches), a draft said to be one."""
    by_day: dict[str, list[dict]] = {}
    for f in rows:
        by_day.setdefault(f["payload"]["date"], []).append(f)
    out = []
    for date, fs in by_day.items():
        names = []
        for f in fs:
            d = conn.execute("SELECT title, decision FROM dossier WHERE id = ?", (f["dossier_id"],)).fetchone()
            label = (english(d["title"]) if lang == "en" else None) or ACER_NO.sub("", d["title"])
            names.append(f"{word(lang, 'step_draft_decision') + ': ' if draft(d['title']) else ''}{label} "
                         f"({d['decision']})")
        text, allowed = t(lang, "q3_latest", day=day(date, lang), files="; ".join(names))
        out.append(item(fs[0], text, allowed, facts=fs, source_name="creg" if fs[0]["dossier_id"].startswith(
            "creg") else "acer"))
    return out


def siblings(conn, d, steps: list[dict], as_of: str, most: int = 3) -> list:
    """Files decided the same day whose titles differ by a word or two: "which CRM auctions did CREG validate in
    October?" is about the three of 28 Oct 2026 (2027-28, 2028-29, 2030-31), the model picks one (h-c-fr-crm)."""
    on = next((f["payload"]["date"] for f in steps if f["payload"]["step"] == "decision"), None)
    def words(title):
        return set(re.findall(r"[^\W\d]+", title.lower()))
    if not on:
        return []
    rows = conn.execute("SELECT DISTINCT d.* FROM dossier d JOIN fact f ON f.dossier_id = d.id AND f.kind = 'step' AND "
                        "json_extract(f.payload, '$.step') = 'decision' AND json_extract(f.payload, '$.date') = ? AND "
                        "f.visible_from <= ? WHERE d.id != ? ORDER BY d.id", (on, as_of, d["id"])).fetchall()
    mine = words(d["title"])
    return [r for r in rows if len(mine & words(r["title"])) >= 0.8 * len(mine | words(r["title"]))][:most]


def step_name(d, step: str, lang: str) -> str:
    if step == "decision" and draft(d["title"]):
        return word(lang, "step_draft_decision")
    return word(lang, "step_tso_report" if d["authority"] == "ACER" and step == "elia_report" else f"step_{step}")


def timeline_item(d, steps: list[dict], lang: str) -> Item:
    parts = [f"{step_name(d, f['payload']['step'], lang)} {day(f['payload']['date'], lang)}" for f in steps
             if f["payload"]["step"] != "next_step"]
    text, allowed = t(lang, "q3_timeline", file=d["title"], steps="; ".join(parts))
    decision = next((f for f in steps if f["payload"]["step"] == "decision"), steps[0])
    return item(decision, text, allowed, facts=[decision, *(f for f in steps if f is not decision)],
                source_name=d["authority"].lower())


def go_live(conn, as_of: str, lang: str) -> Item | None:
    """When the simulated formula could apply: the sentences of Elia's dataset page that say it, word for word, dated
    by when we first read them (the page does not date its text)."""
    row = conn.execute("SELECT text, first_seen FROM elia_note WHERE dataset = 'ods212' AND first_seen <= ? ORDER BY "
                       "first_seen DESC LIMIT 1", (as_of,)).fetchone() if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name = 'elia_note'").fetchone() else None
    said = " ".join(s for s in re.split(r"(?<=[.!?])\s+", row["text"]) if GO_LIVE.search(s)) if row else ""
    if not said:
        return None
    text, allowed = t(lang, "q3_go_live", seen=day(row["first_seen"], lang), note=said)
    f = {"id": "ods212:note", "kind": "measure", "source_title": "Elia Open Data ods212 (dataset page)",
         "url": "https://opendata.elia.be/explore/dataset/ods212/", "published": row["first_seen"],
         "first_seen": row["first_seen"], "query": "https://opendata.elia.be/api/explore/v2.1/catalog/datasets/ods212"}
    return item(f, text, allowed, source_name="ods212")


def effect(conn, as_of: str, lang: str) -> tuple[Item | None, str | None]:
    """Elia's simulation of the proposed imbalance price formula against the actual prices, same quarter-hours."""
    rows = conn.execute("SELECT s.datetime, s.imbalanceprice AS sim, a.imbalanceprice AS act, a.systemimbalance AS si,"
                        " s.visible_from, s.first_seen FROM elia_ods212 s JOIN elia_ods134 a USING (datetime) WHERE "
                        "s.visible_from <= ? AND a.visible_from <= ? AND s.imbalanceprice IS NOT NULL AND "
                        "a.imbalanceprice IS NOT NULL AND a.systemimbalance IS NOT NULL ORDER BY s.datetime",
                        (as_of, as_of)).fetchall() if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name = 'elia_ods212'").fetchone() else []
    short, long_ = [r for r in rows if r["si"] < 0], [r for r in rows if r["si"] > 0]
    if not short or not long_:
        return None, None

    def mean(rs, k):
        return sum(r[k] for r in rs) / len(rs)

    gap_a, gap_s = mean(short, "act") - mean(long_, "act"), mean(short, "sim") - mean(long_, "sim")
    text, allowed = t(lang, "q3_effect", n=num(len(rows), lang), start=day(rows[0]["datetime"], lang),
                      end=day(rows[-1]["datetime"], lang), short_a=eur(mean(short, "act"), lang),
                      short_s=eur(mean(short, "sim"), lang), long_a=eur(mean(long_, "act"), lang),
                      long_s=eur(mean(long_, "sim"), lang), gap_a=eur(gap_a, lang), gap_s=eur(gap_s, lang),
                      pct=(pct := num(100 * (gap_s - gap_a) / gap_a, lang, signed=True)))
    f = {"id": "ods212:effect", "kind": "measure", "source_title": "Elia Open Data ods212 (simulation) and ods134",
         "url": "https://opendata.elia.be/explore/dataset/ods212/", "published": rows[0]["visible_from"],
         "first_seen": rows[0]["first_seen"],
         "query": api("ods212", f"datetime>=date'{rows[0]['datetime']}' and datetime<=date'{rows[-1]['datetime']}'",
                      "datetime,imbalanceprice,systemimbalance")}
    return item(f, text, allowed, source_name="ods212"), pct
