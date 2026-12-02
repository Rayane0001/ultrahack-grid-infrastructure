# Ultrahack Submission — Challenge 1 (Market Intelligence)

Submitted on 29 Nov 2026: this is what the jury has read.

## Title

```text
On Record: market intelligence scored against Elia's own reports and data
```

## Summary (public)

```text
An assistant for Elia's market teams, in Teams and email. Ask what happened, who is affected and what parties said, and get a sourced, dated answer. Tested on public data: it finds 96% of the points in Elia's consultation reports and names a party's stance right 62% of the time.
```

## Problem

```text
Elia's market teams have more to follow and less time to analyse it, so colleagues wait for the next update or ask someone else. Most of what they need is already in public records that nobody has time to read daily: Elia's own 110 open datasets, consultation responses, regulator decisions. The Tihange 3 trip was in Elia's outage data two minutes after it happened. A 60 MW Aspiravi battery appeared in Elia's unit list on 25 November. News repeats these facts later, several times. And an assistant that sounds right but gets one figure or date wrong is not trusted twice.
```

## Solution

```text
An assistant in Teams and email. Each answer: what happened, who is affected, what they said, in three sourced, dated lines.
1. The model never writes a figure: each is a query on Elia Open Data or ENTSO-E, shown with the query.
2. Every statement is an exact quote, checked word for word by code or dropped.
3. Events: a model trained on Elia's data alerts before price spikes. "Has this happened before?" is answered by cause, not by price.
4. Rules: a change is shown with Elia's simulation next to actual prices, then the units it touches.
5. Parties: a ledger of consultation responses by party, topic and stance. Registers before press. One story counts once.
6. A likely reaction comes with the past quotes behind it and its measured hit rate.
7. It says where it looked when it finds nothing.
```

## Description

```text
MEASURED on public data, 29 Nov 2026.
PARTIES. From 21 response letters to 7 Elia consultations (2023-2025, via CREG) it extracted 340 positions of 7 parties. 334 quotes match the letter word for word; the other 6 are flagged. It found 150 of the 157 points in Elia's own reports (96%); 5 of the 7 misses are thanks or typos.
LIKELY REACTION. Given a topic, it names the party's stance in 62% of 125 cases; "same as usual" gets 38%. Guessing which points a party will raise works 1 time in 5, so we label those as guesses. Matching was graded by a model, not yet by a person.
MARKET. Model trained on 2024-2025, tested on 2026: 80% of its spike alerts are right; "last price" gets 68%. After a forced-outage notice of 300 MW or more, a top-1% price follows 3.3 times more often. On the 30 deepest shortfalls it names a public driver in 26, "not explained" in 4.
RULE. New imbalance price formula, on Elia's simulation: the gap between short and long prices falls 39%; Elia's register lists 914 MW of storage.

BUILD. One collector per source, in EN, NL, FR, DE. Each fact stored once with link, publication date, first-seen date. Companies only: contact fields dropped. elia.be blocks automated readers; we use CREG's copies.

SELF-CHECK. Quotes matched by code, figures recomputed, readings scored against Elia's reports, daily. We show the error count; we do not claim zero.

RUN. A Teams bot, a mailbox, one daily job on Azure.

TEAM. Two developers building with Claude Code.
```

## Evidence for every claim above

Reproduce the event, party and rule answers: `python3 proof/elia_proof.py check`, `python3 proof/elia_proof.py units 2026-08-01` and `python3 proof/elia_proof.py rule` (stdlib only, no key; about 20 s each).

| Claim | Source (all public, checked 2026-11-29) |
|---|---|
| Tihange 3 automatic stop, start 17:54 UTC, notice 17:56 UTC, 1,030 MW, 0 MW available | Elia Open Data `ods202` (unit unavailabilities) |
| System imbalance -1,440 MW at 19:15 UTC; price 1,234.34 EUR/MWh at 18:30 and 18:45 UTC | `ods134` |
| Deepest shortfall since 29 June 2024 (-1,681 MW) | `ods134`, sorted by system imbalance |
| Wind +93 MW, load -52 MW, solar 0 MW versus Elia's latest forecast at 19:15 UTC; 451 MW unexplained | `ods031`, `ods001`, `ods209` |
| Five other days beyond -1,150 MW: 2024-06-29 and 2024-07-15 and 2025-06-14 (solar), 2024-08-24 and 2025-01-05 (wind); price peaks 454 to 800 EUR/MWh | `ods134`, `ods032`, `ods031` |
| Up to 893 MW of mFRR activated that evening | `ods132` |
| 20 units labelled Energy Storage, 913.79 MW, on 28 Nov 2026; Aspiravi Harelbeke BESS 60 MW first listed 25 Nov 2026 (Belgian date) | `ods179` |
| New formula, Jan to Jul 2026, 20,352 quarter-hours: average 95.2 actual vs 96.7 simulated; system short 141.3 vs 124.9; system long 45.8 vs 66.4 EUR/MWh | `ods212` (Elia's simulation for the T&C BRP consultation of 18 May 2026) vs `ods134` |
| 6 Apr 2026 (Easter Monday), 11:45 to 12:45: actual -15,000, simulated -2,721 to -6,573 EUR/MWh | `ods212` vs `ods134` |
| 30 deepest shortfall days since 22 May 2024: a public driver of 200 MW or more (forced outage, or wind, solar or load versus Elia's latest forecast) in 26; none in 4 (2024-05-24, 2024-06-03, 2024-06-20, 2026-05-25); median share explained 78% | `python3 proof/elia_proof.py coverage` (about 2 min): `ods134`, `ods202`, `ods031`, `ods032`/`ods209`, `ods001` |
| 340 positions from 21 letters, 7 consultations, 7 parties (FEBEG, Febeliec, Centrica, Yuso, BOP, Fluvius, ABOUSCO); 334 quotes word for word; 150 of 157 points in Elia's reports found | `proof/positions/` (README, logs, `ledger.json`); sources: annexes of CREG decisions (B)2748, 2755, 2992, 3018, 3023, 3047, 3143 |
| Stance right in 77 of 125 topics with the party's history, 69 without, 47 for "most frequent past stance"; 12 of 64 predicted points came true (11 of 64 without history) | `proof/positions/stance.py`, `predict.py`, `prec.py`. Graded by a model |
| Spike model: trained on 56,543 quarter-hours to 31 Dec 2025, tested on 31,862 in 2026; at the same number of alerts (5% riskiest) 80% right vs 68% for "highest price in the last hour"; for spikes not yet started 37% vs 32% (average 6%); average precision 0.637 vs 0.556 | `uv run proof/spike_model.py` (scikit-learn gradient boosting). Validated values stand in for near-real-time ones |
| 85 forced-outage first notices of 300 MW or more since 22 May 2024 (same unit within 6 h counted once): top-5% price (286 EUR/MWh or more) within 90 min in 33% vs 14% for any 90 min (2.3 times); top-1% (400 or more) in 12% vs 4% (3.3 times); notice a median 56 min before the price peak, before it in 26 of 28 | `python3 proof/elia_proof.py alert`: `ods202`, `ods134`. Lost MW is registered minus available capacity, not measured output; 12% is 10 events |
| Gap between average short and long prices: 141.3 - 45.8 = 95.5 actual, 124.9 - 66.4 = 58.5 simulated, -39% | `proof/elia_proof.py rule` |
| Largest storage units: Luminus Visé 150 MW, Vilvoorde 2 x 100, Estor-Lux II Aubange 100, Harmignies 76.3, Aspiravi Harelbeke 60 | `ods179`, 28 Nov 2026 |
| 110 open datasets | Elia Open Data catalogue API |
| BRP list has contact, phone and email fields | `ods196` schema (we read `displayname`, `officialname`, `eiccode` only) |
| FEBEG and Febeliec quotes; consultation 3 Sep to 3 Oct 2025; FEBEG letter dated 3 Oct 2025 | Elia consultation report (Nov 2025) and both response letters, in the annex ZIP of CREG decision (B)3143 of 5 Feb 2026, creg.be |
| elia.be blocks automated readers | HTTP 403 with a Cloudflare challenge on every page tried, including robots.txt |

Context we did not put in the form, for the pitch:
- Day-ahead price in Belgium was already 550 EUR/MWh at 18:00 UTC on 9 Nov (energy-charts.info), so the 1,234 peak versus 454 to 800 in earlier cases is not only about the outage. That is interpretation and must be labelled as such.
- VRT ran the story on 11 Nov ("... en plots viel dan nog een kernreactor uit"); Headliner.nl repeated the same headline that evening. One story, counted once.
- Flémalle CCGT (890 MW) has 63 forced-outage notices in the last 12 months in `ods202`.
- New formula: 23 Jun 2026 19:45, actual 2,131 becomes 561 EUR/MWh. One odd point to raise with Elia: 18 Jun 2026 11:00, actual 33 but simulated 7,834. We have not verified whether the new formula is live yet; the form only says "consulted 18 May 2026".
- Limits found while testing: the 15 Aug 2026 spike (3,121 EUR/MWh with only -72 MW imbalance) is a bid-price event the script does not explain, and it says so. Capacity bids (`ods206`, `ods207`) carry no company name. `opendata.elia.be/robots.txt` disallows `/api/` for crawlers, so confirm with Elia that scheduled API use is fine. febeliec.be disallows AI crawlers, so take its positions from Elia and CREG copies.
