# Pitch numbers

Every figure the pitch or a jury answer may use, with where a juror can open it. Read at the freeze pass (10 Dec 2026,
00:00) from the deployed scoreboard (`/scoreboard`) and the files named. Live rows change every night (question set at
02:00): read the scoreboard again on 11 Dec before 09:00 and update this file; a slide says what the page says then.
"Model" in the last column means a model graded it and no person checked it: say so out loud.

## The product on its own questions (live, `/scoreboard`)

| Number | What it says | Measured | Graded by |
|---|---|---|---|
| 1 wrong of 42 | Fixed question set, 4 languages, 6 traps; the one miss: q5-nl-brp left out Febeliec | run of 9 Dec 01:02, NVIDIA model | code, against answers frozen by hand |
| 12 then 16 wrong of 42 | The two runs before (8 Dec 01:03, 7 Dec 22:07): the rate came down as we fixed it | scoreboard, "one line per run" | code |
| 98 of 98 | Sourced lines with a live link and a date | 9 Dec 01:02 | code |
| 3 | Items shown again when "what's new" is asked twice (6 questions): a novelty miss, not zero | 9 Dec 01:02 | code |
| 3.2 s median, 6.6 s p95 | Time to answer on the question set | 9 Dec 01:02 | code |
| 26 of 47 | Real questions re-run at their own instant that gave the same lines: Q2 to Q6 let the model pick 3 of the candidates | 9 Dec 01:02 | code |
| 152 | Answers to real questions on the deployed service; 2 rated, both "useful" (n too small to quote as a rate) | 10 Dec 00:00 | people who asked |
| 0 wrong of 2,200 | Bulk checks read from the raw rows (no model), on a copy of the production record | 9 Dec 23:30, `onrecord eval --bulk` | code |
| 0 wrong of 214 | Development set with the free NVIDIA model, and 0 "not found" while the record held the answer (commit 058dea4) | 9 Dec evening | code |

## Quotes and positions

| Number | What it says | Where | Graded by |
|---|---|---|---|
| 334 of 340 (98%) | Quotes extracted from 21 letters of 7 Elia consultations found word for word; the 6 others are never shown | `/scoreboard`, Quotes; `proof/positions/` | code |
| 88 decisions, 14 letters, 153 of 166 (92%) | Extension to the annexes of other CREG decisions: quotes kept word for word under the organisation's own name | `/scoreboard`, Quotes | code; their stances: model |
| 150 of 157 (96%) | Points of Elia's own consultation reports found by the reading step | `HANDOFF.md`, `proof/positions/` | model |
| 77 of 125 (62%) | Stance per topic predicted from a party's history, replayed on 4 consultations; 55% without history; 47 of 125 (38%) for "same as usual" | `/scoreboard`, Predicted reactions | model |
| 12 of 64 (19%) | Guessing the specific points a party will raise: failed (11 of 64 without history). Shown under "What failed", not offered | `/scoreboard`, What failed | model |
| 98 predictions, 37 parties | Stance predictions on ACER's open consultation PC_2026_E_10, made 9 Dec before any response is public; graded after it closes on 17 Dec. The 62% was measured on Elia consultations, never on ACER's | `/scoreboard`, Predicted reactions | not graded yet |

## Alerts and forecasts

| Number | What it says | Where | Graded by |
|---|---|---|---|
| 84% of 1,631 | Spike model (top-5% imbalance price in the next 90 minutes), trained to 2025, tested 1 Jan to 6 Dec 2026: alerts right; 71% for "prices already high in the last hour", 13% at random | `/scoreboard`, Alerts; `uv run proof/spike_model.py data/elia_cache` | code |
| 37% against 32% | The same when prices were still calm (7% at random): the honest, smaller edge | same | code |
| 11 of 11 | Live spike alerts graded right since 8 Dec. Two days, mostly a high-price day: say the n, never "100%" alone | `/scoreboard`, Last alerts | code, on Elia's published price |
| 11% against 4% | A top-1% price within 90 minutes of a forced-outage notice of 300 MW or more, against any 90 minutes (87 notices since 22 May 2024) | `/scoreboard`; `proof/elia_proof.py alert` | code |
| 51% of 407 against 35% | Tomorrow's risky hours (decided at 18:30 for the next day), 2026 test: alerts right, against "same hour yesterday"; +16 points, 95% interval +6 to +26 | `/scoreboard`; `HANDOFF.md`; `proof/outlook_backtest.py` | code |
| 42.3 against 32.6 EUR/MWh | Day-ahead price forecast before the auction loses to "same hour today": not shown | `/scoreboard`, What failed | code |
| 32% against 35% | Tomorrow's risky hours without day-ahead prices lose: not shown | `/scoreboard`, What failed | code |

## Case and data

| Number | What it says | Where |
|---|---|---|
| 9 Nov 2026, 17:54 UTC, −1,030 MW, 1,234 EUR/MWh | Tihange 3 trip: notice at 17:56, the imbalance price peak after it | `python3 proof/elia_proof.py check` |
| 26 of 30 | Deepest shortfalls with a public driver found (a coincidence, not a proven cause) | `HANDOFF.md` |
| −39% | Gap between short and long imbalance prices under the new formula, in Elia's own simulation (`ods212`) | `HANDOFF.md` |
| 914 MW, 20 units | Storage in Elia's register | `HANDOFF.md` |
| 2,776 | Facts in the deployed record, 0 without a publication or first-seen date | production record, 9 Dec 23:55 |

## Running on its own (`/journal`, `/scoreboard` "A day of operations")

| Number | What it says | Measured |
|---|---|---|
| since 7 Dec 21:25 UTC | Deployed on one Azure VM; 823 worker cycles to 9 Dec 23:55, none more than 30 minutes after the previous one; 44 cycles had a source fail (logged, retried) | production journal |
| 46.41 USD a month | List price of the VM, disk and IP (Azure Retail Prices API, 7 Dec) | `/scoreboard` |
| 31.54 + 11.23 + 3.65 USD | The 46.41 split: VM (0.0432 USD/h × 730), Premium SSD P6 64 GB, public IP (0.005 USD/h × 730) | `onrecord/evals/scoreboard.py` HOSTING |
| 7.53 USD per 1,000 answers | Gemini 4 Hydrogen at list price (1.50 / 7.50 USD per 1M tokens in / out, thinking billed as output; Google pricing page, 10 Dec) × tokens of 195 logged Gemini answers (1,440 in, 716 out each); 54 USD a month = hosting + 1,000 answers. Teams bot (Teams-managed), mailbox and sources: 0 | `data/prod.db` answer_log, provider gemini |
| 15 → 41 | Sources with terms and terms_checked, last commit of 2, 7, 9, 10 Dec | `git log -- onrecord/sources.yaml` |
| 1.69 USD | What the subscription had actually used by 9 Dec, about 1 USD a day | README, Deployment |
| 1.1 calls, 811 tokens | Model use per real answer (152 answers, 21.7 a day) | `/scoreboard` |
| 6.3 s | Median collection cycle (last 500) | `/scoreboard` |

## Do not say

- "Zero errors", or any rate without its n.
- 54% of 409: an earlier backtest figure that did not reproduce; 51% of 407 replaced it.
- A people's check (Elia experts M12, 5-second test M13, 50 stances M6, November events M8) until it is on the scoreboard.
- Recall "24 of 24" (M11) or "0 persons named" (V12): measured on the laptop, not yet on the server; quote them only once the scoreboard shows them.
