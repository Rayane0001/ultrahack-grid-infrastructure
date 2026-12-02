"""Product tags (U3) and profiles (U1): every fact carries the profiles whose topics or datasets it touches."""
import re
from functools import cache
from pathlib import Path

import yaml

PROFILES_FILE = Path(__file__).with_name("profiles.yaml")


@cache
def profiles() -> dict:
    return yaml.safe_load(PROFILES_FILE.read_text())


def tag(text: str = "", dataset: str | None = None) -> list[str]:
    low = text.lower()
    return sorted(k for k, p in profiles().items()
                  if (dataset and dataset in p["datasets"])
                  or any(re.search(rf"\b{re.escape(t.lower())}", low) for t in p["topics"]))
