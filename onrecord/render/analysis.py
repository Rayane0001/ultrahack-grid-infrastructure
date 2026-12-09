"""The analysis block (F13) on each surface: under the sourced lines and apart from them, said to be ours. Every
point shows the lines of the record it rests on, or that it rests on none."""
import html

from onrecord.answer import Answer
from onrecord.render import day, t, word


def offered(a: Answer) -> bool:
    """The answer has lines to reason on and no analysis yet."""
    return bool(a.lines) and not a.analysis and a.type not in ("proof", "profile", "digest")


def note(a: Answer) -> str:
    x = a.analysis
    return t(a.language, "analysis_note", model=x["model"], read=x["read"], deleted=x["deleted"])[0]


def confidence(a: Answer) -> str:
    x, lang = a.analysis, a.language
    out = t(lang, "a_confidence", level=word(lang, f"level_{x['confidence']}"))[0]
    return f"{out} {word(lang, 'a_least_sure')} {x['least_sure']}" if x["least_sure"] else out


def rests(b: dict, lang: str) -> str:
    """One line of the record under a point: its kind as a word, its text, its source and date."""
    src = f" [{b['title']} · {word(lang, 'published')} {day(b['published'], lang)} · {b['url']}]" if b["url"] else ""
    return f"{word(lang, b['kind'])}  {b['text']}{src}"


def plain(a: Answer) -> list[str]:
    if not a.analysis:
        return []
    x, lang = a.analysis, a.language
    out = [word(lang, "analysis"), f"   {note(a)}", f"   {word(lang, 'a_position')}  {x['position']}"]
    for p in x["points"]:
        out.append(f"   {word(lang, 'a_' + p['kind'])}  {p['text']}")
        out += [f"      {word(lang, 'a_rests')}: {rests(b, lang)}" for b in p["basis"]] or \
               [f"      ({word(lang, 'a_own')})"]
    return [*out, f"   {confidence(a)}"]


def markdown(a: Answer) -> list[str]:
    if not a.analysis:
        return []
    x, lang = a.analysis, a.language
    out = [f"**{word(lang, 'analysis')}**  \n_{note(a)}_", f"**{word(lang, 'a_position')}** {x['position']}"]
    for p in x["points"]:
        basis = "; ".join(f"[{b['title']}, {day(b['published'], lang)}]({b['url']})" if b["url"]
                          else word(lang, b["kind"]) for b in p["basis"])
        under = f"{word(lang, 'a_rests')}: {basis}" if basis else word(lang, "a_own")
        out.append(f"**{word(lang, 'a_' + p['kind'])}** {p['text']}  \n_{under}_")
    return [*out, f"_{confidence(a)}_"]


def as_html(a: Answer) -> list[str]:
    if not a.analysis:
        return []
    x, lang, e = a.analysis, a.language, html.escape
    out = [f'<section class="analysis"><h3><span class="kind">{word(lang, "analysis")}</span></h3>'
           f'<p class="src">{e(note(a))}</p>'
           f'<p class="position"><span class="kind">{word(lang, "a_position")}</span> {e(x["position"])}</p><ul>']
    for p in x["points"]:
        basis = "".join(
            f'<div class="src">{word(lang, "a_rests")}: <span class="kind">{word(lang, b["kind"])}</span> '
            f'{e(b["text"])}' + (f' · <a href="{e(b["url"], quote=True)}">{e(b["title"])}</a> · '
                                f'{word(lang, "published")} {day(b["published"], lang)}' if b["url"] else "") + "</div>"
            for b in p["basis"]) or f'<div class="src">{word(lang, "a_own")}</div>'
        out.append(f'<li><span class="kind">{word(lang, "a_" + p["kind"])}</span> {e(p["text"])}{basis}</li>')
    return [*out, f'</ul><p class="src">{e(confidence(a))}</p></section>']
