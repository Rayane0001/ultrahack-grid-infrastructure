"""Teams bot (S2): a question in a chat gets the same answer object as on the web page, as an Adaptive Card with its
links and chart, the step now running shown while it works; Teams' thumbs up/down feed the ratings (S5); digests and
alerts are pushed to the same conversation (P3, P4). Its own process (`onrecord teams`, port 3978), behind Caddy at
/api/messages. Credentials: CLIENT_ID, CLIENT_SECRET, TENANT_ID in .env (read by the SDK)."""
import asyncio
import json

from starlette.concurrency import run_in_threadpool

from onrecord import config, llm
from onrecord import db as dbm
from onrecord.answer import Answer
from onrecord.ask import MAX_QUESTION, ask
from onrecord.render import LANGS, t, word
from onrecord.render.card import cards
from onrecord.surfaces.web import chart_url
from onrecord.tags import profiles

PORT = 3978
FAILED = "The answer failed; the error is in the journal."
STATUS_EVERY = 1  # seconds: Teams accepts one request a second on a stream
CLOSE_WAIT = 10  # seconds for Teams to take the answer as the stream's last message, before it goes out plain
NEXT = {"understand": "search", "search": "choose", "choose": "verify", "verify": "verify",  # step ended: now running
        "analysis": "verify"}  # F13, after the lines: no status of its own, the last one stays
tasks: set[asyncio.Task] = set()  # answers run after the HTTP reply (Teams gives a request 15 s); kept from the GC


def reply(question: str, conversation: str, service_url: str | None, progress=None) -> Answer | str:
    """One question from one Teams conversation (U4: the conversation id is the only thing stored about the user)."""
    question = " ".join(question.split())[:MAX_QUESTION]
    if not question:
        return "Ask a question about Belgian balancing, Elia, CREG or a market party."
    conn = dbm.connect()
    try:
        a = ask(question, conn=conn, user=f"teams:{conversation}", channel="teams", progress=progress)
        conn.execute("UPDATE user SET conversation = ? WHERE id = ?", (json.dumps({"service_url": service_url}),
                                                                         f"teams:{conversation}"))
        conn.commit()
        return a
    except Exception as e:  # said to the user and journaled with whose it was, never swallowed
        dbm.log(conn, "error", f"teams answer failed: {e!r}"[:300], user=f"teams:{conversation}")
        return llm.BUSY if isinstance(e, llm.LLMBusy) else FAILED
    finally:
        conn.close()


def messages(a: Answer | str) -> list:
    """Teams activities for one answer: Adaptive Cards (the chart inside), thumbs feedback on the last one."""
    from microsoft_teams.api import Attachment, MessageActivityInput

    if isinstance(a, str):
        return [MessageActivityInput(text=a)]
    out = [MessageActivityInput().add_attachments(Attachment(content_type="application/vnd.microsoft.card.adaptive",
                                                             content=c))
           for c in cards(a, chart_url(a.id) if a.chart and a.id else None)]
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


def language(locale: str | None) -> str:
    lang = (locale or "en")[:2].lower()
    return lang if lang in LANGS else "en"


def welcome(locale: str | None) -> str:
    return t(language(locale), "teams_welcome", profiles=", ".join(profiles()))[0]


async def answer(ctx, text: str, stream) -> None:
    """The step now running is shown under the question (the web page's four steps); the answer ends that stream."""
    a, doing, shown = ctx.activity, "understand", None

    def progress(step, line=None):  # called from the worker thread
        nonlocal doing
        doing = NEXT[step]

    work = asyncio.ensure_future(run_in_threadpool(reply, text, a.conversation.id, a.service_url, progress))
    while not work.done():
        if shown != doing:
            shown = doing
            stream.update(word(language(a.locale), f"doing_{shown}"))
        await asyncio.wait({work}, timeout=STATUS_EVERY)
    result = work.result()
    first, *rest = messages(result)
    stream.emit(first)
    try:
        out = await asyncio.wait_for(stream.close(), CLOSE_WAIT)
        if out is None:
            raise RuntimeError("Teams did not take the answer as the stream's last message")
    except Exception as e:  # the answer still goes out, as a plain message, and the journal says why
        conn = dbm.connect()
        dbm.log(conn, "error", f"teams status lines failed: {e!r}"[:300])
        conn.close()
        out = await ctx.send(first)
    for m in rest:
        out = await ctx.send(m)
    if isinstance(result, Answer) and result.id:
        sent(out.id, result.id)


def app():
    if missing := config.missing().get("teams"):
        raise RuntimeError(f"Teams is not configured: {', '.join(missing)} missing in .env")
    from microsoft_teams.api import MessageActivity
    from microsoft_teams.apps import ActivityContext, App, HttpStream

    bot = App()

    @bot.on_message
    async def on_message(ctx: ActivityContext[MessageActivity]):
        text = ctx.activity.strip_mentions_text().text or ""  # in a group chat the text starts with "@On Record"
        # our own stream: the SDK closes ctx.stream when this handler returns, before the answer exists
        task = asyncio.create_task(answer(ctx, text, HttpStream(ctx.api, ctx.conversation_ref)))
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
