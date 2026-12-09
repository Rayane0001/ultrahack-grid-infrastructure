"""Visible words and numbers in EN, FR, NL, DE (F6). Inserted values are the allowed origins of V2."""
from datetime import datetime
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from onrecord.verify import fill

LANGS = ("en", "fr", "nl", "de")
BRUSSELS = ZoneInfo("Europe/Brussels")
SEP = {"en": (",", "."), "fr": (" ", ","), "nl": (".", ","), "de": (".", ",")}  # thousands, decimal


@cache
def labels() -> dict:
    return yaml.safe_load(Path(__file__).with_name("labels.yaml").read_text(encoding="utf-8"))


def word(lang: str, key: str):
    return labels()[key][lang]


def t(lang: str, key: str, **values) -> tuple[str, list[str]]:
    return fill(word(lang, key), **values)


def num(x: float, lang: str, decimals: int = 0, signed: bool = False) -> str:
    thousands, dot = SEP[lang]
    s = f"{abs(x):,.{decimals}f}".replace(",", "\0").replace(".", dot).replace("\0", thousands)
    return ("-" if x < 0 else "+" if signed and x > 0 else "") + s


def mw(x: float, lang: str, signed: bool = False) -> str:
    return f"{num(x, lang, signed=signed)} MW"


def eur(x: float, lang: str) -> str:
    return f"{num(x, lang, 2)} EUR/MWh"


def local(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(BRUSSELS)


def day(iso: str, lang: str) -> str:
    """'9 November 2026'. A date without a time is a Belgian calendar day already."""
    d = local(iso) if "T" in iso else datetime.fromisoformat(iso)
    return f"{d.day} {word(lang, 'months')[d.month - 1]} {d.year}"


def hm(iso: str) -> str:
    return local(iso).strftime("%H:%M")


def when(iso: str, lang: str) -> str:
    """'9 November 2026, 18:54 (Belgian time)': stored UTC, shown in Belgian time, labelled."""
    return f"{day(iso, lang)}, {hm(iso)} ({word(lang, 'belgian_time')})"
