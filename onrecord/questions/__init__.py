"""What every question handler returns: prepared items, each a displayable line with the values code inserted."""
import re
from dataclasses import dataclass, field

from onrecord import glossary
from onrecord.answer import Line, Searched, Source
from onrecord.db import fact_dict
from onrecord.render import t, word

HISTORY_START = "2024-05-22"
STOP = set("the and for with from that this what who how why are was were will would about into over its their "
           "new proposal change changes de la le les des du et en het een van voor und der die das".split())


@dataclass
class Item:
    line: Line
    allowed: list[str]  # V2 origins: every value code inserted into line.text (verify.fill / render.t)
    facts: list[dict]  # the fact rows behind the line (V1 quote check, V5 dates)
    source_name: str | None = None  # sources.yaml name, for D7 staleness

    @property
    def key(self) -> str:
        return self.line.fact_ids[0]


@dataclass
class Candidates:
    items: list[Item]  # sorted best first; the model picks at most 3 for the first answer, the brief shows all
    searched: Searched
    extra: list[Item] = field(default_factory=list)  # tally and absence lines added by code outside the limit
    chart: dict | None = None
    reading: Item | None = None  # a code-made reading line (e.g. neighbouring prices), never from the model
    ordered: bool = False  # items already in the order rules require (R6, timeline first): first answer = first 3
    notice: str | None = None  # what the handler just did, e.g. an on-demand collection (D8)
    limit: int | None = None  # fewer items than MAX_ITEMS in the first answer: `extra` takes the other lines
    sure: list[Item] = field(default_factory=list)  # about the question by construction: shown when the model
    # picks none ("nothing found" while the record held the company, the week's prices or "offshore wind" itself)
    left_out: str | None = None  # U8: what a digest checked and left out, folded under "More"
    rejected: list[dict] = field(default_factory=list)  # lines the handler dropped by its own checks: on the receipt


def item(fact: dict, text: str, allowed: list[str], kind: str = "fact", source_name: str | None = None,
         facts: list[dict] | None = None, **line) -> Item:
    """A line about one fact (or several: pass all in facts, the first gives the source)."""
    facts = facts or [fact]
    src = Source(title=fact["source_title"], url=fact["url"], published=fact["published"],
                 first_seen=fact["first_seen"])
    return Item(Line(kind=kind, text=text, fact_ids=[f["id"] for f in facts], source=src, query=fact.get("query"),
                     **line), allowed, facts, source_name)


def match(conn, text: str, as_of: str, where: str = "1", params=(), limit: int = 200) -> list[dict]:
    """Facts visible at as_of whose search text holds any term of `text`, best match first (FTS5 rank)."""
    terms = [w for w in re.findall(r"\w{3,}", text or "") if w.lower() not in STOP]
    if not terms:
        return []
    rows = conn.execute(f"SELECT f.* FROM fact_fts JOIN fact f ON f.rowid = fact_fts.rowid WHERE fact_fts MATCH ? "
                        f"AND f.visible_from <= ? AND ({where}) ORDER BY rank LIMIT ?",
                        (" OR ".join(f'"{w}"' for w in terms), as_of, *params, limit)).fetchall()
    return [fact_dict(r) for r in rows]


def titled(conn, topic: str | None, as_of: str, among: set[str] | None = None) -> str | None:
    """The file whose title holds every word of the topic; the newest decision when several do ('LFC block operational
    agreement' is v6 and v7: v7). among: only these files."""
    words = {w for w in re.findall(r"\w{2,}", (topic or "").lower()) if w not in STOP}
    said = glossary.file_titles(topic)  # 'CRM' is 'Mise aux enchères … période de fourniture' in CREG's titles
    rows = [r for r in conn.execute("SELECT id, title FROM dossier") if among is None or r["id"] in among]
    hits = [r["id"] for r in rows if said and re.search(said, r["title"], re.I)] or [
        r["id"] for r in rows if words and words <= set(re.findall(r"\w+", re.sub(r"\([^)]*\)", "", r["title"]).replace(
            "T&C", "T&C terms conditions").lower()))]  # the model writes "terms and conditions" in its topic
    last = {d: conn.execute(  # by its decision: an entry into force made an August file newer than October's
        "SELECT coalesce(max(CASE WHEN json_extract(payload, '$.step') = 'decision' THEN json_extract(payload, "
        "'$.date') END), max(json_extract(payload, '$.date'))) FROM fact WHERE kind = 'step' AND dossier_id = ? AND "
        "visible_from <= ?", (d, as_of)).fetchone()[0] or "" for d in hits}
    public = [d for d in hits if conn.execute("SELECT 1 FROM fact WHERE dossier_id = ? AND visible_from <= ?",
                                              (d, as_of)).fetchone()]  # a file not public yet is not answered
    return max(public, key=lambda d: (last[d], d), default=None)


def quote_item(f: dict, lang: str) -> Item:
    """A party's position: the exact quote with its stance word; our English claim under it in another language (F6)."""
    p = f["payload"]
    text, allowed = t(lang, "quote_line", party=p["party"], stance=word(lang, f"st_{p['stance']}"), quote=p["quote"])
    return item(f, text, allowed, kind="quote", summary=p["claim"] if p.get("language") != lang else None)
