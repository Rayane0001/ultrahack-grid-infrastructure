"""Dossier timelines (Q3): the dated steps of a rule change, each with its source, as known at as_of."""
from onrecord import db as dbm

ORDER = ["consultation_opened", "consultation_closed", "elia_report", "proposal_to_creg", "decision",
         "entry_into_force", "next_step"]


def timeline(conn, dossier_id: str, as_of: str) -> list[dict]:
    steps = dbm.visible(conn, as_of, "kind='step' AND dossier_id=?", (dossier_id,))
    return sorted(steps, key=lambda f: (f["payload"]["date"], ORDER.index(f["payload"]["step"])))
