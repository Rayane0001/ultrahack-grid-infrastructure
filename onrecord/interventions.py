"""O7: how much a person had to do. Interventions are logged by `onrecord journal note` and by the scripts a person
runs (deploy); those before that command are in interventions.yaml with where they are written down."""
from pathlib import Path

import yaml

from onrecord import db as dbm

FILE = Path(__file__).with_name("interventions.yaml")


def note(conn, text: str) -> None:
    if not text.strip():
        raise ValueError("say what was done")
    dbm.log(conn, "human", text.strip())


def listed(conn) -> list[dict]:
    rows = [{**x, "source": x["evidence"]} for x in yaml.safe_load(FILE.read_text(encoding="utf-8"))]
    rows += [{"at": r["at"], "what": r["text"], "source": "journal"}
             for r in conn.execute("SELECT at, text FROM journal WHERE kind = 'human'")]
    return sorted(rows, key=lambda x: x["at"], reverse=True)


def summary(conn) -> dict:
    """Since the first worker start on this database: days, collections done and failed, restarts."""
    start = conn.execute("SELECT min(at) FROM journal WHERE kind = 'job' AND text = 'worker started'").fetchone()[0]
    if not start:
        return {"since": None}
    one = lambda sql: conn.execute(sql, (start,)).fetchone()[0]  # noqa: E731
    return {"since": start, "days": one("SELECT julianday('now') - julianday(?)"),
            "collected": one("SELECT count(*) FROM journal WHERE kind = 'collected' AND at >= ?"),
            "failed": one("SELECT count(*) FROM journal WHERE kind = 'error' AND text LIKE 'collection of %' AND "
                          "at >= ?"),
            "restarts": one("SELECT count(*) - 1 FROM journal WHERE kind = 'job' AND text = 'worker started' AND "
                            "at >= ?")}
