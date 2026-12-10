# ruff: noqa: E501
"""Speaker notes, one per slide: the timed script (about 390 words, 2 min 40 at a calm pace).
Figures: docs/pitch-numbers.md and the deployed /scoreboard (run of 10 Dec 2026, 01:03). Read the scoreboard
again on 11 Dec before 09:00 and update slides and script."""

NOTES = [
    """0:00 - 0:15 | HOOK

Ninth of November, 18:54. Tihange 3 stops: a thousand megawatts, gone. Thirty-six minutes later, the imbalance price hits 1,234 euros.

The next morning, everyone asks: what happened, and has it happened before?

[CLICK: zoom into the network]""",
    """0:15 - 0:35 | PROBLEM

The answer is public. But it sits in Elia's open data, CREG decisions, consultation letters and the press, in four languages.

So colleagues wait for someone else, or for the next update. And an AI summary you must re-check saves nothing.

[CLICK: the sources line up]""",
    """0:35 - 1:05 | SOLUTION

On Record lets them ask it themselves, in their own language. It answers in three lines, from a dated public record, and every line carries its source and its publication date.

Both sides of the brief: staying ahead of the market, like that price spike. And knowing the market parties: who supports a proposal, who opposes it, in their own words.

Filtered for your product.

[CLICK: zoom into one line]""",
    """1:05 - 1:35 | WHAT IS DIFFERENT

What is different: the model never writes a figure or a name. It understands the question and picks at most three facts.

Code writes the line, recomputes every figure, and checks every quote word for word against the original letter. What fails is dropped, and counted on a receipt.

It also predicts a party's stance from its past letters: 62 percent right, graded by a model. Guessing their exact arguments failed, and we show that too.

[CLICK]""",
    """1:35 - 2:05 | TRUST

Because trust is measured. On our fixed question set, one answer of 42 is wrong, and the scoreboard shows which. Every line has a live link and a date. When it finds nothing, it says so.

Three lines, on a phone, no account.

Public sources only, nothing behind a login. Organisations, never people. Minimal data, labelled output, a person decides: design choices in the spirit of GDPR and the AI Act, not a certificate.

[CLICK]""",
    """2:05 - 2:40 | ONE QUESTION, START TO FINISH
(If the recorded demo is placed on this slide, let it play and say the five points over it.)

One real question, start to finish. Sources are collected into one dated record. Code checks. Three lines come out.

What happened: Tihange 3, 1,030 megawatts.
The evidence: Elia's own data, one click away.
Why it matters: the deepest shortfall since June 2024.
How sure: 66 figures recomputed, no line rejected.
What to watch: five earlier days, and spike alerts right 84 percent of the time on this year's data.

[CLICK: the network opens]""",
    """2:40 - 3:00 | SCALE AND CLOSE

It has run on its own since the seventh of December, for about 46 dollars a month.

A new source is one entry. A new market, one line. A new topic, one word.

Scattered public data in. Three lines you can put on record, out.

Don't take our word for it: ask it your own question.

[STOP. This slide stays up for the Q&A. No team computer is projected: the whole team comes up, one teammate holds the deployed page open on a phone, types the juror's question and reads the three lines out. If the organiser does not allow it, point to the QR code.]""",
    """HIDDEN SLIDE: not shown in the pitch.

Elia asked every team on 10 Dec for a slide on the technology and how it is used. The incubation team reads it the week after the event, without us in the room: it has to stand on its own.

If a juror asks how it is built, right-click this slide in the list and choose "Show slide", or answer from it.""",
]
