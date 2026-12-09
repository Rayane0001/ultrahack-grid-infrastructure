"""Market and topic words in four languages (glossary.yaml): one line adds a market or a topic."""
import re
from functools import cache
from pathlib import Path

import yaml


@cache
def load() -> dict:
    return yaml.safe_load(Path(__file__).with_name("glossary.yaml").read_text(encoding="utf-8"))


def market_words(code: str) -> list[str]:
    return load()["markets"].get(code, [])


def mentions_market(text: str, code: str) -> bool:
    return any(re.search(rf"\b{re.escape(w)}\b", text or "", re.I) for w in market_words(code))
