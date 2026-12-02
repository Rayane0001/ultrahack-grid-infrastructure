"""What every question handler returns: prepared items, each a displayable line with the values code inserted."""
from dataclasses import dataclass, field

from onrecord.answer import Line, Searched, Source


@dataclass
class Item:
    line: Line
    allowed: list[str]  # V2 origins: every value code inserted into line.text (verify.fill / render.t)
    facts: list[dict]  # the fact rows behind the line (V1 quote check, V5 dates)
    source_name: str | None = None  # sources.yaml name, for D7 staleness

    @property
    def key(self) -> str:
        return self.line.fact_ids[0]


@dataclass
class Candidates:
    items: list[Item]  # sorted best first; the model picks at most 3 for the first answer, the brief shows all
    searched: Searched
    extra: list[Item] = field(default_factory=list)  # tally and absence lines added by code outside the limit
    chart: dict | None = None
    reading: Item | None = None  # a code-made reading line (e.g. neighbouring prices), never from the model


def item(fact: dict, text: str, allowed: list[str], kind: str = "fact", source_name: str | None = None,
         facts: list[dict] | None = None, **line) -> Item:
    """A line about one fact (or several: pass all in facts, the first gives the source)."""
    facts = facts or [fact]
    src = Source(title=fact["source_title"], url=fact["url"], published=fact["published"],
                 first_seen=fact["first_seen"])
    return Item(Line(kind=kind, text=text, fact_ids=[f["id"] for f in facts], source=src, query=fact.get("query"),
                     **line), allowed, facts, source_name)
