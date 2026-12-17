<p align="center">
  <img src="docs/readme/logo.png" width="88" alt="On Record logo">
</p>

<h1 align="center">On Record</h1>

<p align="center">
  <b>Belgian electricity-market intelligence where the AI never writes a number, a name or a quote.</b><br>
  Ask in Microsoft Teams, by email or on a phone. Get three lines, each with its source and its publication date.
</p>

<p align="center">
  <img alt="Elia × Ultrahack 2026" src="https://img.shields.io/badge/Elia_×_Ultrahack-Grid_AI_Hackathon_2026-4b44d6">
  <img alt="Challenge 1" src="https://img.shields.io/badge/Challenge_1-Market_Intelligence-111318">
  <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-server--rendered-009688?logo=fastapi&logoColor=white">
  <img alt="SQLite" src="https://img.shields.io/badge/SQLite-one_file-003B57?logo=sqlite&logoColor=white">
  <img alt="Microsoft Teams" src="https://img.shields.io/badge/Microsoft_Teams-bot-6264A7?logo=microsoftteams&logoColor=white">
  <img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-blue">
  <img alt="Tests" src="https://img.shields.io/badge/tests-504_passing_offline-2ea44f">
</p>

<p align="center">
  <img src="docs/readme/demo-teams.gif" width="640" alt="On Record answering in Microsoft Teams: the question, three sourced lines, a chart, then 'Are you sure?' re-checks every line">
  <br><sub>Real recording in Microsoft Teams, 10 December 2026. The question is typed, the answer arrives in seconds, "Are you sure?" re-checks every line against its source.</sub>
</p>

---

## The story we pitched

On **Monday 9 November 2026 at 6:54 pm**, the Tihange 3 nuclear unit tripped and Belgium lost 1,030 MW. Thirty-six
minutes later the imbalance price hit **1,234 EUR/MWh**, about three times the day-ahead price. The next morning Nora,
a (fictional) balancing product manager at Elia, has to explain it in a 9:00 meeting. Today she waits for a
colleague, digs through 89,276 rows, or asks a chatbot that gives her a number with no source.

<table>
  <tr>
    <td width="50%"><img src="docs/readme/slides/01.png" alt="6:54 pm, Monday 9 November 2026"></td>
    <td width="50%"><img src="docs/readme/slides/02.png" alt="Tihange 3 stops, 1,234 EUR/MWh, 3x the day-ahead price"></td>
  </tr>
  <tr>
    <td><img src="docs/readme/slides/03.png" alt="Nora must explain last night's price spike"></td>
    <td><img src="docs/readme/slides/04.png" alt="Today she waits, digs, or guesses"></td>
  </tr>
</table>

## What it does

On Record watches 41 public sources (Elia Open Data, CREG and ACER decisions, day-ahead prices, the press) and
answers the six questions in Elia's brief, in English, French, Dutch and German:

| | Question | Example |
|---|---|---|
| 📅 | **What is new for me this week?** | ranked by the reader's product: reserves, imbalance, storage, clients |
| ⚡ | **Why did the price spike?** | drivers, precedents, neighbour prices, a chart |
| § | **Where is this rule change?** | the file's timeline, its next step, "overdue since…" |
| 💼 | **I meet this company Thursday** | registers, assets, press, its own dated quotes |
| ⚖️ | **Who supports or opposes it?** | a tally written by code, quotes word for word |
| 🔮 | **How will they react?** | past quotes behind the guess, and the measured hit rate |

<table>
  <tr>
    <td width="58%">
      <img src="docs/readme/slides/06.png" alt="What happened: Tihange 3 stopped, with source and date"><br>
      <img src="docs/readme/slides/07.png" alt="How bad: 1,440 MW short, the deepest shortfall since June 2024"><br>
      <img src="docs/readme/slides/09.png" alt="What they wrote: a quote word for word, with its date">
      <img src="docs/readme/slides/10.png" alt="Not on record: no public statement in the last 12 months, no guess">
    </td>
    <td width="42%" valign="top">
      <img src="docs/readme/teams-answer.png" alt="The full answer card in Microsoft Teams: four sourced lines, a chart and the receipt">
      <p>The answer card in Teams: each line is a <b>FACT</b> or <b>READING (ours)</b>, with its date and a link to the query behind it. The receipt counts sources, live links, quotes verified, figures recomputed and lines rejected.</p>
    </td>
  </tr>
</table>

When nothing is on record, it says so and says where it looked. It never fills the gap with a guess.

## How it stays honest

<p align="center"><img src="docs/readme/slides/11.png" width="820" alt="AI picks the facts, code writes the answer, code checks every number"></p>

The language model has one job: understand the question, then **pick** up to three facts by identifier from the stored
record. Code does the rest:

```mermaid
flowchart LR
    Q([Question<br/>Teams · email · phone · MCP]) --> U[Model<br/>reads the question]
    U --> S[(SQLite record<br/>dated facts · quotes · events)]
    S --> P[Model<br/>picks ≤ 3 fact IDs]
    P --> W[Code writes each line<br/>from its stored row]
    W --> V{Code verifies<br/>figures · quotes · dates · links · no person}
    V -- passes --> A([Three lines + receipt])
    V -- fails --> R[Line dropped<br/>and counted]
    C[41 collectors<br/>every 5 min to weekly] --> S
```

- **Figures** are recalculated from the stored rows; **quotes** must match the source document word for word.
- Every line carries its **source link and publication date**, and a "replay" view shows a day as it was public then.
- A line that fails a check is **dropped and counted** on the receipt, never softened.
- Model calls are injection-safe: source text is data, never instructions.
- **Organisations only.** No record, search or answer about a person; letter signatories are never extracted.

## Measured, not claimed

<table>
  <tr>
    <td width="50%"><img src="docs/readme/slides/12.png" alt="Tested every night: failed checks went 16, 12, 1, 1, 0, 0"></td>
    <td width="50%"><img src="docs/readme/slides/13.png" alt="6 of 6 example questions; 84% spike alerts right; 11 of 11 live alerts"></td>
  </tr>
</table>

| Result | Number | Graded by |
|---|---|---|
| Nightly question set, failed checks per run | 16 → 12 → 1 → 1 → 0 (42 questions), then 0 of 100 | code, against answers frozen by hand |
| Bulk checks read straight from the raw rows, on a copy of production | 0 wrong of ~2,200 | code, no model |
| Quotes from 21 response letters found word for word | 334 of 340 (98%) | code |
| Spike alerts (top-5% imbalance price within 90 min), 2026 test | 84% right of 1,631, vs 71% for "price already high", 13% at random | code |
| Live spike alerts since 8 December | 11 of 11 right (small n) | code, on Elia's published price |
| Tomorrow's risky hours, decided at 18:30 | 51% of 407 alerts right, vs 35% for "same hour yesterday" | code |
| Stance per topic predicted from a party's history | 62% (77 of 125), vs 38% for "same as usual" | **a model**, not yet checked by a person |

**What failed stays on screen.** Guessing the specific points a party will raise: 12 of 64, no better than without
history, so it is not offered. A day-ahead price forecast lost to "same hour today" (42.3 vs 32.6 EUR/MWh MAE), so it is
not shown. The full list is in [`docs/operations.md`](docs/operations.md#what-does-not-work-freeze-pass-10-dec-2026-0000-a-later-push-reopens-it).

## Private and cheap to run

<table>
  <tr>
    <td width="50%"><img src="docs/readme/slides/14.png" alt="0 persons named in 315 answers"></td>
    <td width="50%"><img src="docs/readme/slides/15.png" alt="46 USD a month, plus about 7.50 USD per 1,000 answers"></td>
  </tr>
</table>

One small VM at list price, about 7.50 USD per 1,000 answers (a list-price estimate from the tokens of 195 real
answers, not an invoice). Adding a source, a market or a topic is one edit of one file, each pinned by a test.

## The full deck

<p align="center"><img src="docs/readme/slides/16.png" width="820" alt="9:00 am, Nora is ready: no waiting, no digging, no guessing"></p>

<p align="center"><a href="https://canva.link/rqawvfc47l27n1j"><b>Open the deck on Canva →</b></a> · <a href="pitch/on-record-final.pptx"><b>Download the .pptx</b></a> (animated, with speaker notes)<br>3-minute pitch, 16 slides plus a technical appendix</p>

<details>
<summary><b>All 17 slides</b></summary>
<br>

| | | |
|---|---|---|
| ![1](docs/readme/slides/01.png) | ![2](docs/readme/slides/02.png) | ![3](docs/readme/slides/03.png) |
| ![4](docs/readme/slides/04.png) | ![5](docs/readme/slides/05.png) | ![6](docs/readme/slides/06.png) |
| ![7](docs/readme/slides/07.png) | ![8](docs/readme/slides/08.png) | ![9](docs/readme/slides/09.png) |
| ![10](docs/readme/slides/10.png) | ![11](docs/readme/slides/11.png) | ![12](docs/readme/slides/12.png) |
| ![13](docs/readme/slides/13.png) | ![14](docs/readme/slides/14.png) | ![15](docs/readme/slides/15.png) |
| ![16](docs/readme/slides/16.png) | ![17](docs/readme/slides/17.png) | |

</details>

## Stack

<table>
  <tr><td><b>Core</b></td><td>Python 3.12 · uv · FastAPI with server-rendered pages · SQLite · Vega-Lite charts</td></tr>
  <tr><td><b>Language model</b></td><td>at most two calls per answer, never writes a figure, a name or a quote; provider is one setting (NVIDIA Nemotron, Gemini; Mistral Large 4 tested)</td></tr>
  <tr><td><b>Forecasts</b></td><td>scikit-learn gradient boosting on Elia Open Data; the language model takes no part</td></tr>
  <tr><td><b>Surfaces</b></td><td>Microsoft Teams bot · email · mobile web page · MCP server</td></tr>
  <tr><td><b>Operations</b></td><td>one Azure VM under systemd over HTTPS · a worker collecting 41 sources · nightly evaluation and backup</td></tr>
  <tr><td><b>Quality</b></td><td>504 offline tests (one file per spec requirement) · ruff · CI on every push · 500-line limit per file</td></tr>
</table>

## Run it

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/) and `pdftotext` (poppler-utils).

```bash
uv sync --all-groups
uv run pytest -q                 # offline, under a minute
cp .env.example .env             # fill ONRECORD_LLM and its key; QR_SECRET for the web page
uv run onrecord init             # data/onrecord.db: every source backfilled, ledger loaded, facts precomputed
uv run onrecord serve            # http://localhost:8000/?k=<QR_SECRET>
uv run onrecord worker           # keeps collecting; alerts, digests, nightly evaluation and backup
uv run onrecord ask "Why was the imbalance price so high on 9 November 2026?"
```

Containers, the evaluation loop, deployment and the full list of what does not work:
[`docs/operations.md`](docs/operations.md).

## Repository

| Path | What |
|---|---|
| `onrecord/` | the product: `ask.py` (understand → search → choose → verify), `questions/`, `collect/`, `facts/`, `surfaces/`, `evals/` |
| `tests/` | one test file per requirement of [`docs/spec.md`](docs/spec.md) |
| `proof/` | scripts that reproduce every measured result |
| `pitch/`, `video/` | the [final deck](pitch/on-record-final.pptx), and a team explainer video generated by code |
| `docs/` | [spec](docs/spec.md), domain glossary, data sources, [pitch numbers](docs/pitch-numbers.md), [operations](docs/operations.md) |

## Team

| Who | Did |
|---|---|
| **Rayane Rousseau** | Lead: product, architecture, ~90% of the code (273 of 327 commits), pitch deck, gave the pitch |
| Mirac Demirci | "Now and next hours" views, day-ahead backtests, tester fixes, pitch deck (with Rayane) |
| Vikhyath, Nishith | Product decisions, jury Q&A |
| Claude Code (Claude Max) | Pair programmer |

## Status

Built from 29 November
to 10 December 2026 for the Grid Infrastructure AI Hackathon (Ultrahack × Elia Group,
BeCentral Brussels), pitched on 11 December 2026. The project is archived: the code is frozen, and the Azure deployment
was temporary.

Data: Elia Open Data (CC BY 4.0), energy-charts.info / SMARD.de (CC BY 4.0), CREG and ACER public decisions; each
source's terms are recorded in [`onrecord/sources.yaml`](onrecord/sources.yaml). Third-party assets and licences:
[`CREDITS.md`](CREDITS.md). The organisers' brief and event files were Restricted Distribution and are not included.

Code: [MIT](LICENSE), keep the copyright notice when you reuse it. Data and third-party assets keep their own licences.

---

<p align="center">
  <b>Found this useful or interesting?</b> A ⭐ on the repo helps other people find it.<br>
  <a href="https://github.com/Rayane0001/ultrahack-grid-infrastructure/stargazers"><img alt="Star On Record on GitHub" src="https://img.shields.io/github/stars/Rayane0001/ultrahack-grid-infrastructure?style=social"></a>
</p>
