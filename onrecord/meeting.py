"""F16: the meeting card, a company brief to print or forward: the first answer's lines in the order of the brief's
Company X example (what matters for the meeting, the positions, what was not found), then the rest of the full brief."""
import json

from onrecord.answer import Answer
from onrecord.render import day, t

ORDER = ("fact", "tally", "prediction", "reading", "quote", "absence")


def card(conn, answer_id: int, channel: str = "web") -> Answer | None:
    """None when the answer is no company brief, or names no company of the record (nothing to brief on)."""
    from onrecord.ask import ask

    row = conn.execute("SELECT answer FROM answer_log WHERE id = ?", (answer_id,)).fetchone()
    first = Answer.from_dict(json.loads(row[0])) if row else None
    ids = [f for x in first.lines for f in x.fact_ids] if first and first.type == "Q4" else []
    party = ids and conn.execute(f"SELECT p.name FROM fact f JOIN party p ON p.id = f.party_id WHERE f.id IN "
                                 f"({','.join('?' * len(ids))}) LIMIT 1", ids).fetchone()
    if not party:
        return None
    lang = first.language
    brief = ask(party[0], conn=conn, channel=channel, qtype="Q4", given={"party": party[0]}, language=lang,
                as_of=first.as_of, brief=True)
    top = sorted(first.lines, key=lambda x: ORDER.index(x.kind))
    brief.lines = top + [x for x in brief.lines if x.text not in {y.text for y in top}]
    brief.notice = t(lang, "card_notice", party=party[0], day=day(first.as_of, lang))[0]
    brief.brief_available = False
    return brief
