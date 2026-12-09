"""Q5: "Who supports this proposal, who opposes it, and why?" Per party, its first stance-taking quote on the file in
its letter, word for word; the tally (who opposes, who did not respond) is made by code, outside the 3 items."""
import re
from collections import Counter

from onrecord import db as dbm
from onrecord.answer import Line, Searched, Source
from onrecord.facts import parties
from onrecord.questions import HISTORY_START, STOP, Candidates, Item, match, quote_item, titled
from onrecord.render import t, word
from onrecord.verify import norm

MONTHS = set("january february march april may june july august september october november december janvier février "
             "mars avril mai juin juillet août septembre octobre novembre décembre januari februari maart juni juli "
             "augustus oktober januar februar märz dezember".split())  # a date in the topic is not its subject
STANCES = ["supports", "opposes", "asks_change", "asks_clarification", "other"]
TAKES_STANCE = {"supports", "opposes", "asks_change"}


def dossier(conn, topic: str, as_of: str) -> tuple[str | None, list[dict]]:
    """The file a topic refers to: named decision (B3047), else named by its title (all its quotes), else the file
    whose quotes rank best; its matching quotes."""
    if did := titled(conn, topic, as_of):
        return did, dbm.visible(conn, as_of, "kind = 'quote' AND dossier_id = ?", (did,))
    if titled(conn, topic, "9999"):  # named by its title, not public yet: not another file's quotes (h-q5-fr-early)
        return None, []
    hits = match(conn, topic, as_of, "f.kind = 'quote'")
    if m := re.search(r"(?<!\w)\(?B\)?\s?(\d{4})\b", topic or "", re.I):
        did = f"creg_B{m.group(1)}"
    else:
        score = Counter()
        for i, f in enumerate(hits):
            score[f["dossier_id"]] += 1 / (1 + i)  # top-heavy: a few strong matches beat many weak ones
        did = score.most_common(1)[0][0] if score else None
        terms = [w.lower()[:5] for w in re.findall(r"[^\W\d]{3,}", topic or "") if w.lower() not in STOP | MONTHS]
        said = " ".join([f["search"] for f in hits if f["dossier_id"] == did] + [titles(conn, did)]).lower()
        if terms and sum(w in said for w in terms) < .75 * len(terms):  # "nuclear" alone is not "the nuclear
            did = None  # phase-out law" (h-q5-en-nuclear: half its words); "reactive power model contract" is 3 of 4
    return did, [f for f in hits if f["dossier_id"] == did]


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
    lang = u["language"]
    letters = conn.execute("SELECT count(*) FROM doc WHERE title LIKE '%response%' AND published <= ?",
                           (as_of,)).fetchone()[0]
    searched = Searched(["consultation responses (CREG annexes, ACER)"], HISTORY_START, as_of[:10], letters)
    def title(did):
        return did and conn.execute("SELECT title FROM dossier WHERE id = ?", (did,)).fetchone()[0]
    did, quotes = dossier(conn, u.get("topic") or "", as_of)
    named = u.get("party")  # unknown party: nothing to quote; a word of the file title ("T&C") is not a party
    several = [parties.find(conn, x) for x in re.split(r"\s*(?:,|\band\b|\bet\b|\ben\b|\bund\b)\s*", named or "")]
    stranger = named and not all(several)  # "compare FEBEG and Febeliec": both known (h-x-en-two)
    if stranger and norm(named) not in norm(title(did) or ""):
        did, quotes = dossier(conn, named, as_of)  # the file named in the party slot ("T&C BRP")
    if not quotes or (stranger and norm(named) not in norm(title(did) or "")):
        return Candidates([], searched)
    by_party: dict[str, list[dict]] = {}
    for f in quotes:
        by_party.setdefault(f["payload"]["party"], []).append(f)
    asked = {p["id"] for p in several if p}  # the parties named come first
    firsts = sorted((opening(conn, fs) for fs in by_party.values()), key=lambda f: (
        f["party_id"] not in asked, STANCES.index(f["payload"]["stance"]), f["payload"]["party"]))
    return Candidates([quote_item(f, lang) for f in firsts], searched, extra=[tally(conn, did, quotes, as_of, lang)],
                      ordered=True)


def tally(conn, did: str, quotes: list[dict], as_of: str, lang: str) -> Item:
    """Who opposes on this topic ("none found" otherwise); ledger parties with no letter on this file."""
    opposes = sorted({f["payload"]["party"] for f in quotes if f["payload"]["stance"] == "opposes"})
    rows = conn.execute("SELECT DISTINCT json_extract(payload, '$.party') AS party, dossier_id FROM fact "
                        "WHERE kind = 'quote' AND visible_from <= ?", (as_of,)).fetchall()
    silent = sorted({r["party"] for r in rows} - {r["party"] for r in rows if r["dossier_id"] == did})
    d = conn.execute("SELECT title, decision, authority, url FROM dossier WHERE id = ?", (did,)).fetchone()
    none = word(lang, "none_found")
    text, allowed = t(lang, "q5_tally", file=d["title"], opposes=", ".join(opposes) or none,
                      silent=", ".join(silent) or none)
    first = quotes[0]
    src = Source(f"CREG decision ({d['decision'][0]}){d['decision'][1:]}" if d["authority"] == "CREG" else d["title"],
                 d["url"], first["published"], first["first_seen"])
    return Item(Line(kind="tally", text=text, fact_ids=[f["id"] for f in quotes], source=src), allowed, [])
