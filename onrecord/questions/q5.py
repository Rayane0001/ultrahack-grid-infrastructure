"""Q5: "Who supports this proposal, who opposes it, and why?" Per party, its first stance-taking quote on the file in
its letter, word for word; the tally (who opposes, who did not respond) is made by code, outside the 3 items."""
import re
from collections import Counter

from onrecord import db as dbm
from onrecord.answer import Line, Searched, Source
from onrecord.facts import parties
from onrecord.llm import MAX_ITEMS
from onrecord.questions import HISTORY_START, STOP, Candidates, Item, item, match, quote_item, titled
from onrecord.render import num, t, word
from onrecord.verify import norm

MONTHS = set("january february march april may june july august september october november december janvier février "
             "mars avril mai juin juillet août septembre octobre novembre décembre januari februari maart juni juli "
             "augustus oktober januar februar märz dezember".split())  # a date in the topic is not its subject
STANCES = ["supports", "opposes", "asks_change", "asks_clarification", "other"]
TAKES_STANCE = {"supports", "opposes", "asks_change"}
CODE = re.compile(r"(?<!\w)(?:\(?B\)?\s?(\d{4})\b|PC[\s_-]?(\d{4})[\s_-]?E[\s_-]?(\d{2})\b)", re.I)


def coded(topic: str | None) -> str | None:
    """The file a topic names by its code: CREG decision B3047, ACER consultation PC_2024_E_07."""
    m = CODE.search(topic or "")
    return m and (f"creg_B{m[1]}" if m[1] else f"acer_PC_{m[2]}_E_{m[3]}")


def terms(topic: str | None) -> list[str]:
    return [w.lower()[:5] for w in re.findall(r"[^\W\d]{3,}", topic or "") if w.lower() not in STOP | MONTHS]


def dossier(conn, topic: str, as_of: str) -> tuple[str | None, list[dict], bool]:
    """The file a topic refers to: named by its code (B3047, PC_2024_E_07) or its title, at any date (all its quotes),
    else the file whose quotes rank best; its matching quotes; whether the match is weak (not by code or title)."""
    if did := coded(topic) or titled(conn, topic, as_of):  # by a glossary word only: the closest file (the
        title = titles(conn, did).replace("T&C", "T&C terms conditions").lower()  # imbalance price formula is a part
        weak = not coded(topic) and not all(w in title for w in terms(topic))  # of T&C BRP, not its title)
        return did, dbm.visible(conn, as_of, "kind = 'quote' AND dossier_id = ?", (did,)), weak
    if titled(conn, topic, "9999"):  # named by its title, not public yet: not another file's quotes (h-q5-fr-early)
        return None, [], False
    hits = match(conn, topic, as_of, "f.kind = 'quote'")
    score = Counter()
    for i, f in enumerate(hits):
        score[f["dossier_id"]] += 1 / (1 + i)  # top-heavy: a few strong matches beat many weak ones
    did = score.most_common(1)[0][0] if score else None
    words = terms(topic)
    said = " ".join([f["search"] for f in hits if f["dossier_id"] == did] + [titles(conn, did)]).lower()
    if words and sum(w in said for w in words) < .75 * len(words):  # "nuclear" alone is not "the nuclear
        did = None  # phase-out law" (h-q5-en-nuclear: half its words); "reactive power model contract" is 3 of 4
    return did, [f for f in hits if f["dossier_id"] == did], True


def on_topic(conn, topic: str, as_of: str):
    """The test a quote passes to support a line on this topic (Q5, Q6 and the analysis share it): from the topic's
    file or a file of the same name, else its own words hold at least half the topic's words."""
    did, _, _ = dossier(conn, topic, as_of)
    files = {did, titled(conn, topic, as_of, quoted(conn, as_of))} - {None}
    words = terms(topic)
    return lambda f: f["dossier_id"] in files or bool(words) and sum(
        w in f["search"].lower() for w in words) >= len(words) / 2


def quoted(conn, as_of: str) -> set[str]:
    return {r[0] for r in conn.execute(
        "SELECT DISTINCT dossier_id FROM fact WHERE kind = 'quote' AND visible_from <= ?", (as_of,))}


def titles(conn, did: str | None) -> str:
    row = did and conn.execute("SELECT title FROM dossier WHERE id = ?", (did,)).fetchone()
    return row[0] if row else ""


def opening(conn, quotes: list[dict]) -> dict:
    """The party's first quote that takes a stance, by position in its letter (letters open with their position)."""
    def key(f):
        text = conn.execute("SELECT text FROM doc WHERE id = ?", (f["payload"]["doc_id"],)).fetchone()[0]
        return f["payload"]["stance"] not in TAKES_STANCE, norm(text).find(norm(f["payload"]["quote"]))
    return min(quotes, key=key)


def search(conn, u: dict, as_of: str, profile: str | None) -> Candidates:
    lang, subject = u["language"], u.get("topic") or ""
    letters = conn.execute("SELECT count(*) FROM doc WHERE title LIKE '%response%' AND published <= ?",
                           (as_of,)).fetchone()[0]
    searched = Searched(["consultation responses (CREG annexes, ACER)"], HISTORY_START, as_of[:10], letters)
    did, quotes, weak = dossier(conn, subject, as_of)
    named = u.get("party")  # unknown party: nothing to quote; a word of the file title ("T&C") is not a party
    several = [parties.find(conn, x) for x in re.split(r"\s*(?:,|\band\b|\bet\b|\ben\b|\bund\b)\s*", named or "")]
    stranger = named and not all(several)  # "compare FEBEG and Febeliec": both known (h-x-en-two)
    if stranger and norm(named) not in norm(titles(conn, did)):
        subject = named
        did, quotes, weak = dossier(conn, named, as_of)  # the file named in the party slot ("T&C BRP")
    if stranger and norm(named) not in norm(titles(conn, did)):
        return Candidates([], searched)
    notes = []
    if did and not quotes and (d := file_row(conn, did, as_of)):  # the file asked has no letter in the record
        older = None if coded(subject) else titled(conn, subject, as_of, quoted(conn, as_of))
        text, allowed = t(lang, "q5_newer" if older else "q5_no_letters", file=label(d),
                          older=older and label(file_row(conn, older, as_of)), n=num(letters, lang))
        notes.append(Item(Line(kind="absence", text=text, source=source(d)), allowed, []))  # dated or none
        if older:
            did, quotes = older, dbm.visible(conn, as_of, "kind = 'quote' AND dossier_id = ?", (older,))
    if not quotes:
        return Candidates([], searched, extra=notes)
    canon = merged([f["payload"]["party"] for f in quotes])
    by_party: dict[str, list[dict]] = {}
    for f in quotes:
        by_party.setdefault(canon[f["payload"]["party"]], []).append(f)
    asked = [p["id"] for p in several if p]  # the parties named come first, in the order named
    lines, against = [], []
    for fs in by_party.values():
        opposing = [f for f in fs if f["payload"]["stance"] == "opposes"]
        mixed = opposing and any(f["payload"]["stance"] == "supports" for f in fs)
        first = opening(conn, opposing if mixed else fs)
        lines.append((first, mixed_item(first, fs, lang) if mixed else quote_item(first, lang)))
        against += [f for f in opposing if f is not first]  # each opposing quote, with its reason, in the brief
    lines.sort(key=lambda x: ((asked + [x[0]["party_id"]]).index(x[0]["party_id"]),
                              STANCES.index(x[0]["payload"]["stance"]), x[0]["payload"]["party"]))
    d = file_row(conn, did, as_of)
    silent = [could_item(conn, p, d, as_of, lang) for p in several if p and p["id"] not in {
        f["party_id"] for f in quotes}]
    return Candidates([x[1] for x in lines] + [quote_item(f, lang) for f in against], searched, ordered=True,
                      limit=min(len(lines), MAX_ITEMS),
                      extra=[*notes, *silent, tally(conn, d, quotes, as_of, lang, weak)])


def mixed_item(f: dict, fs: list[dict], lang: str) -> Item:
    """A party both for and against points of the file: its counts, then its first opposing quote."""
    p, n = f["payload"], Counter(x["payload"]["stance"] for x in fs)
    text, allowed = t(lang, "q5_mixed", party=p["party"], stance=word(lang, "st_opposes"), quote=p["quote"],
                      against=num(n["opposes"], lang), pro=num(n["supports"], lang))
    return item(f, text, allowed, kind="quote", summary=p["claim"] if p.get("language") != lang else None)


def same(a: str, b: str) -> bool:
    """One organisation under two names of the record ("Illwerke", "illwerke vkw AG")."""
    a, b = norm(a), norm(b)
    return a == b or a.startswith(b + " ") or b.startswith(a + " ")


def merged(names) -> dict[str, str]:
    """Each name to the shortest name of the same organisation."""
    out: dict[str, str] = {}
    for n in sorted(set(names), key=len):
        out[n] = next((c for c in dict.fromkeys(out.values()) if same(n, c)), n)
    return out


def file_row(conn, did: str, as_of: str):
    return conn.execute("SELECT d.*, (SELECT min(published) FROM fact f WHERE f.dossier_id = d.id AND "
                        "visible_from <= ?) AS published FROM dossier d WHERE id = ?", (as_of, did)).fetchone()


def label(d) -> str:
    return f"CREG decision ({d['decision'][0]}){d['decision'][1:]}" if d["authority"] == "CREG" else d["title"]


def source(d) -> Source | None:
    """The file's page, dated by its first public step; a file with no dated step yet (ACER lists it) has none."""
    return d["published"] and Source(label(d), d["url"], d["published"], d["published"])


def could(conn, party_id: str, authorities: list[str], as_of: str, lang: str) -> tuple[str, list[str]]:
    """The files a party could have answered: the consultations of these authorities with letters in the record."""
    rows = conn.execute(
        "SELECT d.decision, max(f.party_id = ?) AS answered FROM fact f JOIN dossier d ON d.id = f.dossier_id WHERE "
        f"f.kind = 'quote' AND f.visible_from <= ? AND d.authority IN ({','.join('?' * len(authorities))}) "
        "GROUP BY d.id ORDER BY d.decision", (party_id, as_of, *authorities)).fetchall()
    return t(lang, "q5_could", m=num(len(rows), lang), authority=" / ".join(authorities),
             files=", ".join(r["decision"] for r in rows), k=num(sum(r["answered"] for r in rows), lang))


def could_item(conn, party: dict, d, as_of: str, lang: str) -> Item:
    """R4: a party named in the question with no letter on this file; the files it could have answered."""
    head, a = t(lang, "q5_silent_party", party=party["name"], file=label(d))
    tail, b = could(conn, party["id"], [d["authority"]], as_of, lang)
    return Item(Line(kind="absence", text=f"{head} {tail}", source=source(d)), a + b, [])


def tally(conn, d, quotes: list[dict], as_of: str, lang: str, weak: bool) -> Item:
    """Who opposes on this topic ("none found" otherwise); the parties that answer this authority's consultations but
    sent no letter on this file. A file found by its quotes only is said to be the closest one."""
    names = [r[0] for r in conn.execute(
        "SELECT DISTINCT json_extract(f.payload, '$.party') FROM fact f JOIN dossier d ON d.id = f.dossier_id WHERE "
        "f.kind = 'quote' AND f.visible_from <= ? AND d.authority = ?", (as_of, d["authority"]))]
    letters = [r[0].split(" response")[0] for r in conn.execute(  # a letter with no quote kept on this point
        "SELECT title FROM doc WHERE id GLOB ? AND title LIKE '% response%' AND published <= ?",
        (f"doc_{d['decision']}_*", as_of))]
    canon = merged(names + letters + [f["payload"]["party"] for f in quotes])
    wrote = {canon[n] for n in letters} | {canon[f["payload"]["party"]] for f in quotes}
    opposes = sorted({canon[f["payload"]["party"]] for f in quotes if f["payload"]["stance"] == "opposes"})
    silent = sorted({canon[n] for n in names} - wrote)
    none = word(lang, "none_found")
    text, allowed = t(lang, "q5_tally", file=d["title"], opposes=", ".join(opposes) or none,
                      silent=", ".join(silent) or none)
    if weak:
        head, more = t(lang, "q5_closest", file=label(d))
        text, allowed = f"{head} {text}", more + allowed
    first = quotes[0]
    src = Source(label(d), d["url"], first["published"], first["first_seen"])
    return Item(Line(kind="tally", text=text, fact_ids=[f["id"] for f in quotes], source=src), allowed, [])
