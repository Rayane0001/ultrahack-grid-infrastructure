"""Profiles at answer time: choosing one (U7), stated rarity (U5) and the rule that selected an item (U6)."""
import re

from onrecord.render import day, mw, num, t
from onrecord.tags import label, profiles, tag

START = "2024-05-22"
COMMAND = re.compile(r"^\s*(?:profile|profil|profiel)\s*[:=]?\s*(.+?)\s*$", re.I)


def match(text: str, loose: bool = False) -> str | None:
    """The profile a text names: its key, label or a topic; loose (after "profile") also accepts one word of it."""
    low = text.lower().strip(" .!?")
    for key, p in profiles().items():
        names = {key, p["label"].lower(), *(x.lower() for x in p["topics"])}
        if low in names or (loose and any(w in names for w in re.split(r"[\s/,]+", low))):
            return key
    return None


def command(text: str, has_profile: bool) -> str | None:
    """'profile mFRR' always sets the profile; a bare product name does so while no profile is set."""
    if m := COMMAND.match(text):
        if key := match(m.group(1), loose=True):
            return key
        raise ValueError(f"unknown profile {m.group(1)!r}: choose one of {', '.join(profiles())}")
    return match(text) if not has_profile and len(text.split()) <= 3 else None


def why(key: str, fact: dict, lang: str, named: bool = False) -> tuple[str, list[str]] | None:
    """The rule of profile `key` that makes this fact rare (U5), stated for the user (U6); None = keep silent. named:
    the question names this product ("anything new on batteries?"), so every change to its units counts."""
    p, f = profiles()[key], fact["payload"]
    rare, name, kind = p["rare"], label(p, lang), f.get("template") or fact["kind"]
    if key not in fact["tags"]:
        return None
    if kind == "event":
        if "price_percentile" in rare and f["level"] in ("top1", "bottom1"):
            return t(lang, "why_price", profile=name, pct=num(rare["price_percentile"], lang), start=day(START, lang))
        if "imbalance_rank" in rare and f["rank"] <= rare["imbalance_rank"]:
            return t(lang, "why_imbalance", profile=name, n=num(rare["imbalance_rank"], lang), start=day(START, lang))
    elif kind == "outage" and "outage_mw" in rare and f["lost_mw"] >= rare["outage_mw"]:
        return t(lang, "why_outage", profile=name, mw=mw(rare["outage_mw"], lang))
    elif kind == "change":
        if f["change"] == "new_unit" and "new_unit_mw" in rare and f["mw"] >= rare["new_unit_mw"]:
            return t(lang, "why_new_unit", profile=name, mw=mw(rare["new_unit_mw"], lang))
        if f["change"] == "new_brp" and rare.get("new_brp"):
            return t(lang, "why_new_brp", profile=name)
        if named and key in tag(f"{f.get('name', '')} {f.get('fuel', '')}"):  # a 24.9 MW battery is below the 25 MW
            # rule, not below a question about batteries (h-q1-en-feluy); a PV plant is not a battery
            return t(lang, "why_named", profile=name)
    elif fact["kind"] == "step":
        return t(lang, "why_step", profile=name)
    elif fact["kind"] == "news":  # tagged with the product: a story on it, whoever it names (VRT, 9 Dec: a pumped
        # storage hill reached no storage reader)
        return t(lang, "why_news" if fact.get("party_type") in p["party_kinds"] else "why_news_topic", profile=name)
    return None


def why_any(profile: str | None, fact: dict, lang: str, named: bool = False):
    """With a profile, its rule; without one (unfiltered), the first profile whose rule holds."""
    for key in [profile] if profile else profiles():
        if reason := why(key, fact, lang, named):
            return reason
    if fact["kind"] == "news" and not (profile and fact["tags"]):  # a market story the press filter kept, on no
        return t(lang, "why_news_any")  # other product, is the week's news for every reader (Q1 ranks it after theirs)
    return None
