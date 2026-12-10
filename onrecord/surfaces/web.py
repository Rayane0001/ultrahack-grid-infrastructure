"""Mobile web page (S4): ask, answer with sources and receipt, ratings (S5), sources view, journal, health (O6).

Opened by QR code: the link carries the secret once, then a cookie holds it. No account, no name (U4).
"""
import asyncio
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from onrecord import config, llm, meeting
from onrecord import db as dbm
from onrecord.answer import Answer
from onrecord.ask import MAX_QUESTION, ask
from onrecord.collect.meteoalarm import DISCLAIMER
from onrecord.render import local, word
from onrecord.render.chart import png, to_csv
from onrecord.render.text import html_lines, note, sides
from onrecord.surfaces import report
from onrecord.tags import profiles

HERE = Path(__file__).parent
RATE = (10, 60)  # questions per window of seconds, per visitor
# The brief's six example questions with real names; each is in the fixed question set, so it is checked every night
OUTLOOK = {"now": "Critical now", "ahead": "Next 36 hours", "hour": "Last hour"}  # S8: the views, in this order
REPORT_OLD = 2 * 3600  # seconds after which the hourly report is said to be missing
EXAMPLES = ["What happened this week that matters for my product?",
            "Prices spiked on Monday 9 November 2026 in the evening. What happened, and has this happened before?",
            "What is the status of the LFC block operational agreement, and what comes next?",
            "I meet Aspiravi on Thursday. What should I know?",
            "Who supports the new FRR activation strategy, who opposes it, and why?",
            "How is Febeliec likely to react to a new aFRR activation strategy?"]
app = FastAPI(title="On Record", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
pages = Jinja2Templates(HERE / "templates")
pages.env.filters["short"] = lambda iso: (local(iso) if "T" in iso else datetime.fromisoformat(iso)).strftime("%d %b")
pages.env.filters["year"] = lambda iso: iso[:4]
pages.env.filters["clock"] = lambda iso: local(iso).strftime("%H:%M")
pages.env.filters["sides"] = sides  # F17
pages.env.globals["word"] = word
recent: dict[str, deque] = defaultdict(deque)


def visitor(request: Request) -> str:
    """The anonymous visitor id (U4). The page is open to anyone; questions are rate-limited per visitor."""
    return request.cookies.get("or_uid") or "anonymous"


def conn():
    c = dbm.connect()
    try:
        yield c
    finally:
        c.close()


Visitor = Annotated[str, Depends(visitor)]
Conn = Annotated[sqlite3.Connection, Depends(conn)]


def limited(uid: str) -> bool:
    q, now = recent[uid], time.monotonic()
    while q and now - q[0] > RATE[1]:
        q.popleft()
    q.append(now)
    return len(q) > RATE[0]


def page(request, name, **ctx):
    return pages.TemplateResponse(request, name, {"max_question": MAX_QUESTION, "examples": EXAMPLES, **ctx})


@app.get("/", response_class=HTMLResponse)
def home(request: Request, k: str | None = None):
    r = RedirectResponse("/", 303) if k is not None else page(request, "ask.html")  # an old QR link still opens
    if "or_uid" not in request.cookies:
        r.set_cookie("or_uid", secrets.token_urlsafe(12), max_age=365 * 86400, httponly=True, samesite="lax",
                     secure=request.url.scheme == "https")
    return r


def run(question: str, uid: str, progress=None) -> Answer:
    if limited(uid):
        raise HTTPException(429, f"At most {RATE[0]} questions per minute")
    c = dbm.connect()
    try:
        return ask(question, conn=c, user=f"web:{uid}", channel="web", progress=progress)
    finally:
        c.close()


@app.post("/ask", response_class=HTMLResponse)
async def ask_form(request: Request, q: Annotated[str, Form(max_length=MAX_QUESTION)], uid: Visitor):
    try:
        a = await run_in_threadpool(run, q, uid)
    except llm.LLMBusy as e:  # the page without JavaScript: same sentence as the stream, not a bare 500
        dbm.log(dbm.connect(), "error", f"web answer failed: {e!r}"[:300], user=f"web:{uid}")
        return page(request, "ask.html", question=q, failed=llm.BUSY)
    return page(request, "ask.html", question=q, answer=a, body=html_lines(a), note=note(a))


@app.get("/ask/stream")
async def ask_stream(request: Request, q: str, uid: Visitor):
    """Server-sent events: each step as it ends, each line as soon as it is verified, then the whole answer."""
    if not q.strip() or len(q) > MAX_QUESTION:
        raise HTTPException(422, f"Question must be 1 to {MAX_QUESTION} characters")
    loop, events = asyncio.get_running_loop(), asyncio.Queue()

    def progress(step, line=None):
        loop.call_soon_threadsafe(events.put_nowait, ("step", step))

    async def work():
        try:
            a = await run_in_threadpool(run, q, uid, progress)
            html = pages.get_template("_answer.html").render(answer=a, body=html_lines(a), note=note(a))
            await events.put(("done", html))
        except HTTPException as e:
            await events.put(("failed", e.detail))
        except Exception as e:  # shown to the visitor and logged, never swallowed
            dbm.log(dbm.connect(), "error", f"web answer failed: {e!r}"[:300], user=f"web:{uid}")
            await events.put(("failed", llm.BUSY if isinstance(e, llm.LLMBusy) else
                               "The answer failed; the error is in the journal."))

    async def stream():
        task = asyncio.create_task(work())
        while True:
            kind, data = await events.get()
            yield f"event: {kind}\ndata: {json.dumps(data)}\n\n"
            if kind in ("done", "failed"):
                break
        await task

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})


def reader(c, uid: str) -> str | None:
    row = c.execute("SELECT profile FROM user WHERE id = ?", (f"web:{uid}",)).fetchone()
    return row and row[0]


@app.get("/ahead", response_class=HTMLResponse)
def outlook(request: Request, uid: Visitor, c: Conn):
    """S8: the outlook views (Q8 to Q10), three lines each, read for the visitor's profile."""
    profile, now, views = reader(c, uid), datetime.fromisoformat(dbm.now().replace("Z", "+00:00")), []
    for name, title in OUTLOOK.items():
        a = report.view(c, name, profile)
        old = bool(a) and (now - datetime.fromisoformat(a.as_of.replace("Z", "+00:00"))).total_seconds() > REPORT_OLD
        views.append({"name": name, "title": title, "answer": a, "body": a and html_lines(a, bare=True), "old": old})
    reading = f"Read for: {profiles()[profile]['label']}." if profile else \
        f'No profile set. Type "profile" and your product ({", ".join(profiles())}) in the ask box to read these ' \
        "for your product."
    warned = any(v["answer"] and DISCLAIMER in (v["answer"].notice or "") for v in views)  # their terms: once a page
    return page(request, "outlook.html", views=views, reading=reading, disclaimer=warned and DISCLAIMER)


@app.post("/ahead/{name}", response_class=HTMLResponse)
def outlook_more(request: Request, name: str, uid: Visitor, c: Conn):
    if name not in OUTLOOK:
        raise HTTPException(404, "Unknown view")
    if limited(uid):
        raise HTTPException(429, f"At most {RATE[0]} questions per minute")
    a = report.full(c, name, reader(c, uid))
    return page(request, "ask.html", question=report.VIEWS[name][0], answer=a, body=html_lines(a), note=note(a))


@app.post("/rate/{answer_id}")
def rate(answer_id: int, rating: Annotated[str, Form()], uid: Visitor, c: Conn):
    if rating not in ("useful", "not_useful"):
        raise HTTPException(422, "rating is useful or not_useful")
    n = c.execute("UPDATE answer_log SET rating=? WHERE id=? AND channel='web'", (rating, answer_id)).rowcount
    c.commit()
    if not n:
        raise HTTPException(404, "No such answer")
    return Response(status_code=204)


def logged(c, answer_id: int) -> Answer:
    row = c.execute("SELECT answer FROM answer_log WHERE id=?", (answer_id,)).fetchone()
    if not row:
        raise HTTPException(404, "No such answer")
    return Answer.from_dict({**json.loads(row[0]), "id": answer_id})


@app.get("/chart/{answer_id}.{fmt}")
def chart(answer_id: int, fmt: str, uid: Visitor, c: Conn):
    spec = logged(c, answer_id).chart
    if not spec or fmt not in ("png", "csv"):
        raise HTTPException(404, "No chart")
    if fmt == "png":
        return Response(png(spec), media_type="image/png")
    return Response(to_csv(spec), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="on-record-{answer_id}.csv"'})


def chart_url(answer_id: int) -> str:
    """The chart of one answer, for Teams: it fetches a card's image without the visitor's cookie (S2)."""
    sig = hmac.new(os.environ["QR_SECRET"].encode(), f"chart:{answer_id}".encode(), hashlib.sha256).hexdigest()
    return f"{os.environ['PUBLIC_URL']}/chart/{answer_id}/{sig[:32]}.png"


@app.api_route("/chart/{answer_id}/{sig}.png", methods=["GET", "HEAD"])  # Teams checks with HEAD first
def signed_chart(answer_id: int, sig: str, c: Conn):
    if not hmac.compare_digest(chart_url(answer_id).rsplit("/", 1)[1], f"{sig}.png"):
        raise HTTPException(403, "Unknown chart link")
    if not (spec := logged(c, answer_id).chart):
        raise HTTPException(404, "No chart")
    return Response(png(spec), media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/note/{answer_id}", response_class=HTMLResponse)
def note_page(request: Request, answer_id: int, uid: Visitor, c: Conn):
    return page(request, "note.html", note=note(logged(c, answer_id)))


@app.get("/card/{answer_id}", response_class=HTMLResponse)
def card_page(request: Request, answer_id: int, uid: Visitor, c: Conn):
    """F16: the meeting card of a company brief, one page to print or forward."""
    if not (a := meeting.card(c, answer_id)):
        raise HTTPException(404, "No company brief behind this answer")
    return page(request, "card.html", answer=a, note=note(a))


@app.get("/table/{answer_id}.md", response_class=PlainTextResponse)
def table(answer_id: int, uid: Visitor, c: Conn):
    """F17: the positions as Markdown, for a reader without the copy button."""
    return sides(logged(c, answer_id))


@app.get("/sources", response_class=HTMLResponse)
def sources_view(request: Request, uid: Visitor, c: Conn):
    from onrecord.collect import not_collected, register, stale

    register(c)
    rows = [dict(r) for r in c.execute("SELECT * FROM source ORDER BY kind, name")]
    late = stale(c, [r["name"] for r in rows])
    return page(request, "sources.html", rows=rows, late=late, missing=not_collected())


@app.get("/journal", response_class=HTMLResponse)
def journal(request: Request, uid: Visitor, c: Conn):
    since = c.execute("SELECT kind, min(at) AS since, count(*) AS n FROM journal GROUP BY kind ORDER BY kind")
    rows = c.execute("SELECT at, kind, text FROM journal ORDER BY id DESC LIMIT 200").fetchall()
    from onrecord import interventions

    return page(request, "journal.html", since=since, rows=rows, run=interventions.summary(c),
                people=interventions.listed(c))


@app.get("/scoreboard", response_class=HTMLResponse)
def scoreboard(request: Request, uid: Visitor, c: Conn):
    from onrecord.evals.scoreboard import data

    return page(request, "scoreboard.html", d=data(c))


@app.get("/replay", response_class=HTMLResponse)
def replay_page(request: Request, uid: Visitor, day: str = "2026-11-09"):
    from onrecord.questions import HISTORY_START
    from onrecord.replay import APPROXIMATION

    return page(request, "replay.html", day=day, first=HISTORY_START, last=dbm.now()[:10], note=APPROXIMATION)


@app.get("/replay/stream")
async def replay_stream(uid: Visitor, day: str, pause: float = 0.35):
    """S7: the day played forward; each frame is read at its own instant, on the server (E1)."""
    from onrecord.questions import HISTORY_START
    from onrecord.replay import frames

    try:
        valid = HISTORY_START <= datetime.fromisoformat(day).date().isoformat() <= dbm.now()[:10]
    except ValueError:
        valid = False
    if not valid:
        raise HTTPException(422, f"Day must be a date from {HISTORY_START} to today")
    pause = min(max(pause, 0.0), 2.0)

    async def stream():
        c = dbm.connect()
        try:
            it = frames(c, day)
            while (f := await run_in_threadpool(next, it, None)) is not None:
                yield f"event: frame\ndata: {json.dumps(f, ensure_ascii=False)}\n\n"
                await asyncio.sleep(pause * (4 if f["items"] else 1))
            yield "event: end\ndata: {}\n\n"
        finally:
            c.close()

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})


@app.get("/health")
def health(c: Conn):
    """O6: age of each source, last job, last evaluation, features not configured. Public: no data inside."""
    one = lambda sql: (c.execute(sql).fetchone() or [None])[0]  # noqa: E731
    return JSONResponse({
        "now": dbm.now(),
        "sources": {r[0]: {"last_success": r[1], "last_error_at": r[2]} for r in
                    c.execute("SELECT name, last_success, last_error_at FROM source ORDER BY name")},
        "last_job": one("SELECT max(at) FROM journal WHERE kind='job'"),
        "last_eval": one("SELECT max(at) FROM eval_run"),
        "not_configured": config.missing(),
    })


GSC = "googled0533dfb1c337964.html"


@app.get(f"/{GSC}", response_class=PlainTextResponse)
def search_console():
    """Public: proves to Google Search Console that we own the site, to ask for a review of Chrome's phishing flag."""
    return f"google-site-verification: {GSC}"


from onrecord.surfaces import people  # noqa: E402  (its pages use this module's helpers)

app.include_router(people.router)
