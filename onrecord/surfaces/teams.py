"""Teams bot (S2): a question in a chat gets the same answer object as on the web page, as Markdown with its links;
digests and alerts are pushed to the same conversation (P3, P4). Its own process (`onrecord teams`, port 3978),
behind Caddy at /api/messages. Credentials: CLIENT_ID, CLIENT_SECRET, TENANT_ID in .env (read by the SDK)."""
import asyncio
import json

from starlette.concurrency import run_in_threadpool

from onrecord import config
from onrecord import db as dbm
from onrecord.ask import MAX_QUESTION, ask
from onrecord.render.text import markdown

PORT = 3978
FAILED = "The answer failed; the error is in the journal."


def reply(question: str, conversation: str, service_url: str | None) -> str:
    """One question from one Teams conversation (U4: the conversation id is the only thing stored about the user)."""
    question = " ".join(question.split())[:MAX_QUESTION]
    if not question:
        return "Ask a question about Belgian balancing, Elia, CREG or a market party."
    conn = dbm.connect()
    try:
        out = markdown(ask(question, conn=conn, user=f"teams:{conversation}", channel="teams"))
        conn.execute("UPDATE user SET conversation = ? WHERE id = ?", (json.dumps({"service_url": service_url}),
                                                                         f"teams:{conversation}"))
        conn.commit()
        return out
    except Exception as e:  # said to the user and journaled, never swallowed
        dbm.log(conn, "error", f"teams answer failed: {e!r}"[:300])
        return FAILED
    finally:
        conn.close()


def app():
    if missing := config.missing().get("teams"):
        raise RuntimeError(f"Teams is not configured: {', '.join(missing)} missing in .env")
    from microsoft_teams.api import MessageActivity
    from microsoft_teams.apps import ActivityContext, App

    bot = App()

    @bot.on_message
    async def on_message(ctx: ActivityContext[MessageActivity]):
        a = ctx.activity
        await ctx.send(await run_in_threadpool(reply, a.text or "", a.conversation.id, a.service_url))

    return bot


def push(conn, user: dict, answer=None, text: str | None = None) -> None:
    """digest.deliver: a digest or an alert to a conversation that wrote to the bot before."""
    service_url = json.loads(user["conversation"] or "{}").get("service_url")

    async def send():
        bot = app()
        await bot.initialize()
        await bot.send(user["id"].removeprefix("teams:"), markdown(answer) if answer else text, service_url=service_url)

    asyncio.run(send())


def main() -> None:
    asyncio.run(app().start(port=PORT))
