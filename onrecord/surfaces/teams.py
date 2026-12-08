"""Teams bot (S2): a question in a chat gets the same answer object as on the web page, as Markdown with its links and,
for a price event, its chart; Teams' thumbs up/down feed the ratings (S5); digests and alerts are pushed to the same
conversation (P3, P4). Its own process (`onrecord teams`, port 3978), behind Caddy at /api/messages. Credentials:
CLIENT_ID, CLIENT_SECRET, TENANT_ID in .env (read by the SDK)."""
import asyncio
import base64
import json

from starlette.concurrency import run_in_threadpool

from onrecord import config, llm
from onrecord import db as dbm
from onrecord.answer import Answer
from onrecord.ask import MAX_QUESTION, ask
from onrecord.render import LANGS, t
from onrecord.render.text import markdown
from onrecord.tags import profiles

PORT = 3978
FAILED = "The answer failed; the error is in the journal."
MAX_CHARS = 20_000  # Teams refuses messages over about 28 KB; links make the HTML longer than the Markdown
TYPING_EVERY = 3  # seconds: Teams hides the indicator after a few seconds
tasks: set[asyncio.Task] = set()  # answers run after the HTTP reply (Teams gives a request 15 s); kept from the GC


def reply(question: str, conversation: str, service_url: str | None) -> Answer | str:
    """One question from one Teams conversation (U4: the conversation id is the only thing stored about the user)."""
    question = " ".join(question.split())[:MAX_QUESTION]
    if not question:
        return "Ask a question about Belgian balancing, Elia, CREG or a market party."
    conn = dbm.connect()
    try:
        a = ask(question, conn=conn, user=f"teams:{conversation}", channel="teams")
        conn.execute("UPDATE user SET conversation = ? WHERE id = ?", (json.dumps({"service_url": service_url}),
                                                                         f"teams:{conversation}"))
        conn.commit()
        return a
    except Exception as e:  # said to the user and journaled, never swallowed
        dbm.log(conn, "error", f"teams answer failed: {e!r}"[:300])
        return llm.BUSY if isinstance(e, llm.LLMBusy) else FAILED
    finally:
        conn.close()


def parts(a: Answer) -> list[str]:
    """The answer as Teams Markdown, split at line boundaries when too long for one message."""
    text = markdown(a).replace("<sub>", "_").replace("</sub>", "_")
    out = [""]
    for block in text.split("\n\n"):
        if out[-1] and len(out[-1]) + len(block) > MAX_CHARS:
            out.append("")
        out[-1] += ("\n\n" if out[-1] else "") + block
    return out


def messages(a: Answer | str) -> list:
    """Teams activities for one answer: text, the chart inline on the last part, thumbs feedback on the last part."""
    from microsoft_teams.api import Attachment, MessageActivityInput

    if isinstance(a, str):
        return [MessageActivityInput(text=a)]
    out = [MessageActivityInput(text=p) for p in parts(a)]
    if a.chart:
        from onrecord.render.chart import png

        out[-1].add_attachments(Attachment(content_type="image/png", name="chart.png",
                                           content_url="data:image/png;base64," + base64.b64encode(png(a.chart))
                                           .decode()))
    if a.id:
        out[-1].add_feedback()
    return out


def rate(activity_id: str, reaction: str) -> bool:
    """Teams thumbs up/down on an answer message → its rating (S5)."""
    conn = dbm.connect()
    try:
        row = conn.execute("SELECT answer_id FROM teams_sent WHERE activity_id = ?", (activity_id,)).fetchone()
        if not row:
            return False
        rating = {"like": "useful", "dislike": "not_useful"}.get(reaction)
        if not rating:
            return False
        conn.execute("UPDATE answer_log SET rating = ? WHERE id = ? AND channel = 'teams'", (rating, row[0]))
        conn.commit()
        return True
    finally:
        conn.close()


def sent(activity_id: str, answer_id: int) -> None:
    conn = dbm.connect()
    try:
        conn.execute("INSERT OR REPLACE INTO teams_sent VALUES (?, ?)", (activity_id, answer_id))
        conn.commit()
    finally:
        conn.close()


def welcome(locale: str | None) -> str:
    lang = (locale or "en")[:2].lower()
    return t(lang if lang in LANGS else "en", "teams_welcome", profiles=", ".join(profiles()))[0]


def app():
    if missing := config.missing().get("teams"):
        raise RuntimeError(f"Teams is not configured: {', '.join(missing)} missing in .env")
    from microsoft_teams.api import MessageActivity, TypingActivityInput
    from microsoft_teams.apps import ActivityContext, App

    bot = App()

    async def answer(ctx, text: str):
        a = ctx.activity
        work = asyncio.ensure_future(run_in_threadpool(reply, text, a.conversation.id, a.service_url))
        while not work.done():
            await ctx.send(TypingActivityInput())
            await asyncio.wait({work}, timeout=TYPING_EVERY)
        result = work.result()
        for m in messages(result):
            out = await ctx.send(m)
        if isinstance(result, Answer) and result.id:
            sent(out.id, result.id)

    @bot.on_message
    async def on_message(ctx: ActivityContext[MessageActivity]):
        text = ctx.activity.strip_mentions_text().text or ""  # in a group chat the text starts with "@On Record"
        task = asyncio.create_task(answer(ctx, text))
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    @bot.on_message_submit_feedback
    async def on_feedback(ctx):
        a = ctx.activity
        if not rate(a.reply_to_id or "", a.value.action_value.reaction):
            conn = dbm.connect()
            dbm.log(conn, "error", f"teams feedback not recorded: message {a.reply_to_id}")
            conn.close()

    @bot.on_install_add
    async def on_install(ctx):
        await ctx.send(welcome(ctx.activity.locale))

    return bot


def push(conn, user: dict, answer=None, text: str | None = None) -> None:
    """digest.deliver: a digest or an alert to a conversation that wrote to the bot before."""
    service_url = json.loads(user["conversation"] or "{}").get("service_url")

    async def send():
        bot = app()
        await bot.initialize()
        for m in messages(answer if answer else text):
            out = await bot.send(user["id"].removeprefix("teams:"), m, service_url=service_url)
        if answer and answer.id:
            sent(out.id, answer.id)

    asyncio.run(send())


def main() -> None:
    asyncio.run(app().start(port=PORT))
