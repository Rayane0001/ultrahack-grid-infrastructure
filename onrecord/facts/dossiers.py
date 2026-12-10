"""Dossier timelines (Q3): the dated steps of a rule change, each with its source, as known at as_of."""
import re

from onrecord import db as dbm

ORDER = ["consultation_opened", "consultation_closed", "elia_report", "proposal_to_creg", "decision",
         "entry_into_force", "next_step"]
DRAFT = re.compile(r"^\W*(?:projet de d[ée]cision|ontwerp(?:beslissing| van beslissing)|entwurf|draft decision)", re.I)
# CREG titles its files in French: a short English label by code, first pattern that matches; figures and codes
# are copied from the title, nothing else is added
ENGLISH = [(r"plan d.impl[ée]mentation .*flexibilit", "flexibility needs assessment (FNA) implementation plan"),
           (r"besoins (?:estim[ée]s )?en flexibilit", "flexibility needs assessment (FNA) report"),
           (r"r[ée]sultats de la mise aux ench[èe]res.*?capacit[ée] (\d{4}-\d{4})", "CRM auction results, delivery {}"),
           (r"contrat[- ]type de capacit", "CRM capacity contract"),
           (r"contr[ôo]le de la disponibilit", "CRM availability test procedure"),
           (r"r[èe]gles de fonctionnement du CRM|r[ée]mun[ée]ration de capacit", "CRM functioning rules"),
           (r"[ée]ch[ée]ance infrajournali[èe]re", "intraday capacity calculation methodology (Core)"),
           (r"capacit[ée] pour le march[ée] journalier", "day-ahead capacity calculation methodology"),
           (r"Belgique - Grande-Bretagne", "allocation and nomination rules, Belgium-Great Britain border"),
           (r"puissance r[ée]active", "reactive power services contract"),
           (r"multi-NEMO", "multi-NEMO arrangements"),
           (r"transfert d.[ée]nergie", "energy transfer rules"),
           (r"\bBSP\b.*\bmFRR\b", "T&C BSP mFRR"),  # a bare 'mFRR' or 'aFRR' is in other files' titles too
           (r"\bBSP\b.*\baFRR\b", "T&C BSP aFRR"),
           (r"accord d.exploitation de bloc", "LFC block operational agreement"),
           (r"proc[ée]dures de repli", "fallback procedures (Core)"),
           (r"stabilisation de la fr[ée]quence", "frequency containment reserve (FCR) rules"),
           (r"acc[èe]s flexible.*stockage", "flexible grid access of a storage unit"),
           (r"obligation de service public", "public service obligation costs"),
           (r"\btarif", "tariffs")]


def timeline(conn, dossier_id: str, as_of: str) -> list[dict]:
    steps = dbm.visible(conn, as_of, "kind='step' AND dossier_id=?", (dossier_id,))
    return sorted(steps, key=lambda f: (f["payload"]["date"], ORDER.index(f["payload"]["step"])))


def draft(title: str) -> bool:
    """'Projet de décision': the regulator's draft, its next step the final decision."""
    return bool(DRAFT.search(title))


def english(title: str) -> str | None:
    """The English label of a French CREG title, or None when no known term matches (the title is shown as is)."""
    for pattern, label in ENGLISH:
        if m := re.search(pattern, title, re.I):
            return label.format(*m.groups())
    return None
