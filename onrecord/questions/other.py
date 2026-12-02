"""Question type "other": full-text search over the facts, then the same choose and verify steps."""
import re

from onrecord.answer import Searched
from onrecord.db import fact_dict
from onrecord.questions import Candidates, item

HISTORY_START = "2024-05-22"


def search(conn, u: dict, as_of: str, profile: str | None) -> Candidates:
    terms = re.findall(r"\w{3,}", " ".join(filter(None, [u.get("topic"), u.get("party")])))
    total = conn.execute("SELECT count(*) FROM fact WHERE visible_from <= ?", (as_of,)).fetchone()[0]
    searched = Searched(sources=["all facts (full text)"], start=HISTORY_START, end=as_of[:10], documents=total)
    if not terms:
        return Candidates([], searched)
    rows = conn.execute("SELECT f.* FROM fact_fts JOIN fact f ON f.rowid = fact_fts.rowid WHERE fact_fts MATCH ? "
                        "AND f.visible_from <= ? ORDER BY rank LIMIT 10",
                        (" OR ".join(f'"{w}"' for w in terms), as_of)).fetchall()
    # shortcut: shows the fact's English search text (code-written at collection); per-kind templates if F6 needs
    return Candidates([item(f, f["search"], [f["search"]]) for f in map(fact_dict, rows) if f["search"]], searched)
