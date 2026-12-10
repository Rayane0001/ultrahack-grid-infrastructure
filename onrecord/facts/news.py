"""Press items (§5.4): parties by alias match in code, then the offline model; kind of event; file; same story (V6).

The model only classifies headlines among closed lists; the same-story rule (party or file or kind, 7 days) is code.
"""
import json
import re
from datetime import datetime, timedelta

from onrecord import db as dbm
from onrecord import llm
from onrecord.facts import parties
from onrecord.tags import tag

KINDS = ["new asset", "outage", "financing", "acquisition", "statement", "regulatory step", "market event", "other"]
WINDOW = timedelta(days=7)
BATCH = 60
ENERGY = re.compile(r"electri|électri|elektri|\bstrom|stroom|energ|nucl|kerncentrale|atomkraft|\bwind|éolien|solar|"
                    r"solaire|zonnep|batter|\bgrid|réseau|netz|netbeheer|offshore|blackout|tarif|balanc|équilibr|"
                    r"ausgleich", re.I)
PROMPT = """Below are press headlines collected for On Record, a tool for the market teams of Elia, the Belgian
electricity grid operator (balancing, imbalance, storage, grid users).

For each numbered headline that is not marked "stored", return:
- relevant: true only if it is about the Belgian or European electricity market, a Belgian power plant or grid,
  or the energy activity of one of the listed organisations.
- parties: ids of the listed organisations the headline is about (not mentioned in passing); [] if none.
- kind: the one kind of event it reports.
- dossier: id of the listed regulatory file it is about, or null.
- same_as: the number of an earlier headline (stored ones included) that reports the same story, or null.
- english: the headline translated into English, faithfully, nothing added.

Organisations (id: name):
{orgs}

Regulatory files (id: title):
{files}

Headlines:
{lines}
"""


def _schema(org_ids, file_ids):
    item = {"type": "object", "additionalProperties": False,
            "required": ["n", "relevant", "parties", "kind", "dossier", "same_as", "english"],
            "properties": {"n": {"type": "integer"}, "relevant": {"type": "boolean"},
                           "parties": {"type": "array", "items": {"type": "string", "enum": org_ids}},
                           "kind": {"type": "string", "enum": KINDS},
                           "dossier": {"type": ["string", "null"], "enum": [*file_ids, None]},
                           "same_as": {"type": ["integer", "null"]}, "english": {"type": "string"}}}
    return {"type": "object", "additionalProperties": False, "required": ["items"],
            "properties": {"items": {"type": "array", "items": item}}}


def matched(conn, title: str) -> list[str]:
    """Party ids named in a headline: an alias as whole words, or a unit of the party ('Tihange 3' → Engie)."""
    t = f" {parties.norm(title)} "
    ids = {pid for a, pid in conn.execute("SELECT alias, party_id FROM party_alias") if f" {a} " in t}
    ids |= {parties.slug(n) for n, p in parties.seed().items()
            if any(re.search(rx.lstrip("^"), title, re.I) for rx in p.get("units", []))}
    return sorted(ids)


def _days(a: str, b: str) -> timedelta:
    return abs(datetime.fromisoformat(a) - datetime.fromisoformat(b))


def same_story(a: dict, b: dict) -> bool:
    """§5.4: same party (or, with no party, same file or same kind), published within 7 days."""
    if _days(a["published"], b["published"]) > WINDOW:
        return False
    if a["parties"] or b["parties"]:
        return bool(set(a["parties"]) & set(b["parties"]))
    return (a["dossier"] is not None and a["dossier"] == b["dossier"]) or a["kind"] == b["kind"]


def store(conn, items: list[dict], source: str, live: bool) -> int:
    """Classify and store new press items ({title, url, published, outlet, language}); returns facts added."""
    conn.execute("CREATE TABLE IF NOT EXISTS press_seen (url TEXT PRIMARY KEY, relevant INTEGER NOT NULL)")
    items = sorted({i["url"]: i for i in items}.values(), key=lambda i: i["published"])
    new = [i for i in items if not conn.execute("SELECT 1 FROM press_seen WHERE url=?", (i["url"],)).fetchone()]
    told = {(r[0], parties.norm(r[1])) for r in conn.execute(
        "SELECT source_title, json_extract(payload, '$.title') FROM fact WHERE kind = 'news' AND published >= ?",
        ((datetime.fromisoformat(new[0]["published"]) - WINDOW).strftime("%Y-%m-%dT%H:%M:%SZ"),))} if new else set()
    again = []  # one story is one line: an outlet moving an article to another section gives it a new link
    for i in new:  # (La Libre, 9 Dec: 'belgique/' then 'economie/', the same headline twice)
        key = (i["outlet"], parties.norm(i["title"]))
        (again if key in told else []).append(i)
        told.add(key)
    conn.executemany("INSERT INTO press_seen VALUES (?, 0)", [(i["url"],) for i in again])
    new = [i for i in new if i not in again]
    for i in new:
        i["matched"] = matched(conn, i["title"])
    keep = [i for i in new if i["matched"] or ENERGY.search(i["title"]) or tag(i["title"])]
    conn.executemany("INSERT INTO press_seen VALUES (?, 0)", [(i["url"],) for i in new if i not in keep])
    conn.commit()  # never hold the write lock while the model runs
    return sum(_batch(conn, keep[k:k + BATCH], source, live) for k in range(0, len(keep), BATCH))


def _batch(conn, items, source, live) -> int:
    start = (datetime.fromisoformat(items[0]["published"]) - WINDOW).strftime("%Y-%m-%dT%H:%M:%SZ")
    stored = [{**json.loads(r["payload"]), "published": r["published"], "story_id": r["id"]} for r in conn.execute(
        "SELECT s.id, f.payload, f.published FROM story s JOIN fact f ON f.id = s.lead_fact_id "
        "WHERE s.first_published >= ? ORDER BY s.first_published", (start,))]
    rows = stored + items
    org_ids = sorted({parties.slug(n) for n in parties.seed()} | {p for i in items for p in i["matched"]})
    orgs = {r[0]: r[1] for r in conn.execute(f"SELECT id, name FROM party WHERE id IN ({','.join('?' * len(org_ids))})",
                                             org_ids)}
    files = {r[0]: r[1] for r in conn.execute("SELECT id, title FROM dossier ORDER BY id")}
    lines = [f"[{n}] {'(stored) ' if n <= len(stored) else ''}{r['published'][:10]} {r['outlet']}, {r['language']}: "
             f"{r['title']}" for n, r in enumerate(rows, 1)]
    out = llm.extract("press", PROMPT.format(orgs="\n".join(f"{k}: {v}" for k, v in orgs.items()),
                                             files="\n".join(f"{k}: {v}" for k, v in files.items()),
                                             lines="\n".join(lines)), _schema(sorted(orgs), sorted(files)))
    got = {o["n"]: o for o in out["items"]}
    if set(got) != set(range(len(stored) + 1, len(rows) + 1)):
        raise llm.LLMError(f"press classification answered {sorted(got)} for headlines {len(stored) + 1}..{len(rows)}")
    added = 0
    for n, it in enumerate(items, len(stored) + 1):
        o = got[n]
        conn.execute("INSERT INTO press_seen VALUES (?, ?)", (it["url"], int(o["relevant"])))
        if not o["relevant"]:
            continue
        it.update(parties=sorted(set(o["parties"])), kind=o["kind"], dossier=o["dossier"], english=o["english"])
        prev = rows[o["same_as"] - 1] if o["same_as"] and 0 < o["same_as"] < n else None
        it["story_id"] = prev["story_id"] if prev and prev.get("story_id") and same_story(it, prev) else None
        fid = dbm.add_fact(
            conn, kind="news", source_title=it["outlet"], url=it["url"], published=it["published"],
            visible_from=dbm.now() if live else it["published"], key=it["url"], dossier_id=it["dossier"],
            party_id=it["parties"][0] if it["parties"] else None, tags=tag(f"{it['title']} {it['english']}"),
            search=it["title"] if it["language"] == "en" else f"{it['title']} ({it['english']})",
            payload={"template": "news", "source": source, "history": not live, **{k: it[k] for k in (
                "title", "outlet", "language", "kind", "parties", "dossier", "english")}})
        it["story_id"] = _story(conn, fid, it)
        conn.execute("UPDATE fact SET payload = json_set(payload, '$.story', ?) WHERE id=?", (it["story_id"], fid))
        added += 1
    conn.commit()
    return added


def _story(conn, fid: str, it: dict) -> str:
    """Join the story or open one; the earliest publication leads (V6)."""
    sid = it["story_id"]
    if sid is None:
        sid = "s_" + fid
        conn.execute("INSERT INTO story (id, lead_fact_id, party_id, dossier_id, kind, first_published) "
                     "VALUES (?,?,?,?,?,?)", (sid, fid, it["parties"][0] if it["parties"] else None, it["dossier"],
                                              it["kind"], it["published"]))
        return sid
    conn.execute("UPDATE story SET repeats = repeats + 1, lead_fact_id = CASE WHEN ? < first_published THEN ? "
                 "ELSE lead_fact_id END, first_published = min(first_published, ?) WHERE id=?",
                 (it["published"], fid, it["published"], sid))
    return sid
