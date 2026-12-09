"""Pages for the people who check the product (behind the QR secret): an Elia expert rates each line of the answers to
their own questions for their role (M12); an operator runs the 5-second test with readers (M13). No name, no email:
M12 stores role, question and rating per line; M13 the question's number and the result."""
import hmac
import json
import os
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request, Response
from fastapi.responses import RedirectResponse

from onrecord import db as dbm
from onrecord import llm
from onrecord.ask import MAX_QUESTION, ask
from onrecord.render.text import html_lines
from onrecord.surfaces.web import EXAMPLES, Conn, page
from onrecord.tags import profiles

router = APIRouter()


def key(k: str | None) -> None:
    secret = os.environ.get("QR_SECRET")
    if not secret:
        raise HTTPException(503, "QR_SECRET is not configured: the review pages are closed")
    if not k or not hmac.compare_digest(k, secret):
        raise HTTPException(403, "Open this page from the link you were given")


def role_of(role: str) -> str:
    if role not in profiles():
        raise HTTPException(422, f"role is one of {', '.join(profiles())}")
    return role


@router.get("/review")
def review(request: Request, role: str, k: str | None = None):
    key(k)
    return page(request, "review.html", role=role_of(role), label=profiles()[role]["label"], k=k)


@router.post("/review")
def review_ask(request: Request, q: Annotated[str, Form(max_length=MAX_QUESTION)], role: Annotated[str, Form()],
               k: Annotated[str, Form()], c: Conn):
    key(k)
    ctx = {"role": role_of(role), "label": profiles()[role]["label"], "k": k, "question": q}
    try:
        a = ask(q, conn=c, profile=role, channel="review")
    except llm.LLMBusy:
        return page(request, "review.html", **ctx, failed=llm.BUSY)
    return page(request, "review.html", **ctx, answer=a)


@router.post("/review/rate/{answer_id}/{line}")
def review_rate(answer_id: int, line: int, role: str, k: str, rating: Annotated[str, Form()], c: Conn):
    key(k)
    if rating not in ("useful", "not_useful"):
        raise HTTPException(422, "rating is useful or not_useful")
    row = c.execute("SELECT question, answer FROM answer_log WHERE id = ? AND channel = 'review'", (answer_id,)
                    ).fetchone()
    if not row or not 0 <= line < len(json.loads(row["answer"])["lines"]):
        raise HTTPException(404, "No such line")
    c.execute("INSERT OR REPLACE INTO review (answer_id, line, role, question, rating, at) VALUES (?,?,?,?,?,?)",
              (answer_id, line, role_of(role), row["question"], rating, dbm.now()))
    c.commit()
    return Response(status_code=204)


@router.get("/five")
def five(request: Request, c: Conn, k: str | None = None):
    """The six main questions in turn, so each gets as many readers."""
    key(k)
    i = c.execute("SELECT count(*) FROM five").fetchone()[0] % len(EXAMPLES)
    try:
        a = ask(EXAMPLES[i], conn=c, channel="five")
    except llm.LLMBusy:
        return page(request, "five.html", k=k, i=i, question=EXAMPLES[i], failed=llm.BUSY)
    return page(request, "five.html", k=k, i=i, question=EXAMPLES[i], body=html_lines(a, bare=True))


@router.post("/five")
def five_mark(i: Annotated[int, Form()], passed: Annotated[int, Form()], k: Annotated[str, Form()], c: Conn):
    key(k)
    if not 0 <= i < len(EXAMPLES) or passed not in (0, 1):
        raise HTTPException(422, f"i is 0 to {len(EXAMPLES) - 1}, passed 0 or 1")
    c.execute("INSERT INTO five (question, passed) VALUES (?, ?)", (i, passed))
    c.commit()
    return RedirectResponse(f"/five?k={k}", 303)
