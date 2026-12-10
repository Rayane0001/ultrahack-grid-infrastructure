"""The answer as a Teams Adaptive Card (S2): the web page's layout. The date first, the line's kind as a word, its text,
then its source and query one tap away; the chart inside the card; the receipt last. Same answer object, same words."""
import json

from onrecord.answer import Answer, Line
from onrecord.render import analysis as block
from onrecord.render import day, word
from onrecord.render.text import notes, read, receipt, rows_csv

COLOR = {"fact": "Accent", "tally": "Accent", "quote": "Good", "reading": "Warning", "prediction": "Warning",
         "absence": "Attention"}
MAX_BYTES = 20_000  # Teams refuses a message over about 28 KB; long briefs go out as several cards


def text(value: str, **style) -> dict:
    return {"type": "TextBlock", "text": value, "wrap": True, **style}


def row(line: Line, lang: str) -> dict:
    s = line.source
    stamp = []
    if s:
        d, month, year = day(s.published, lang).split()
        stamp = [text(f"{d} {month[:3]}", weight="Bolder", wrap=False), text(year, isSubtle=True, size="Small",
                                                                              spacing="None", wrap=False)]
    links = [f"[{s.title}]({s.url})"] if s else []
    if line.query and line.query != (s and s.url):
        links.append(f"[{word(lang, 'query')}]({line.query})")
    if rows := rows_csv(line.query):  # F17
        links.append(f"[{word(lang, 'rows_csv')}]({rows})")
    links += [f"[{title}]({url})" for title, url in line.links]
    what = [text(word(lang, line.kind), weight="Bolder", size="Small", color=COLOR[line.kind]), text(line.text,
                                                                                                    spacing="Small")]
    if line.summary:
        what.append(text(f"_{word(lang, 'summary_ours')}: {line.summary}_", isSubtle=True, spacing="Small"))
    what += [text(n, size="Small", color="Warning", spacing="Small") for n in notes(line, lang)]
    if links:
        what.append(text(" · ".join(links), size="Small", isSubtle=True, spacing="Small"))
    columns = [{"type": "Column", "width": "52px", "items": stamp},
               {"type": "Column", "width": "stretch", "items": what}]
    items = [{"type": "ColumnSet", "columns": columns}] if stamp else what  # Teams refuses a card with an empty column
    return {"type": "Container", "separator": True, "spacing": "Medium", "items": items}


def cards(a: Answer, chart_url: str | None = None) -> list[dict]:
    """One card, or several for a long brief, each under Teams' size limit; the end (chart, receipt) on the last."""
    lang = a.language
    head = [text(f"_{x}_", isSubtle=True) for x in read(a) + ([a.notice] if a.notice else [])]
    end = []
    if a.reading:
        end.append({"type": "Container", "style": "emphasis", "spacing": "Medium", "items": [
            text(word(lang, "reading"), weight="Bolder", size="Small", color="Warning"), text(a.reading)]})
    if a.analysis:  # ours: one emphasised container, apart from the rows
        end.append({"type": "Container", "style": "emphasis", "spacing": "Medium",
                    "items": [text(m, spacing="Small") for m in block.markdown(a)]})
    if chart_url:
        title = a.chart.get("title") or ""
        alt = title.get("text") if isinstance(title, dict) else title
        end.append({"type": "Image", "url": chart_url, "altText": alt,
                    "spacing": "Medium", "msteams": {"allowExpand": True},
                    "selectAction": {"type": "Action.OpenUrl", "url": chart_url}})
    if a.left_out:  # U8: folded under "More", opened by a tap
        end.append({"type": "ActionSet", "actions": [{"type": "Action.ToggleVisibility", "title": word(lang, "more"),
                                                       "targetElements": ["left-out"]}]})
        end.append(text(a.left_out, id="left-out", isVisible=False, isSubtle=True, size="Small"))
    if a.lines:  # a command's reply ("digest daily") checked nothing: no receipt
        end.append(text(receipt(a), size="Small", isSubtle=True, spacing="Medium"))
    bodies, plain = [head], [read(a) + ([a.notice] if a.notice else [])]
    for line in a.lines:
        r = row(line, lang)
        if bodies[-1] and len(json.dumps(bodies[-1] + [r])) > MAX_BYTES:
            bodies.append([])
            plain.append([])
        bodies[-1].append(r)
        plain[-1].append(f"{word(lang, line.kind)}: {line.text}")
    bodies[-1] += end
    out = [{"type": "AdaptiveCard", "$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "version": "1.5",
            "msteams": {"width": "Full"}, "body": b, "fallbackText": "\n".join(p)}  # shown where a card cannot be
           for b, p in zip(bodies, plain, strict=True)]
    taps = [(word(lang, "brief_button"), "yes")] if a.brief_available else []
    taps += [(f"{i}. {c}", str(i)) for i, c in enumerate(a.choices or [], 1)]  # F15
    if a.lines and a.type not in ("proof", "profile", "digest"):  # each tap is a question, sent as if typed
        taps.append((word(lang, "ask_sure"),) * 2)  # F12
        if a.type == "Q2":
            taps.append((word(lang, "ask_spike"),) * 2)  # Q7
        if a.type == "Q3" and any(x.kind == "quote" for x in a.lines):  # Q5, the file carried by the follow-up (F11)
            taps.append((word(lang, "ask_sides"),) * 2)
        if block.offered(a):  # F13, last: where three taps are taken, "analysis" is still typed
            taps.append((word(lang, "analysis_button"),) * 2)
    if taps:
        out[-1]["actions"] = [{"type": "Action.Submit", "title": title,
                               # messageBack: the chat shows the button's words, the bot gets the value (imBack
                               # posted "@On Record yes" in the reader's name for "Full brief", 10 Dec)
                               "data": {"msteams": {"type": "messageBack", "displayText": title, "text": value}}}
                              for title, value in taps[:3]]
    return out
