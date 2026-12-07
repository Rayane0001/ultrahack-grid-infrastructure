"""MCP server (S6): the core as tools for the assistants Elia already has. Each tool returns the answer object, with
its sources, receipt and rejected count, exactly as the other surfaces receive it."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from mcp.server import MCPServer

from onrecord.ask import ask as _ask

server = MCPServer("On Record")


def _answer(question, language, as_of, qtype=None, given=None) -> dict:
    return _ask(question, channel="mcp", user="mcp:local", language=language, as_of=as_of, qtype=qtype,
                given=given).to_dict()


@server.tool()
def ask(question: str, language: str | None = None, as_of: str | None = None) -> dict:
    """Ask On Record any question about Belgian balancing, Elia, CREG and market parties. as_of: ISO UTC instant,
    to answer only from what was public then. language: en, fr, nl or de (default: the question's)."""
    return _answer(question, language, as_of)


@server.tool()
def party_brief(party: str, language: str = "en", as_of: str | None = None) -> dict:
    """What to know about an organisation before meeting it: registers, outages, press, its own quotes (Q4)."""
    return _answer(f"What should I know about {party}?", language, as_of, "Q4", {"party": party})


@server.tool()
def event(day: str, language: str = "en", as_of: str | None = None) -> dict:
    """A Belgian day's imbalance price event: what happened, drivers, precedents (Q2). day: YYYY-MM-DD."""
    start = datetime.fromisoformat(day).replace(tzinfo=ZoneInfo("Europe/Brussels")).astimezone(ZoneInfo("UTC"))
    end = start + timedelta(days=1)
    span = {"period_from": f"{start:%Y-%m-%dT%H:%M:%SZ}", "period_to": f"{end:%Y-%m-%dT%H:%M:%SZ}"}
    return _answer(f"What happened to imbalance prices on {day}?", language, as_of, "Q2", span)


@server.tool()
def positions(topic: str, language: str = "en", as_of: str | None = None) -> dict:
    """Who supports or opposes an Elia proposal, each with its exact quote, and the tally (Q5)."""
    return _answer(f"Who supports {topic}, who opposes it, and why?", language, as_of, "Q5", {"topic": topic})


@server.tool()
def file_status(file: str, language: str = "en", as_of: str | None = None) -> dict:
    """Where a regulatory file stands (CREG or ACER decision, e.g. B3047): dated timeline and next step (Q3)."""
    return _answer(f"Where does {file} stand, and what is the next step?", language, as_of, "Q3", {"topic": file})


def main() -> None:
    server.run("stdio")
