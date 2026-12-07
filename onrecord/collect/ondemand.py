"""D8: an organisation absent from the record is looked up when asked: Elia's unit registers by name, then the press in
4 languages (GDELT). Found items are stored like any collection; the party exists only if something was found."""
import re

from onrecord import db as dbm
from onrecord.collect import gdelt
from onrecord.facts import news, parties
from onrecord.verify import names_person


def organisation(conn, name: str) -> dict:
    """{"party": row or None, "units": n, "press": n, "error": text or None}; never raises on a press failure."""
    name = " ".join(name.split())
    out = {"party": None, "units": 0, "press": 0, "error": None}
    if not 2 <= len(name) <= 80 or names_person(name, parties.names(conn)):  # organisations only (R7, V10)
        return out
    new = not conn.execute("SELECT 1 FROM party WHERE id = ?", (parties.slug(name),)).fetchone()
    pid = parties._add(conn, name, None, [])
    word = r"(^|\W)" + re.escape(parties.norm(name)) + r"(\W|$)"
    units = [r[0] for r in conn.execute("SELECT id, json_extract(payload, '$.name'), json_extract(payload, '$.unit') "
                                        "FROM fact WHERE party_id IS NULL AND kind IN ('change', 'measure')")
             if re.search(word, parties.norm(r[1] or r[2] or ""))]
    conn.executemany("UPDATE fact SET party_id = ? WHERE id = ?", [(pid, u) for u in units])
    out["units"] = len(units)
    conn.commit()
    try:  # shortcut: one query in all languages within the request; a 'collecting, answer later' reply is not built
        found = gdelt.search(f'"{name}" sourcecountry:belgium', "12months", patient=False)
        out["press"] = news.store(conn, found, source="gdelt", live=False)
    except Exception as e:
        out["error"] = repr(e)[:200]
        conn.rollback()
    if new and not (out["units"] or out["press"]):
        conn.execute("DELETE FROM party_alias WHERE party_id = ?", (pid,))
        conn.execute("DELETE FROM party WHERE id = ?", (pid,))
        conn.commit()
    else:
        out["party"] = dict(conn.execute("SELECT * FROM party WHERE id = ?", (pid,)).fetchone())
    dbm.log(conn, "collect", f"on demand for {name}: {out['units']} register entries, {out['press']} press articles"
            + (f", press search failed: {out['error']}" if out["error"] else ""), **out | {"party": pid})
    return out
