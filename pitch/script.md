# On Record — 3-minute pitch: script, click cues, checklist

Deck: `on-record-pitch.pptx` (7 slides and a hidden technical slide, 16:9, editable). The same script is in each
slide's speaker notes.
Built on 10 Dec 2026 for Challenge 1, Market Intelligence. The prompt this deck was asked with described the
security challenge (three threat lanes, "actionability"); the structure was kept, the content is ours: the two
problem areas of our brief and its criteria (Relevance, Reliability, Usefulness, then the four others).

## Format (organisers, 10 Dec; details in `context.md`, "Pitch")

- **No team computer is connected.** The slides run from the organisers' machine: one `.pptx` (not a PDF), sent
  through the submission form by **Friday 09:00, no exceptions**. Start the upload well before.
- 3 min pitch with a visible timer and a sound at 0:00, then 3 min of questions. One microphone, a clicker; the
  presenter sees the next slide and these notes. One presenter is the organiser's strong recommendation; the whole
  team may come up for the questions.
- **Slide 8 is hidden** (skipped by the slide show). Elia asked every team for it: the technology and how it is
  used, read by the incubation team the week after the event.

## Before Friday 09:00

- **Open the deck in PowerPoint (desktop, 2019 or 365) and run it once.** It was built on a machine with no
  PowerPoint: the file passes the structure check and each slide was rendered to `preview/` with the real fonts,
  but the Morph transitions have not been seen playing. In another program they fall back to a fade.
- **Read `/scoreboard` again on 11 Dec** and correct slides 4, 5, 6 and the script if a figure moved
  (`docs/pitch-numbers.md` rule). Figures here are from the run of 10 Dec 01:03.
- **Demo:** slide 6 holds real screenshots, which the organisers accept as a demo. To play a recording instead,
  place it over the screenshot on slide 6 with Insert → Video → This Device (embedded in the file, never a Drive
  or web link: it will not play on their machine), muted, and say the five points over it.
- **Slide 8:** check that PowerPoint shows it as hidden (number struck through in the slide list) and re-read its
  figures against `/scoreboard` with the others.
- **Font:** Segoe UI (on every Windows machine). On a Mac it is replaced: check the line breaks, or change the
  two theme fonts once (Design → Variants → Fonts).
- Time it aloud twice. About 390 words: 2 min 40 at a calm pace, which leaves 20 s for the clicks.

## Script

| Time | Slide | Say | Then |
|---|---|---|---|
| 0:00–0:15 | 1 Hook | Ninth of November, 18:54. Tihange 3 stops: a thousand megawatts, gone. Thirty-six minutes later, the imbalance price hits 1,234 euros. The next morning, everyone asks: what happened, and has it happened before? | CLICK (zoom into the network) |
| 0:15–0:35 | 2 Problem | The answer is public. But it sits in Elia's open data, CREG decisions, consultation letters and the press, in four languages. So colleagues wait for someone else, or for the next update. And an AI summary you must re-check saves nothing. | CLICK (the sources line up) |
| 0:35–1:05 | 3 Solution | On Record lets them ask it themselves, in their own language. It answers in three lines, from a dated public record, and every line carries its source and its publication date. Both sides of the brief: staying ahead of the market, like that price spike. And knowing the market parties: who supports a proposal, who opposes it, in their own words. Filtered for your product. | CLICK (zoom into one line) |
| 1:05–1:35 | 4 What is different | What is different: the model never writes a figure or a name. It understands the question and picks at most three facts. Code writes the line, recomputes every figure, and checks every quote word for word against the original letter. What fails is dropped, and counted on a receipt. It also predicts a party's stance from its past letters: 62 percent right, graded by a model. Guessing their exact arguments failed, and we show that too. | CLICK |
| 1:35–2:05 | 5 Trust | Because trust is measured. On our fixed question set, one answer of 42 is wrong, and the scoreboard shows which. Every line has a live link and a date. When it finds nothing, it says so. Three lines, on a phone, no account. Public sources only, nothing behind a login. Organisations, never people. Minimal data, labelled output, a person decides: design choices in the spirit of GDPR and the AI Act, not a certificate. | CLICK |
| 2:05–2:40 | 6 One question | One real question, start to finish. Sources are collected into one dated record. Code checks. Three lines come out. What happened: Tihange 3, 1,030 megawatts. The evidence: Elia's own data, one click away. Why it matters: the deepest shortfall since June 2024. How sure: 66 figures recomputed, no line rejected. What to watch: five earlier days, and spike alerts right 84 percent of the time on this year's data. | CLICK (the network opens) |
| 2:40–3:00 | 7 Scale and close | It has run on its own since the seventh of December, for about 46 dollars a month. A new source is one entry. A new market, one line. A new topic, one word. Scattered public data in. Three lines you can put on record, out. Don't take our word for it: ask it your own question. | STOP: slide 7 stays up for the questions |

## Questions (3 min)

The whole team comes up. Nothing of ours is projected: one teammate holds the deployed page open on a phone, types
the juror's question and reads the three lines out (to confirm with the organiser; otherwise point to the QR code).
Answers short, new content rather than the pitch again. Prepared answers: `docs/pitch-notes.md`; figures:
`docs/pitch-numbers.md`. A question on how it is built: answer from slide 8.

## Transitions

| Into slide | Transition | What moves |
|---|---|---|
| 2 | Morph, 1.0 s | The network zooms in; the red peak dot becomes the yellow signal |
| 3 | Morph, 1.0 s | The seven scattered sources line up under the text; the signal lands on the ask box |
| 4 | Morph, 1.0 s | The phone screenshot zooms into one line of the answer |
| 5 | Fade, 0.6 s | |
| 6 | Push, 0.7 s | |
| 7 | Morph, 1.1 s | The network opens; the signal becomes the BE node |

Objects named `!!…` in the Selection Pane are the ones Morph follows: keep the names when editing.

## Criteria checklist

| Criterion (brief) | Where it shows | With what |
|---|---|---|
| Relevance | 2, 3 | Elia's four user stories; "filtered for your product"; the two problem areas side by side |
| Reliability | 4, 5, 6 | Model never writes a figure or name; 1 wrong of 42; 97 of 97 lines traced; "says so when it finds nothing"; stale source flagged on the real screenshot |
| Usefulness | 3, 6 | Three lines then the brief; one question answered start to finish: what happened, evidence, why it matters, how sure, what to watch |
| Innovation | 4 | Quotes checked word for word (334 of 340); figures recomputed by code; receipt; stance predicted with its measured rate and its failure (12 of 64) |
| Usability | 3, 5, 7 | Real phone screenshots; phone or desktop, no account; four languages; 1.5 s median; QR code |
| Security and privacy | 5 | Public sources, terms checked; nothing behind a login or paywall; organisations only (0 persons in 199 answers); model has no tools; EU principles stated as design choices |
| Scalability and maintainability | 6, 7 | 35 sources on a schedule; source = one entry, market = one line, topic = one word, each under a test; live since 7 Dec, 46 USD a month, 1.1 model calls per answer |

## Where each figure comes from

| Figure | Source |
|---|---|
| 18:54, 1,030 MW, 1,234.34 EUR/MWh at 19:30, deepest since 29 June 2024, 5 earlier days, 66 figures, 0 rejected, 2.1 s | The product's answer to the 9 November question, asked on 10 Dec (screenshots in `assets/`); curve of slide 1 from that answer's chart data (`assets/spike.csv`) |
| 1 wrong of 42, 97 of 97, median 1.5 s, 0 persons in 199 answers, 46.41 USD, 1.1 calls | Deployed `/scoreboard`, 10 Dec 2026 |
| 334 of 340, 62% (77 of 125, model-graded), 12 of 64, 84% of 1,631 | `docs/pitch-numbers.md`, same on `/scoreboard` |
| 35 sources | Deployed `/sources`, rows with a cadence, 10 Dec |
| Since 7 Dec | `docs/pitch-numbers.md` (deployed 7 Dec 21:25 UTC) |
| Questions deleted after 30 days | `docs/spec.md` §10, `onrecord/worker.py` |
| Slide 8: VM size, systemd, HTTPS, four surfaces | `README.md`, "Deployment" and the task list |
| Slide 8: two model calls, provider in one file, Nemotron on NVIDIA | `onrecord/llm.py` |
| Slide 8: gradient boosting, 84% against 71%, 51% of 407 against 35%, what lost | `docs/pitch-numbers.md`, `onrecord/facts/alerts.py`, `risky_hours.py` |

Not said, on purpose: "zero errors"; any rate without its n; "11 of 11 live alerts" (two days only); "fits one
phone screen" (R12 is not met for two answer types).

## Rebuild

`python pitch/make_assets.py` (Pillow, segno) redraws background, network, QR code and crops;
`python pitch/build_deck.py` (python-pptx, Pillow, Segoe UI) writes the deck and `preview/slide-N.png`.
