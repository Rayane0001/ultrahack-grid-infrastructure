"""Days named by a word ("Monday evening", "gisteren", "avant-hier") are read by code in Belgian time: the model
mixed up weekdays (spec §5.4 "Times")."""
import re
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

BRUSSELS = ZoneInfo("Europe/Brussels")
WEEKDAYS = ["monday|lundi|maandag|montag", "tuesday|mardi|dinsdag|dienstag", "wednesday|mercredi|woensdag|mittwoch",
            "thursday|jeudi|donderdag|donnerstag", "friday|vendredi|vrijdag|freitag",
            "saturday|samedi|zaterdag|samstag|sonnabend", "sunday|dimanche|zondag|sonntag"]
BACK = [(2, r"day before yesterday|avant-hier|eergisteren|vorgestern"), (1, r"yesterday|last night|gisteren|gestern"),
        (0, r"today|tonight|this (?:morning|afternoon|evening)|aujourd'hui|ce (?:matin|soir)|vandaag|vanavond|"
            r"vanochtend|vanmorgen|heute")]
MONTHS = [r"jan(?:uary|vier|uari|uar)?|j[äa]nner", r"f[ée]v(?:rier)?|feb(?:ruary|ruari|ruar)?",
          r"mar(?:ch|s)?|maart|m[äa]rz", r"apr(?:il)?|avr(?:il)?", r"may|mai|mei", r"june?|juin|juni",
          r"july?|juil(?:let)?|juli", r"aug(?:ust|ustus)?|ao[uû]t", r"sept?(?:ember|embre)?",
          r"o[ck]t(?:ober|obre)?", r"nov(?:ember|embre)?", r"d[ée][cz](?:ember|embre)?"]
MONTH = "|".join(f"(?:{m})" for m in MONTHS)
DAY_MONTH = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th|er|e|\.)?\s+(?:of\s+)?({MONTH})\b\.?(?:\s+(20\d\d))?|"
                       rf"\b({MONTH})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(20\d\d))?|"
                       r"\b(\d{1,2})[/.](\d{1,2})(?:[/.](20\d\d))?\b", re.I)
# a month or a year without a day ("in November", "in 2025"): the model reads it
VAGUE = re.compile(rf"\b(?:{MONTH})\b|\b20[12]\d\b(?!\s*(?:eur|€|mw))", re.I)
WEEK = [(r"last weekend|le week-end dernier|vorig weekend|afgelopen weekend|letzte[ns]? wochenende", "last_weekend"),
        (r"this weekend|ce week-end|dit weekend|dieses wochenende|am wochenende", "weekend"),
        (r"early this week|en début de semaine|début de semaine|begin deze week|anfang (?:der|dieser) woche", "early"),
        (r"last week|la semaine dernière|vorige week|letzte woche", "last_week")]


def _month(name: str) -> int:
    return next(i for i, m in enumerate(MONTHS, 1) if re.fullmatch(m, name, re.I))


def _utc(d) -> str:
    return datetime.combine(d, time(), BRUSSELS).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def explicit(q: str, today) -> tuple | None:
    """The one calendar day written with its month ("9 novembre", "Nov 9", "09/11"), its year the latest not after
    today; None for no day or several (a range is left to the model)."""
    found = []
    for m in DAY_MONTH.finditer(q):
        d, mo, y = ((m[1], _month(m[2]), m[3]) if m[1] else (m[5], _month(m[4]), m[6]) if m[4]
                    else (m[7], int(m[8]), m[9]))
        try:
            day = date(int(y), mo, int(d)) if y else date(today.year, mo, int(d))
            if not y and day > today:
                day = date(today.year - 1, mo, int(d))
        except ValueError:
            return None  # 30 February: no such day, the search says nothing found
        found.append(day)
    return (found[0], found[0] + timedelta(days=1)) if len(set(found)) == 1 else None


def impossible(question: str) -> str | None:
    """A day written with its month that no calendar has ("30 February 2026"), as written; the model read it as
    another week (dev run, 10 Dec 2026)."""
    for m in DAY_MONTH.finditer(question):
        d, mo, y = ((m[1], _month(m[2]), m[3]) if m[1] else (m[5], _month(m[4]), m[6]) if m[4]
                    else (m[7], int(m[8]), m[9]))
        try:
            date(int(y or 2024), mo, int(d))  # 2024: a leap year, 29 February without a year exists
        except ValueError:
            return m.group().strip()
    return None


def named_day(question: str, as_of: str, lang: str | None = None) -> tuple[str, str] | None:
    """UTC bounds [start, end) of the Belgian days a question names: a written date, else a weekday (its latest
    occurrence, today included; "last Monday" excludes today), yesterday, today, a weekend or a week. None when there
    is none, or a month or year without a day, or several dates: the model's period stands."""
    q = question.lower()
    now = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
    today = now.astimezone(BRUSSELS).date()
    if days := explicit(q, today):
        return _utc(days[0]), _utc(days[1])
    if VAGUE.search(q):
        return None
    monday = today - timedelta(days=today.weekday())
    for rx, kind in WEEK:
        if re.search(rf"\b(?:{rx})\b", q):
            sat = {"last_weekend": monday - timedelta(days=2),
                   "weekend": monday + timedelta(days=5) if today.weekday() >= 5 else monday - timedelta(days=2)}
            if kind in sat:
                return _utc(sat[kind]), _utc(sat[kind] + timedelta(days=2))
            if kind == "early":
                return _utc(monday), as_of
            return _utc(monday - timedelta(days=7)), _utc(monday)
    back = next((n for n, rx in BACK if re.search(rf"\b(?:{rx})", q)), None)
    if back is None and lang == "fr" and re.search(r"\bhier\b", q):  # "hier" is "here" in Dutch
        back = 1
    if back is None:
        for wd, rx in enumerate(WEEKDAYS):
            if m := re.search(rf"\b(?:(last|dernier|vorige|letzten)\s+)?(?:{rx})", q):
                back = (today.weekday() - wd) % 7 or (7 if m.group(1) else 0)
                break
    if back is None:
        return None
    day = today - timedelta(days=back)
    return _utc(day), _utc(day + timedelta(days=1))


# "the last hour", "past 3 hours", "depuis une heure", "laatste 3 uur", "in der letzten Stunde"
HOURS_BACK = re.compile(r"\b(?:last|past|derni[èe]res?|depuis|laatste|afgelopen|voorbije|letzten?|vergangenen?|seit)\s+"
                        r"(?:(\d{1,2})\s+|une?\s+|an\s+|een\s+|einer\s+)?(?:hours?|heures?|uur|uren|stunden?)\b", re.I)


def hours_back(question: str, as_of: str) -> tuple[str, str] | None:
    """UTC bounds [start, now) of the hours back a question writes ("the last hour", "the past 3 hours"; one hour when
    no number is written, a day at most). The model got this hour wrong by one; a subtraction does not."""
    if not (m := HOURS_BACK.search(question)):
        return None
    now = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
    return (now - timedelta(hours=min(int(m[1] or 1), 24))).strftime("%Y-%m-%dT%H:%M:%SZ"), as_of


# "between 19:00 and 20:30", "entre 19h et 20h30", "tussen 19 uur en 20:30", "19:00–20:30", "7pm to 8:30pm": each
# hour written as a clock time (a bare number is a day of the month: "from 9 to 11 November")
CLOCK = r"(\d{1,2})(?:[:h](\d{2})|\s?h\b|\s?uur\b|\s?Uhr\b|(?=\s?[ap]m\b))(?:\s?([ap])m\b)?"
WINDOW = re.compile(rf"\b{CLOCK}\s*(?:and|to|until|et|à|en|tot|und|bis|-|–)\s*{CLOCK}", re.I)


def window(question: str, day_start: str) -> tuple[str, str] | None:
    """UTC bounds [start, end) of the hours a question writes, on the Belgian day that starts at day_start."""
    if not (m := WINDOW.search(question)):
        return None
    d = datetime.fromisoformat(day_start.replace("Z", "+00:00")).astimezone(BRUSSELS).date()
    out = []
    for h, mi, ap in (m.group(1, 2, 3), m.group(4, 5, 6)):
        h = int(h) % 12 + 12 * (ap.lower() == "p") if ap else int(h)
        if h > 24 or int(mi or 0) > 59:
            return None
        out.append(datetime.combine(d, time(), BRUSSELS) + timedelta(hours=h, minutes=int(mi or 0)))
    if out[1] <= out[0]:
        out[1] += timedelta(days=1)  # "23:00 to 01:00"
    return tuple(x.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") for x in out)
