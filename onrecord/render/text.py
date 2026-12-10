"""One answer object, rendered for each surface: plain text (CLI, email), Markdown (Teams), HTML (web, email)."""
import html
import re
from datetime import datetime, timedelta
from urllib.parse import parse_qsl, urlencode

from onrecord.answer import Answer, Line, Searched
from onrecord.render import LANGS, day, local, num, t, when, word
from onrecord.render import analysis as block
from onrecord.tags import label, profiles
from onrecord.verify import NUMBER

ELIA_API = "https://opendata.elia.be/api/explore/"


def receipt(a: Answer) -> str:
    r = a.receipt
    return t(a.language, "receipt", sources=len(r.sources), links=r.links_ok, quotes=r.quotes_verified,
             figures=r.figures_recomputed, rejected=r.lines_rejected, seconds=num(r.seconds, a.language, 1))[0]


ASKED = ("Q1", "Q2", "figure", "other")  # the handlers that search the period asked


def reading(u: dict, lang: str, searched: Searched | None = None) -> str:
    """F14: how the question was read, from the understood fields; the period asked, in Belgian days (the searched
    dates are UTC days: "9 November in the evening" read back as "8 to 9 November"), else the one searched (a company
    brief searches 12 months whatever day the meeting is)."""
    parts = [word(lang, f"read_{u.get('metric') or 'figure' if u['type'] == 'figure' else u['type']}")]
    if u.get("market"):
        parts.append(t(lang, "read_market", country=u["market"])[0])
    parts += [x for x in (u.get("party"), u.get("topic")) if x]
    if u["type"] in ASKED and u.get("period_from") and u.get("period_to"):  # an end at 00:00 is the day before's end
        start, end = u["period_from"], (local(u["period_to"]) - timedelta(seconds=1)).isoformat()
    else:
        start, end = (searched.start, searched.end) if searched else (None, None)
    if start:
        a, b = day(start, lang), day(end, lang)
        parts.append(a if a == b else t(lang, "read_period", start=a, end=b)[0])
    return " · ".join(parts)


def age(line: Line, lang: str) -> str:
    """V11: 'old source · published 14 months ago'."""
    m = line.age_months
    n = t(lang, "age_years_n", n=m // 12)[0] if m >= 24 else word(lang, "age_month_1") if m == 1 else \
        t(lang, "age_months_n", n=m)[0]
    said = t(lang, "age_words", age=n)[0]
    return f"{word(lang, 'old_source')} · {said}" if line.old else said


def fresh_age(line: Line, lang: str) -> str:
    """V11 on the page: ' · 10 months ago' beside the publication date; an old source keeps its flag."""
    if not line.age_months or line.old:
        return ""
    n = word(lang, "age_month_1") if line.age_months == 1 else t(lang, "age_months_n", n=line.age_months)[0] \
        if line.age_months < 24 else t(lang, "age_years_n", n=line.age_months // 12)[0]
    return f" · {t(lang, 'age_ago', age=n)[0]}"


def read(a: Answer) -> list[str]:
    """F14 for text surfaces: how the question was read, and how to correct it."""
    return [f"{a.read} {word(a.language, 'read_fix')}"] if a.read else []


def choices(a: Answer) -> list[str]:
    """F15: the two readings to choose from."""
    return [f"{i}. {c}" for i, c in enumerate(a.choices or [], 1)]


def notes(line: Line, lang: str, web: bool = False) -> list[str]:
    """Flags under a line: why for you (U6), age (V11), collection down (D7), dead link (V4). web: a fresh source's
    age is said beside its date instead (one row less on a phone)."""
    out = [f"{word(lang, 'why')}: {line.why}"] if line.why else []
    if line.age_months and (line.old or not web):
        out.append(age(line, lang))
    if (s := line.source) and s.stale_since:
        out.append(t(lang, "stale_never", source=s.title)[0] if s.stale_since == "never" else
                   t(lang, "stale_read", source=s.title, since=when(s.stale_since, lang))[0])
    if s and s.dead_link:
        out.append(word(lang, "dead_link"))
    return out


def source_text(line: Line, lang: str) -> str:
    s = line.source
    return f"[{s.title} · {word(lang, 'published')} {day(s.published, lang)} · {s.url}]" if s else ""


def rows_csv(query: str | None) -> str | None:
    """F17: the rows behind a figure: its Elia query exported as CSV, same select, where and grouping, every row."""
    if not query or not query.startswith(ELIA_API) or "/records?" not in query:
        return None
    base, _, params = query.partition("?")
    keep = [(k, v) for k, v in parse_qsl(params) if k not in ("limit", "offset")]
    return base.removesuffix("/records") + "/exports/csv?" + urlencode(keep)


def sides(a: Answer) -> str:
    """F17: the positions of an answer as a Markdown table to paste in a note, each quote word for word."""
    lang, cell = a.language, lambda x: " ".join(x.split()).replace("|", "\\|")
    shape = re.compile(re.escape(word(lang, "quote_line")).replace(r"\{party\}", "(?P<party>.+?)")
                       .replace(r"\{stance\}", "(?P<stance>.+?)").replace(r"\{quote\}", "(?P<quote>.*)") + "$", re.S)
    head = word(lang, "sides_head")
    rows = [head, "|---" * head.count("|", 1) + "|"]
    for x in a.lines:
        if x.kind == "quote" and x.source and (m := shape.match(x.text)):
            rows.append(f"| {cell(m['party'])} | {cell(m['stance'])} | {cell(m['quote'])} | "
                        f"[{cell(x.source.title)}]({x.source.url}) | {day(x.source.published, lang)} |")
    return "\n".join(rows)


def plain(a: Answer) -> str:
    lang, out = a.language, read(a) + ([a.notice] if a.notice else []) + choices(a)
    for i, line in enumerate(a.lines, 1):
        out.append(f"{i}. {word(lang, line.kind)}  {line.text}")
        if line.summary:
            out.append(f"   {word(lang, 'summary_ours')}: {line.summary}")
        if line.source:
            out.append(f"   {source_text(line, lang)}")
        if line.query and line.query != (line.source and line.source.url):
            out.append(f"   {word(lang, 'query')}: {line.query}")
        out += [f"   {title}: {url}" for title, url in line.links]
        out += [f"   {n}" for n in notes(line, lang)]
    if a.reading:
        out.append(f"{word(lang, 'reading')}  {a.reading}")
    out += block.plain(a)
    if a.brief_available:
        out.append(word(lang, "brief_offer"))
    if block.offered(a):
        out.append(word(lang, "analysis_offer"))
    if a.left_out:  # U8
        out.append(f"{word(lang, 'more')}: {a.left_out}")
    return "\n".join([*out, receipt(a)])


def markdown(a: Answer) -> str:
    lang, out = a.language, [f"_{x}_" for x in read(a) + ([a.notice] if a.notice else [])] + choices(a)
    for i, line in enumerate(a.lines, 1):
        s = line.source
        src = f" [{s.title}, {day(s.published, lang)}]({s.url})" if s else ""
        q = f" · [{word(lang, 'query')}]({line.query})" if line.query else ""
        q += "".join(f" · [{title}]({url})" for title, url in line.links)
        out.append(f"{i}. **{word(lang, line.kind)}** {line.text}{src}{q}")
        if line.summary:
            out.append(f"   _{word(lang, 'summary_ours')}: {line.summary}_")
        out += [f"   _{n}_" for n in notes(line, lang)]
    if a.reading:
        out.append(f"**{word(lang, 'reading')}** {a.reading}")
    out += block.markdown(a)
    if a.brief_available:
        out.append(word(lang, "brief_offer"))
    if block.offered(a):
        out.append(word(lang, "analysis_offer"))
    if a.left_out:  # U8
        out.append(f"_{word(lang, 'more')}: {a.left_out}_")
    return "\n\n".join([*out, f"<sub>{receipt(a)}</sub>"])


FIGURE = re.compile(rf"(?:{NUMBER.pattern})(?::\d+)*")  # a time (18:54) is one figure, one link
MONTHS = "|".join(m for lang in LANGS for m in word(lang, "months"))
NOT_FIGURE = re.compile(rf"\d{{1,2}}\.? (?:{MONTHS}) \d{{4}}|\b(?:19|20)\d\d\b"  # dates, years
                        r"|[A-Z]{2,} \d{1,2}\b(?![.,]\d)|[A-Za-z)]\d+")  # unit names (DOEL 4), ids (ods202, B3047)


SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-ZÀ-Ý«\"(\[])")
HEAD = 220  # characters: past this, a list's first item is the head (three lines on a 360 px screen)


def first_sentence(text: str) -> tuple[str, str]:
    """R12: the plain point, and the detail folded under it."""
    head, rest = (SENTENCE.split(text, maxsplit=1) + [""])[:2]
    if len(head) > HEAD and (cut := head.rfind("; ", 0, HEAD)) > 0:
        head, rest = head[:cut + 1], f"{head[cut + 2:]} {rest}".strip()
    return head, rest


def linked(line: Line, part: str | None = None) -> str:
    """F3: every figure of a code-written line links to its query or computation. part: a piece of the line."""
    # element text: an escaped apostrophe (&#x27;) would be linked as "27"
    text = html.escape(line.text if part is None else part, quote=False)
    if not line.query or line.kind == "quote":
        return text
    q = html.escape(line.query, quote=True)
    skip = [m.span() for m in NOT_FIGURE.finditer(text)]

    def link(m):
        inside = any(a <= m.start() < b for a, b in skip)
        return m.group() if inside else f'<a class="fig" href="{q}">{m.group()}</a>'
    return FIGURE.sub(link, text)


def stamp(line: Line, lang: str) -> str:
    """The row's date in the left column, like a departure time."""
    if not line.source:
        return '<span class="when"></span>'
    d = local(line.source.published) if "T" in line.source.published else datetime.fromisoformat(line.source.published)
    return (f'<time class="when" datetime="{line.source.published}"><b>{d.day} {word(lang, "months")[d.month - 1][:3]}'
            f"</b><small>{d.year}</small></time>")


def folded(line: Line, lang: str) -> str:
    """R12: the first sentence shown, the rest one tap away; a quote is shown whole, word for word."""
    head, rest = (line.text, "") if line.kind == "quote" else first_sentence(line.text)
    more = f'<details><summary>{word(lang, "details")}</summary>{linked(line, rest)}</details>' if rest else ""
    return f'<span class="text">{linked(line, head)}</span>{more}'


def html_lines(a: Answer, bare: bool = False, web: bool = True) -> str:
    """bare: the lines alone (a view of /ahead), without the notice, the offer of the brief and the receipt.
    web: on the page, where the ask box is (an email says how to correct the reading in words instead)."""
    lang, notice, pick = a.language, a.notice, False
    hint = t(lang, "no_profile", profiles=", ".join(profiles()))[0]
    if web and notice and hint in notice:  # U7 on the page: one tap per product, under the answer, not above it
        notice = notice.replace(hint, "").replace(t(lang, "first_contact")[0], "").strip()
        pick = True
    out = [f'<p class="notice">{html.escape(notice)}</p>'] if notice and not bare else []
    if a.read and not bare:  # F14: the box above still holds the question, to say it otherwise
        fix = f'<a href="#q">{word(lang, "read_fix_web")}</a>' if web else html.escape(word(lang, "read_fix"))
        out.insert(0, f'<p class="read">{html.escape(a.read)} {fix}</p>')
    if a.choices and not web:
        out.append("".join(f"<p>{html.escape(c)}</p>" for c in choices(a)))
    elif a.choices:  # F15: each reading is a button; the reply "1" or "2" answers it
        out.append('<form class="more choices" method="post" action="/ask">' + "".join(
            f'<button name="q" value="{i}">{i}. {html.escape(c)}</button>' for i, c in enumerate(a.choices, 1))
            + "</form>")
    out.append("<ol class=\"lines\">")
    for line in a.lines:
        s = line.source
        csv = (f' · <a href="{html.escape(rows, quote=True)}">{word(lang, "rows_csv")}</a>'
               if (rows := rows_csv(line.query)) else "")
        csv += "".join(f' · <a href="{html.escape(url, quote=True)}">{html.escape(title)}</a>'
                       for title, url in line.links)
        src = (f'<div class="src"><a href="{html.escape(s.url, quote=True)}">{html.escape(s.title)}</a> · '
               f'{word(lang, "published")} {day(s.published, lang)}{fresh_age(line, lang)}{csv}</div>') if s else ""
        summary = f'<div class="summary">{word(lang, "summary_ours")}: {html.escape(line.summary)}</div>' \
            if line.summary else ""
        flags = "".join(f'<div class="flag">{html.escape(n)}</div>' for n in notes(line, lang, web=True))
        out.append(f'<li class="line {line.kind}">{stamp(line, lang)}<div class="what">'
                   f'<span class="kind">{word(lang, line.kind)}</span> '
                   f'{folded(line, lang)}{summary}{src}{flags}</div></li>')
    out.append("</ol>")
    if a.reading:
        out.append(f'<p class="line reading"><span class="kind">{word(lang, "reading")}</span> '
                   f'{html.escape(a.reading)}</p>')
    if bare:
        return "\n".join(out)
    out += block.as_html(a)
    if a.brief_available:
        out.append(f'<p class="brief-offer">{word(lang, "brief_offer")}</p>')
    if a.left_out:  # U8: folded, never a fourth line
        out.append(f'<details class="left-out"><summary>{word(lang, "more")}</summary>'
                   f'{html.escape(a.left_out)}</details>')
    if pick:
        out.append('<form class="more profile-pick" method="post" action="/ask">'
                   f'<span>{html.escape(t(lang, "first_contact")[0])}</span>' + "".join(
                       f'<button name="q" value="profile {k}">{html.escape(label(p, lang))}</button>'
                       for k, p in profiles().items()) + "</form>")
    out.append(f'<p class="receipt">{html.escape(receipt(a))}</p>')
    return "\n".join(out)


def note(a: Answer) -> tuple[str, str]:
    """F10: copy for a note: the lines with numbered sources (title, date, link); (plain text, HTML)."""
    lang, sources, body = a.language, [], []
    for line in a.lines:
        ref = ""
        if s := line.source:
            key = (s.title, s.url, s.published)
            if key not in sources:
                sources.append(key)
            ref = f" [{sources.index(key) + 1}]"
        body.append((f"{word(lang, line.kind)}: {line.text}{ref}", line))
    text = "\n".join(b for b, _ in body) + f"\n\n{word(lang, 'sources')}:\n" + "\n".join(
        f"[{i}] {ti}, {day(p, lang)}, {u}" for i, (ti, u, p) in enumerate(sources, 1))
    items = "".join(f"<p>{html.escape(b)}</p>" for b, _ in body)
    refs = "".join(f'<li>{html.escape(ti)}, {day(p, lang)}, <a href="{html.escape(u, quote=True)}">'
                   f"{html.escape(u)}</a></li>" for ti, u, p in sources)
    return text, f"{items}<p><b>{word(lang, 'sources')}</b></p><ol>{refs}</ol>"

