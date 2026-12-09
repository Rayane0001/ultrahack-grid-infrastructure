"""Question type "other": full-text search over the facts, then the same choose and verify steps."""
from onrecord.answer import Searched
from onrecord.glossary import mentions_market
from onrecord.questions import HISTORY_START, Candidates, item, match, q1, quote_item
from onrecord.questions.route import GENERIC, words


def search(conn, u: dict, as_of: str, profile: str | None) -> Candidates:
    total = conn.execute("SELECT count(*) FROM fact WHERE visible_from <= ?", (as_of,)).fetchone()[0]
    searched = Searched(sources=["all facts (full text)"], start=HISTORY_START, end=as_of[:10], documents=total)
    rows = match(conn, " ".join(filter(None, [u.get("topic"), u.get("party")])), as_of, limit=10)
    rows.sort(key=lambda f: f["visible_from"], reverse=True)  # of the ten best matches, the newest first: "the latest
    # news on offshore wind" read 2025's 307/309 MW register flips before 2026's positions
    if market := u.get("market"):  # another country: only facts that are about it
        rows = [f for f in rows if mentions_market(f["search"], market)]
    # a register or price fact in its rendered line ("1,030 MW", the reader's language), a quote word for word under
    # its party; others in their English search text, written by code at collection
    lines = [q1.line(conn, f, u["language"]) if q1._kind(f) in q1.ORDER else quote_item(f, u["language"])
             if f["kind"] == "quote" else item(f, f["search"], [f["search"]]) for f in rows if f["search"]]
    every = u.get("news_on") and {w for w in words(u.get("topic")) - GENERIC if len(w) > 2}  # "offshore wind": both
    # words in the fact; a request the model read as other itself ("a poem about batteries") keeps its "none"
    sure = [x for x, f in zip(lines, [f for f in rows if f["search"]], strict=True)
            if every and all(w in f["search"].lower() for w in every)]
    return Candidates(lines, searched, sure=sure)
