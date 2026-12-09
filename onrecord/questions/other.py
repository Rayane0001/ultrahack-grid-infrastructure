"""Question type "other": full-text search over the facts, then the same choose and verify steps."""
from onrecord.answer import Searched
from onrecord.glossary import mentions_market
from onrecord.questions import HISTORY_START, Candidates, item, match


def search(conn, u: dict, as_of: str, profile: str | None) -> Candidates:
    total = conn.execute("SELECT count(*) FROM fact WHERE visible_from <= ?", (as_of,)).fetchone()[0]
    searched = Searched(sources=["all facts (full text)"], start=HISTORY_START, end=as_of[:10], documents=total)
    rows = match(conn, " ".join(filter(None, [u.get("topic"), u.get("party")])), as_of, limit=10)
    if market := u.get("market"):  # another country: only facts that are about it
        rows = [f for f in rows if mentions_market(f["search"], market)]
    # shortcut: shows the fact's English search text (code-written at collection); per-kind templates if F6 needs
    return Candidates([item(f, f["search"], [f["search"]]) for f in rows if f["search"]], searched)
