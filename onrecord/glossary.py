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


def file_titles(topic: str | None) -> str | None:
    """The title pattern of the file a topic names as people say it (glossary 'files'), or None."""
    return next((f["title"] for f in load().get("files", []) if any(
        re.search(rf"(?<!\w){re.escape(w)}(?!\w)", topic or "", re.I) for w in f["say"])), None)
