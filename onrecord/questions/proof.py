"""F12: "are you sure?" after an answer. Each line of that answer, how it was made, and its check redone now: the
query re-run against the source, the quote searched again in the stored letter. Written by code; no model call."""
import json
import os
import re
from datetime import datetime, timedelta

import httpx

from onrecord import db as dbm
from onrecord.answer import Answer, Line, Searched, Source
from onrecord.db import fact_dict
from onrecord.questions import Candidates, Item
from onrecord.render import SEP, day, hm, num, t
from onrecord.render.text import linked
from onrecord.verify import quote_ok

TIMEOUT = 10  # seconds per query: the reader waits
RECENT = 60  # minutes: "explain this error" is about the failure the reader just saw
ERROR = re.compile(r"\b(?:error|failure|failed|fail|crash\w*|went wrong)\b|\berreur\b|\b[ée]chec\b|[ée]chou\w*|"
                   r"mal pass[ée]|\bfout\b|\bmislukt\w*|\bging er mis\b|\bfehler\w*|schiefgelaufen|"
                   r"fehlgeschlagen", re.I)


def rerun(url: str) -> list[float]:
    """Every number in the query's reply now."""
    r = httpx.get(url, timeout=TIMEOUT, follow_redirects=True)
    r.raise_for_status()
    out, todo = [], [r.json()]
    while todo:
        x = todo.pop()
        if isinstance(x, dict | list):
            todo += x.values() if isinstance(x, dict) else x
        elif isinstance(x, int | float) and not isinstance(x, bool):
            out.append(float(x))
    return out


def quantities(line: Line, lang: str) -> list[str]:
    """The line's linked figures (F3) without times: what a reply can hold as is."""
    return [f for f in re.findall(r'class="fig"[^>]*>([^<]+)<', linked(line)) if ":" not in f]


def with_unit(figure: str, text: str) -> str:
    """1,234.34 → '1,234.34 EUR/MWh' as written in the line, its minus sign too (-1,000 was shown as 1,000, live,
    10 Dec 2026): the reader sees which value was found."""
    m = re.search(r"(?:(?<![\w.,])-)?" + re.escape(figure) + r"(?:\s?(?:EUR/MWh|MW|%))?", text)
    return m.group() if m else figure


def in_reply(figure: str, numbers: list[float], lang: str) -> bool:
    """1,440 is in a reply holding -1439.866: same value at the decimals shown, sign aside (a shortfall is negative)."""
    thousands, dot = SEP[lang]
    digits = figure.replace(thousands, "").replace("\u202f", "").replace("\xa0", "").replace(dot, ".")
    shown = len(digits.split(".")[1]) if "." in digits else 0
    return any(round(abs(n), shown) == float(digits) for n in numbers)


def check(conn, line: Line, lang: str) -> Item:
    src = line.source
    if line.kind == "quote":
        facts = [fact_dict(r) for r in conn.execute(
            f"SELECT * FROM fact WHERE id IN ({','.join('?' * len(line.fact_ids))})", line.fact_ids)]
        found = bool(facts) and all(quote_ok(conn, f) for f in facts)
        text, allowed = t(lang, "proof_quote" if found else "proof_quote_lost", source=src.title,
                          day=day(src.published, lang))
    elif line.kind == "absence":
        text, allowed = t(lang, "proof_absence")
    elif not src and not line.query:
        text, allowed = t(lang, "proof_code")
    elif line.query:
        wanted = quantities(line, lang)
        try:
            numbers = rerun(line.query)
        except (httpx.HTTPError, ValueError) as e:  # told to the reader on the line; the journal keeps why
            numbers = None
            dbm.log(conn, "error", f"proof: query did not answer: {e!r}"[:300], url=line.query)
        found = [with_unit(f, line.text) for f in wanted if numbers is not None and in_reply(f, numbers, lang)]
        text, allowed = (t(lang, "proof_query", source=src.title if src else "-", values=", ".join(found) or "-",
                           found=num(len(found), lang), quantities=num(len(wanted), lang)) if numbers is not None
                         else t(lang, "proof_query_lost", source=src.title if src else "-"))
    else:
        n = len(quantities(line, lang))
        text, allowed = t(lang, "proof_source" if n else "proof_source_words", figures=num(n, lang), source=src.title,
                          day=day(src.published, lang), seen=day(src.first_seen, lang))
    return Item(Line(kind=line.kind, text=f"«{line.text}» {text}", fact_ids=line.fact_ids, source=src,
                     query=line.query), allowed + [line.text], [])  # whole: a disputed value is in it


def errors(conn, lang: str, as_of: str) -> list[Item]:
    """"How often are you wrong?": the last run measured by then on the questions held out, with the page listing
    each one."""
    run = conn.execute("SELECT at, measures FROM eval_run WHERE at <= ? ORDER BY at DESC LIMIT 1", (as_of,)).fetchone()
    if not run:
        return []
    m = json.loads(run["measures"])
    text, allowed = t(lang, "proof_errors", day=day(run["at"], lang), wrong=num(m["wrong"], lang),
                      questions=num(m["questions"], lang))
    src = Source("Scoreboard (ours)", os.environ.get("PUBLIC_URL", "") + "/scoreboard", run["at"], run["at"])
    return [Item(Line(kind="fact", text=text, source=src), allowed, [])]


def failure(conn, user: str, prev: dict | None, as_of: str, lang: str) -> Item | None:
    """"Explain this error" after "the answer failed": the journal's line for this reader's failed question, since
    their last answer and within the hour (it got "not covered" from the full-text search, Teams, 10 Dec 2026)."""
    since = (datetime.fromisoformat(as_of.replace("Z", "+00:00")) - timedelta(minutes=RECENT)).strftime(
        "%Y-%m-%dT%H:%M:%SZ")
    last = prev and conn.execute("SELECT at FROM answer_log WHERE id = ?", (prev.get("answer"),)).fetchone()
    row = conn.execute("SELECT at, text FROM journal WHERE kind = 'error' AND json_extract(data, '$.user') = ? "
                       "AND at > ? AND at <= ? ORDER BY id DESC LIMIT 1", (user, max(since, last and last[0] or ""),
                                                                         as_of)).fetchone()
    if not row:
        return None
    text, allowed = t(lang, "proof_failed", time=hm(row["at"]), error=row["text"].split(": ", 1)[-1])
    src = Source("Journal (ours)", os.environ.get("PUBLIC_URL", "") + "/journal", row["at"], row["at"])
    return Item(Line(kind="fact", text=text, source=src), allowed, [])


def search(conn, u: dict, as_of: str, profile: str | None) -> Candidates:
    lang, answer_id = u["language"], u.get("answer")
    row = answer_id and conn.execute("SELECT at, answer FROM answer_log WHERE id = ?", (answer_id,)).fetchone()
    searched = Searched(["your previous answer"], as_of[:10], as_of[:10], 1 if row else 0)
    if not row:  # "are you a ChatGPT wrapper?": how any answer is made, and where its errors are counted
        text, allowed = t(lang, "proof_ask_first")
        ask_first = Item(Line(kind="absence", text=text), allowed, [])
        return Candidates([], searched, extra=[*errors(conn, lang, as_of), ask_first],
                          notice=f'{t(lang, "proof_nothing")[0]} {t(lang, "proof_method")[0]}')
    prev = Answer.from_dict(json.loads(row["answer"]))
    head, allowed = t(lang, "proof_head", lines=num(len(prev.lines), lang), day=day(row["at"], lang),
                      time=hm(row["at"]))
    items = [check(conn, line, lang) for line in prev.lines]
    if prev.reading:  # the one sentence the model writes: said what it is and what was checked on it
        text, allowed = t(lang, "proof_reading")
        items.append(Item(Line(kind="reading", text=f"«{prev.reading}» {text}"), allowed + [prev.reading], []))
    return Candidates(items, searched, ordered=True, notice=head)
