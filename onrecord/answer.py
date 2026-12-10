"""The answer object: the one contract between the core and every surface (spec §11)."""
from dataclasses import asdict, dataclass, field

KINDS = ("fact", "quote", "reading", "prediction", "absence", "tally")


@dataclass
class Source:
    title: str
    url: str
    published: str
    first_seen: str
    stale_since: str | None = None  # D7: collection down since this date
    dead_link: bool = False  # V4


@dataclass
class Line:
    kind: str
    text: str
    fact_ids: list[str] = field(default_factory=list)
    source: Source | None = None
    query: str | None = None
    why: str | None = None  # U6: the profile rule that selected the item
    summary: str | None = None  # F6: our English claim under a quote in another language
    age_months: int | None = None  # V11: months since the source was published, from 1 (market data: none)
    old: bool = False  # V11: past the limit of its kind of source
    links: list[list[str]] = field(default_factory=list)  # a second source behind the line's figures: [title, url]

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"unknown line kind {self.kind!r}")


@dataclass
class Searched:
    sources: list[str]
    start: str
    end: str
    documents: int


@dataclass
class Receipt:
    links_ok: int = 0
    quotes_verified: int = 0
    figures_recomputed: int = 0
    lines_rejected: int = 0
    seconds: float = 0.0
    sources: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)  # D8: what was just collected


@dataclass
class Answer:
    type: str
    language: str
    as_of: str
    lines: list[Line]
    searched: Searched
    receipt: Receipt
    reading: str | None = None
    brief_available: bool = False
    chart: dict | None = None
    notice: str | None = None  # e.g. "no profile: unfiltered" (U7), "not covered" (F7), refusal (V10)
    id: int | None = None  # answer_log row, for ratings (S5)
    # F13: the model's own reasoning, apart from the lines: position, points (kind, text, basis), confidence,
    # least_sure, model, read (record lines given), deleted (sentences removed by code)
    analysis: dict | None = None
    left_out: str | None = None  # U8: a digest's items checked and left out for the profile, shown folded
    read: str | None = None  # F14: how the question was read, written by code
    choices: list[str] | None = None  # F15: the two readings offered when the model and code disagree

    def to_dict(self) -> dict:
        d = asdict(self)
        d["searched"]["from"], d["searched"]["to"] = d["searched"].pop("start"), d["searched"].pop("end")
        if d["analysis"] is None:  # present only when asked for: every other answer keeps its shape
            del d["analysis"]
        if d["left_out"] is None:
            del d["left_out"]
        for x in d["lines"]:  # a second source: only on the lines that have one
            if not x["links"]:
                del x["links"]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Answer":
        d = dict(d)
        s = dict(d["searched"])
        s["start"], s["end"] = s.pop("from"), s.pop("to")
        lines = [Line(**{**x, "source": Source(**x["source"]) if x.get("source") else None}) for x in d["lines"]]
        return cls(**{**d, "lines": lines, "searched": Searched(**s), "receipt": Receipt(**d["receipt"])})
