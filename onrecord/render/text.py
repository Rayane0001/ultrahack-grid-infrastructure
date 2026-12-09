"""One answer object, rendered for each surface: plain text (CLI, email), Markdown (Teams), HTML (web, email)."""
import html
import re
from datetime import datetime

from onrecord.answer import Answer, Line
from onrecord.render import LANGS, day, local, num, t, word
from onrecord.render import analysis as block
from onrecord.verify import NUMBER


def receipt(a: Answer) -> str:
    r = a.receipt
    return t(a.language, "receipt", sources=len(r.sources), links=r.links_ok, quotes=r.quotes_verified,
             figures=r.figures_recomputed, rejected=r.lines_rejected, seconds=num(r.seconds, a.language, 1))[0]


def notes(line: Line, lang: str) -> list[str]:
    """Flags under a line: why for you (U6), age (F5), collection down (D7), dead link (V4)."""
    out = [f"{word(lang, 'why')}: {line.why}"] if line.why else []
    if line.age_months:
        out.append(t(lang, "age", months=line.age_months)[0])
    if (s := line.source) and s.stale_since:
        since = day(s.stale_since, lang) if s.stale_since != "never" else "-"
        out.append(t(lang, "stale", source=s.title, since=since)[0])
    if s and s.dead_link:
        out.append(word(lang, "dead_link"))
    return out


def source_text(line: Line, lang: str) -> str:
    s = line.source
    return f"[{s.title} · {word(lang, 'published')} {day(s.published, lang)} · {s.url}]" if s else ""


def plain(a: Answer) -> str:
    lang, out = a.language, [a.notice] if a.notice else []
    for i, line in enumerate(a.lines, 1):
        out.append(f"{i}. {word(lang, line.kind)}  {line.text}")
        if line.summary:
            out.append(f"   {word(lang, 'summary_ours')}: {line.summary}")
        if line.source:
            out.append(f"   {source_text(line, lang)}")
        if line.query and line.query != (line.source and line.source.url):
            out.append(f"   {word(lang, 'query')}: {line.query}")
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
    lang, out = a.language, [f"_{a.notice}_"] if a.notice else []
    for i, line in enumerate(a.lines, 1):
        s = line.source
        src = f" [{s.title}, {day(s.published, lang)}]({s.url})" if s else ""
        q = f" · [{word(lang, 'query')}]({line.query})" if line.query else ""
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


def linked(line: Line) -> str:
    """F3: every figure of a code-written line links to its query or computation."""
    text = html.escape(line.text, quote=False)  # element text: an escaped apostrophe (&#x27;) would be linked as "27"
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


def html_lines(a: Answer, bare: bool = False) -> str:
    """bare: the lines alone (a view of /ahead), without the notice, the offer of the brief and the receipt."""
    lang, out = a.language, [f'<p class="notice">{html.escape(a.notice)}</p>'] if a.notice and not bare else []
    out.append("<ol class=\"lines\">")
    for line in a.lines:
        s = line.source
        src = (f'<div class="src"><a href="{html.escape(s.url, quote=True)}">{html.escape(s.title)}</a> · '
               f'{word(lang, "published")} {day(s.published, lang)}</div>') if s else ""
        summary = f'<div class="summary">{word(lang, "summary_ours")}: {html.escape(line.summary)}</div>' \
            if line.summary else ""
        flags = "".join(f'<div class="flag">{html.escape(n)}</div>' for n in notes(line, lang))
        out.append(f'<li class="line {line.kind}">{stamp(line, lang)}<div class="what">'
                   f'<span class="kind">{word(lang, line.kind)}</span> '
                   f'<span class="text">{linked(line)}</span>{summary}{src}{flags}</div></li>')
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

