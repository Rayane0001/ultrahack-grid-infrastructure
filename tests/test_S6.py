"""S6: an MCP client asks Q5 and receives the same answer object as the other surfaces."""
import json

import anyio
from fakes import fake_llm
from mcp import Client

from onrecord.ask import ask
from onrecord.facts import positions
from onrecord.surfaces import mcp

AS_OF = "2026-11-12T12:00:00Z"


def call(tool, args):
    async def go():
        async with Client(mcp.server) as client:
            return await client.call_tool(tool, args)
    return anyio.run(go)


def test_mcp_client_gets_the_q5_answer(db, monkeypatch):
    positions.load(db)
    db.commit()
    fake_llm(monkeypatch, choose=[])  # Q5 is typed by the tool: the model is never asked to understand it
    r = call("positions", {"topic": "FRR activation strategy", "as_of": AS_OF})
    got = r.structured_content or json.loads(r.content[0].text)
    direct = ask("Who supports FRR activation strategy, who opposes it, and why?", conn=db, as_of=AS_OF, qtype="Q5",
                 language="en", given={"topic": "FRR activation strategy"}).to_dict()
    assert got["type"] == "Q5" and [x["text"] for x in got["lines"]] == [x["text"] for x in direct["lines"]]
    assert got["lines"][0]["kind"] == "quote" and got["lines"][0]["source"]["url"].startswith("https://www.creg.be/")
    assert got["receipt"]["quotes_verified"] == 3


def test_tools_listed():
    async def go():
        async with Client(mcp.server) as client:
            return {t.name for t in (await client.list_tools()).tools}
    assert anyio.run(go) == {"ask", "party_brief", "event", "positions", "file_status"}
