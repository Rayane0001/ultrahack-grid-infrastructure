"""Product tags (U3) and profiles (U1): every fact carries the profiles whose topics or datasets it touches."""
import re
from functools import cache
from pathlib import Path

import yaml

PROFILES_FILE = Path(__file__).with_name("profiles.yaml")


@cache
def profiles() -> dict:
    return yaml.safe_load(PROFILES_FILE.read_text(encoding="utf-8"))


def label(p: dict, lang: str) -> str:
    """A profile's name in the answer's language (FR, NL and DE answers named it in English, jury pass 10 Dec 2026)."""
    return p["label"] if lang == "en" else p["labels"][lang]


def tag(text: str = "", dataset: str | None = None) -> list[str]:
    low = text.lower()
    return sorted(k for k, p in profiles().items()
                  if (dataset and dataset in p["datasets"])
                  or any(re.search(rf"\b{re.escape(t.lower())}", low) for t in p["topics"]))


STOPWORDS = {"en": "the and of to is that", "fr": "le la les des et est que pour",
             "nl": "de het en van een is dat voor", "de": "der die das und ist nicht für"}


def language(text: str) -> str:
    """Language of a text by its commonest function words (en, fr, nl, de)."""
    words = f" {' '.join(re.findall(r'[a-zäöüéèàç]+', text.lower()[:20000]))} "
    return max(STOPWORDS, key=lambda lang: sum(words.count(f" {w} ") for w in STOPWORDS[lang].split()))
