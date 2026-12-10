"""Verification in code, never by a second model (§7). Each check returns what failed; the caller drops the line."""
import re
from functools import cache
from pathlib import Path

GIVEN_NAMES = Path(__file__).with_name("given_names.txt")
HONORIFIC = r"(?:Mr|Mrs|Ms|Dr|Prof|M|Mme|Mlle|Dhr|Mevr|Herr|Frau)\.?"
# Capitalised words that are never a party or a person: they may appear in a reading line.
VOCAB = set(
    """Elia CREG ACER ENTSO-E ENTSO EU Europe European Belgium Belgian Belgique Belgie België Belgien France French
Netherlands Dutch Germany German Luxembourg UK Tihange Doel aFRR mFRR FRR FCR BSP BRP TSO DSO CRM EUR MW MWh
GW GWh January February March April May June July August September October November December Monday Tuesday
Wednesday Thursday Friday Saturday Sunday The This That These Those It Its In On At As For With By But And Or
If When While Both Prices Price A An No Not All Most Some""".split())
NUMBER = re.compile(r"\d+(?:[.,  ]\d+)*")


def norm(s: str) -> str:
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("–", "-")
    return re.sub(r"[\s\xad]+", " ", s).strip().lower()


def dehyphen(s: str) -> str:
    return re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", s)


def quote_found(quote: str, text: str) -> bool:
    """V1: word for word in the stored text, whitespace and line-break hyphenation normalised."""
    q = norm(quote)
    return bool(q) and (q in norm(text) or q in norm(dehyphen(text)) or norm(dehyphen(quote)) in norm(dehyphen(text)))


def quote_ok(conn, fact: dict) -> bool:
    p = fact["payload"]
    row = conn.execute("SELECT text FROM doc WHERE id = ?", (p.get("doc_id"),)).fetchone()
    return bool(row and row["text"] and quote_found(p.get("quote", ""), row["text"]))


def fill(template: str, **values) -> tuple[str, list[str]]:
    """Text assembled by code: every inserted value is an allowed origin for V2 (values must come from facts)."""
    return template.format(**values), [str(v) for v in values.values()]


def stray_figures(text: str, allowed=()) -> list[str]:
    """V2: digits in the text that no allowed value (inserted by code, or a verified quote) accounts for."""
    for a in sorted(set(allowed), key=len, reverse=True):
        if a:
            text = text.replace(a, " ")
    return NUMBER.findall(text)


@cache
def given_names() -> frozenset[str]:
    return frozenset(GIVEN_NAMES.read_text(encoding="utf-8").split())


def _words(text: str):
    """(word, starts_sentence) for each capitalised or acronym-like token."""
    for m in re.finditer(r"[A-ZÀ-Ý][\w&'-]*", text):
        before = text[:m.start()].rstrip()
        yield m.group(), (not before or before[-1] in ".!?:;\"(")


def stray_names(text: str, names=(), language: str = "en") -> list[str]:
    """V3: capitalised words in model-written text found neither in `names` nor in plain vocabulary.

    names: the party table's names and aliases, plus the texts of the facts offered (their terms are sourced).

    shortcut: capitalisation heuristic, no NER; in German every noun is capitalised, so only acronyms are checked there.
    """
    known = {w.lower() for n in names for w in re.findall(r"[\w&'-]+", n)} | {w.lower() for w in VOCAB}
    out = []
    for w, first in _words(text):
        w = re.sub(r"'s?$", "", w)
        acronym = w.isupper() and len(w) > 1
        if {w.lower(), w.lower().removesuffix("s")} & known or (first or language == "de") and not acronym:
            continue
        out.append(w)
    return out


def names_person(text: str, party_names=()) -> bool:
    """V10: a sentence that names a person (honorific + name, or a known given name + capitalised word)."""
    if re.search(rf"\b{HONORIFIC}\s+[A-ZÀ-Ý][a-zà-ÿ]", text):
        return True
    parties = " ".join(party_names).lower()
    for m in re.finditer(r"\b([A-ZÀ-Ý][a-zà-ÿ]+)\s+((?:van |de |der |den |von |le |la )?[A-ZÀ-Ý][\w'-]+)", text):
        if m.group(1) in given_names() and m.group(0).lower() not in parties:
            return True
    return False


def dates_ok(fact: dict) -> bool:
    """V5: a fact needs both its publication date (source) and its first-seen date (ours)."""
    iso = re.compile(r"\d{4}-\d\d-\d\d(T\d\d:\d\d(:\d\d)?Z?)?$")
    return all(iso.match(fact.get(k) or "") for k in ("published", "first_seen"))


# a count spelled out by the model ("three forced outages"): only code writes a count (jury pass, 10 Dec 2026)
COUNT_WORDS = re.compile(r"\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twice|dozens?|"
                         r"deux|trois|quatre|cinq|sept|huit|neuf|dix|douze|"
                         r"twee|drie|vier|vijf|zes|zeven|acht|negen|tien|elf|twaalf|"
                         r"zwei|drei|fünf|sechs|sieben|neun|zehn|zwölf)\b", re.I)


def model_counts(text: str) -> list[str]:
    return [f"count written by the model: {w}" for w in COUNT_WORDS.findall(text)]


def check_line(text: str, *, kind: str, allowed=(), names=(), language="en") -> list[str]:
    """All text checks on one displayed line; returns the reasons it must be dropped (empty = keep)."""
    reasons = [f"figure without origin: {f}" for f in stray_figures(text, allowed)]
    if kind == "reading":  # names inside code-inserted values come from sources; the rest must be known
        rest = text
        for a in sorted(set(allowed), key=len, reverse=True):
            rest = rest.replace(a, " ") if a else rest
        reasons += [f"name not in party table: {w}" for w in stray_names(rest, names, language)]
    if names_person(text, names):
        reasons.append("names a person (R7)")
    return reasons
