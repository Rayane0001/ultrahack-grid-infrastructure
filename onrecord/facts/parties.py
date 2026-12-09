"""Party table (D4): one record per organisation, every spelling an alias. Links registers, letters and press."""
import re
import unicodedata
from functools import cache
from pathlib import Path

import yaml

SEED = Path(__file__).parent.parent / "parties.yaml"
LEGAL = (r"\b(nv|sa|bv|b\.v|ag|gmbh|a/s|as|aps|ab|ltd|limited|plc|sca|s\.c\.a|sro|s\.r\.o|srl|sas|spa|s\.p\.a|vzw|asbl"
         r"|cvba|bvba|dac|oy|inc|llc|se|kg|co)\b\.?")


def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[._]", " ", s)
    s = re.sub(LEGAL, " ", s)
    return " ".join(re.sub(r"[^a-z0-9&+-]+", " ", s).split())


def slug(name: str) -> str:
    return "p_" + norm(name).replace(" ", "_")


@cache
def seed() -> dict:
    return yaml.safe_load(SEED.read_text(encoding="utf-8"))


def _add(conn, name, type_, aliases, eic=None) -> str:
    """Attach to the party that already owns one of these names, else create it."""
    names = [n for n in [name, *aliases] if n and norm(n)]
    q = "SELECT party_id FROM party_alias WHERE alias=?"
    hit = next((r[0] for n in names for r in conn.execute(q, (norm(n),))), None)
    pid = hit or slug(name)
    conn.execute("INSERT OR IGNORE INTO party (id, name, type, eic) VALUES (?,?,?,?)", (pid, name, type_, eic))
    if eic:
        conn.execute("UPDATE party SET eic=coalesce(eic, ?) WHERE id=?", (eic, pid))
    conn.executemany("INSERT OR IGNORE INTO party_alias (alias, party_id) VALUES (?,?)",
                     [(norm(n), pid) for n in names])
    return pid


def build(conn) -> int:
    """Seed file first (canonical names), then every BRP of ods196 (only its three public fields, R7)."""
    for name, p in seed().items():
        _add(conn, name, p["type"], p.get("aliases", []))
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='elia_ods196'").fetchone():
        for r in conn.execute("SELECT displayname, officialname, eiccode FROM elia_ods196").fetchall():
            pid = _add(conn, r["displayname"], "BRP", [r["officialname"]], r["eiccode"])
            conn.execute("UPDATE party SET type='BRP' WHERE id=? AND type IS NULL", (pid,))
    conn.commit()
    return conn.execute("SELECT count(*) FROM party").fetchone()[0]


def find(conn, name: str) -> dict | None:
    """Exact alias, else the one party whose alias starts with the name ('Aspiravi' → Aspiravi Trading)."""
    n = norm(name)
    if not n:
        return None
    rows = conn.execute("SELECT DISTINCT party_id FROM party_alias WHERE alias=?", (n,)).fetchall() or \
        conn.execute("SELECT DISTINCT party_id FROM party_alias WHERE alias LIKE ?", (n + " %",)).fetchall()
    if len(rows) != 1:
        return None
    return dict(conn.execute("SELECT * FROM party WHERE id=?", (rows[0][0],)).fetchone())


def names(conn) -> list[str]:
    """Every party name and alias as displayed: the V3 allow-list."""
    return [r[0] for r in conn.execute("SELECT name FROM party")] + list(
        {a for p in seed().values() for a in p.get("aliases", [])})


def owner_of_unit(unit: str) -> str | None:
    """Party id owning an ods179/ods202 unit, from the seed's unit patterns (None when unknown)."""
    for name, p in seed().items():
        if any(re.search(rx, unit, re.I) for rx in p.get("units", [])):
            return slug(name)
    return None
