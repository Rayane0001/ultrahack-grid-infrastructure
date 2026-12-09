# Specifications — On Record

v2.0. Private. Editable by any agent. Never reuse an ID. Write the date in "Done" only when the test passes. A change to a requirement or a shared contract is its own commit, with a message starting `spec:`.

## 0. Reading guide

- Product: an assistant for Elia's market teams (Challenge 1). Brief: `docs/c1-brief.md`. Submitted form: `brainstorm/submission-draft.md`. Event dates: `context.md`. Rules: `AGENTS.md`.
- Everything here is in scope. Build in the order of §12. At code freeze, a requirement whose test fails is removed from the demo and listed under "what does not work". Nothing half-done on screen.
- `proof/` holds working scripts and the results measured on 29 Nov. Reuse the logic, never edit the files. "Reuse:" names the script.
- One test per requirement in `tests/`, named after its ID.
- Code, README, default interface: English.
- Requirements added for the code freeze: `docs/spec-freeze.md`.

## 1. Goal and scoring

Win Challenge 1. The jury scores what runs on 11 Dec.

| Jury criterion | What satisfies it |
|---|---|
| Relevance: what matters for the product and role, nothing else | Profiles, stated rarity, "why for you", silence when nothing changed (§3) |
| Reliability: source and date everywhere, few errors, says when it does not know | The model cannot write a figure or a name; verifier in code; receipt; "nothing found, here is where I looked" (§4, §7) |
| Usefulness: usable as is in an analysis or a meeting | The brief's 6 questions, 3 items then a one-page brief, copy with sources, chart (§5) |
| Innovation | Quotes checked word for word, figures by query, news linked to data, likely position measured and graded, event replay |
| Usability | Teams, email, mobile web page (§6) |
| Security and privacy | Public sources, organisations only (§10) |
| Scalability and maintainability | One collector per source, automatic job, measured cost (§9) |

Elia's 5 measures, computed by the tool on itself every day (M2):

| Measure | Elia's test | Target |
|---|---|---|
| Traceability | Lines with a working link + a date | 100% |
| Accuracy | Wrong facts, figures, dates, names on the question set | 0, and the count is shown |
| Relevance | Reviewer rating per item, for a role | 80% "useful" on the mentors' ratings |
| Novelty control | Old or repeated news shown as new | 0 |
| Speed | Time from question to usable answer | median ≤ 8 s, p95 ≤ 20 s |


## 2. Starting point

Scripts in `proof/`, no product around them, nothing running continuously:
- `elia_proof.py`: `spike`, `units`, `rule`, `coverage`, `alert`, `check`.
- `spike_model.py`: 80% of alerts right against 68% for the baseline, on validated values.
- `positions/`: 340 positions in `ledger.json`, 334 quotes word for word, 96% reading test, 62% stance (graded by a model).

## 3. Users and profiles

Two kinds of users: those who decide how Elia's market products evolve, those who meet clients and partners (BSPs).

| ID | Requirement | Test | Done |
|---|---|---|---|
| U1 | A profile = a product + a kind of role, defined in `profiles.yaml`: topic keywords (4 languages), datasets, files, kinds of parties followed, rarity thresholds. | Adding a profile = editing the file, no code | 2026-12-07 |
| U2 | 4 starting profiles: aFRR/mFRR reserves (BSP), imbalance (BRP), storage and new entrants, client relations. | The 4 load and each filters differently | 2026-12-07 |
| U3 | Every fact (position, event, file step, news item, register change) carries product tags. | Same question, two profiles: different, justified answers | 2026-12-07 |
| U4 | Stored per user, nothing else: channel identifier (Teams id, email address, or anonymous cookie on the web page), profile, language, date of last update, facts already shown. Last update and shown facts change only when a digest is sent or a Q1 answer is given. No history = last 7 days. | Database inspected; Q1 asked twice on the web page from the same phone | 2026-12-07 |
| U5 | Stated rarity: an item is flagged only if rare for the profile, and the rarity is written ("deepest shortfall since June 2024"). Otherwise silence, logged in the journal with the reason. Thresholds in `profiles.yaml`, tuned on history, shown. | A quiet day produces "nothing notable" and "kept silent" journal lines | 2026-12-07 |
| U6 | "Why for you": each digest item carries the profile rule that selected it ("storage profile: new unit of 25 MW or more"), produced by code from the tags. | Changing profile changes the reason or removes the item | 2026-12-07 |
| U7 | First contact: one question, "What is your product?". Changed later by writing "profile mFRR". Without a profile the "what's new" answer (Q1, the only one a profile filters) is unfiltered and says so; a "what's new" question that names one product ("what matters for mFRR?") is filtered on it for that answer only, and says so; there every change to that product's units counts, whatever its size (a 24.9 MW battery is below the 25 MW rule, not below "anything new on batteries?"). | First message from an unknown user on each surface | 2026-12-07 |

## 4. Rules

| ID | Rule |
|---|---|
| R1 | The model never writes a figure. A displayed figure comes from an allowed origin (§5.4 "Figure origins"), is written by code, and is shown with its query or computation. |
| R2 | Every statement attributed to a party or an outlet is an exact quote, checked word for word by code against the stored text, or dropped. Reuse: `quote_verbatim` in `proof/positions/`. |
| R3 | Every line carries a link to the source and its publication date. |
| R4 | When it finds nothing, it says where it looked: sources, period, number of documents. |
| R5 | Fact, quote, reading (interpretation) and prediction are distinct by a word, not only a colour. A prediction shows the past quotes it rests on and its measured hit rate. |
| R6 | Registers before press. One story counts once, with its first-seen date. |
| R7 | Organisations only. No record, search or answer about a person. Signatories never extracted. Contact fields of `ods196` never read. |
| R8 | Public sources only, terms of use respected, no circumvention. elia.be blocks scripts: never fetched by script. |
| R9 | The error count is shown. Zero is never claimed. What failed stays shown (guessing specific points: 12 of 64). |
| R10 | Closed answering, open collection. Answers come only from the dated record. If the subject is absent, the tool may run a targeted collection (D8), store the results with their dates, then answer from the record. No web result goes straight into an answer. The analysis block (F13) is the one place where the model's own knowledge is shown, as reasoning and never as a fact. |
| R11 | Every query takes an "as of" date (`as_of`): only facts whose `visible_from` (§5.4) is earlier are visible. |

## 5. What the tool answers

### 5.1 Format

| ID | Requirement | Test | Done |
|---|---|---|---|
| F1 | First answer: 3 items at most (§5.4 "Item"), then "Do you want the full brief?". | No first answer in the test set exceeds 3 items | 2026-12-02 |
| F2 | The full brief, on request: every item found, sorted, one printable page. | "yes" after an answer returns the brief | 2026-12-02 |
| F3 | Every figure is clickable to its query or computation. A value read from a dataset opens that row on the source's portal. | Clicking returns the same value | 2026-12-02 |
| F4 | Sources disagree: both values shown, each with its source. | A unit's capacity in the press against `ods179` | 2026-12-07 |
| F5 | Source older than 12 months: the age is flagged. | Dedicated test case | 2026-12-02 |
| F6 | Answer in the language of the question (EN, FR, NL, DE): templates and labels in the 4 languages. Quotes are never translated. When the quote's language differs from the question's, our English summary (`claim`) is shown under it, marked "summary (ours)"; a `claim` is stored only if its figures appear in the quote and its names in the party table. | Same question in the 4 languages: same facts, same sources | 2026-12-02 |
| F7 | Question outside the record: "not covered", what the tool does cover, and an offer to collect (D8) when it is about an organisation or a market topic. | Trick questions of the test set | 2026-12-02 |
| F8 | A chart comes with answers about a market event (price, imbalance, drivers in MW) and about a file (its dated steps). | Readable on a phone; same values as the text | 2026-12-02 |
| F9 | Receipt under every answer: sources consulted, live links, quotes verified, figures recomputed, lines rejected, duration. | Present on every surface; numbers match the journal | 2026-12-02 |
| F10 | Copy for a note: the text with numbered sources (title, date, link). A chart's data downloads as CSV. | Pasting into Outlook and Word keeps the links | 2026-12-02 |
| F11 | Follow-up question: "and for Febeliec?" reuses the topic and period of the previous question. One level of memory. | 3 chains in the test set | 2026-12-02 |
| F12 | "Are you sure?", "where does that figure come from?" after an answer: each line of that answer with how it was made and its check redone now (query re-run, quote searched again in the stored letter); the model wrote none of its figures or names. | A challenge after a Q2, a Q5 and a Q1 answer | 2026-12-09 |
| F13 | "Our analysis", only when asked: after an answer ("your analysis?", "what do you advise?"), or when the question itself asks for advice, an impact or a what-if ("should we…", "what if we…"). The model reasons freely, with its own knowledge of the market, over every line the question found, every quote of the party or topic asked about, and the market backdrop computed by code. It is shown under the sourced lines, apart from them and labelled as ours (the brief: "keeps what sources say apart from its own interpretation"): a position, at most 5 points (why, risk, watch, ask), a confidence level and what it is least sure of. A point shows the lines of the record it rests on, with source and date, or "own reasoning". The facts stay locked: the analysis writes no quantity at all (a quantity is read on the line a point rests on), and code deletes a sentence that holds a figure, or a date, a year, an identifier or an organisation name absent from the record given to the model, or a person's name, and counts it on the receipt. A position deleted whole is asked once more, the model told what was deleted and why; deleted again, no analysis is shown. Its quality is not measured, and the block says so. | An analysis asked after a Q4 answer; a point with a figure (even one of the record), an unknown date, identifier or organisation, a person: deleted and counted; a position deleted twice: no analysis; a what-if question gets lines and analysis in one answer; a plain question makes no extra model call |  |

Every surface renders the same answer object (§11). Visible text is assembled by code from templates and exact quotes. The model's free text is the optional "reading" line (no digit, names from the party table) and, when asked, the analysis block (F13).

### 5.2 The brief's six questions

Each must work on any date since 22 May 2024 and any party in the registers.

**Q1. "What happened this week that matters for my product?"** Done: 2026-12-09
- Answer: items new since this user's last update, filtered by profile (U3), rarity (U5), justified (U6): market events, register changes (`ods179`, `ods202`), regulatory steps, deduplicated news about parties.
- Test: two requests in a row, the second answers "nothing new". A story carried by several outlets appears once.

**Q2. "Prices spiked on Tuesday evening. What happened, and has this happened before?"** Reuse: `elia_proof.py spike`, `coverage`. Done: 2026-12-09
- Answer: the spike (price, time), the drivers in MW, the unexplained share, the units affected, the precedents (§5.4), each with its main driver; those sharing this event's main driver come first, labelled "same cause", the others "different cause".
- Both directions: price spikes and negative prices. Dates in everyday language are understood. Belgian and neighbouring day-ahead prices are added as context, marked "reading". Says "not explained" when so (15 Aug 2026: spike without a shortfall).
- Test: `elia_proof.py check` (Tihange 3 = −1,030 MW) passes through `ask`; 6 Apr 2026 (−15,000 EUR/MWh) comes out with its drivers; 10 random dates give figures identical to the queries.

**Q3. "Where does this regulatory change stand, what would it mean for us, and what is the next step?"** Reuse: `elia_proof.py rule`, `units`. Done: 2026-12-09
- Answer: the dated timeline of the file (consultation opened, closed, Elia's report, proposal to CREG, decision, entry into force), each step with its source; the next step as written in a source, otherwise "not found"; the quantified effect when Elia published a simulation (`ods212` against `ods134`); the units affected (`ods179`); who said what.
- Test: for the 7 files of the ledger and one ACER file (D11), every timeline date equals the hand-read value in its reference document: Elia's consultation report (CREG annex) for opened, closed, report; the CREG decision for proposal and decision; for entry into force and next step, the document that states them, else expected value "not found".

**Q4. "I meet Company X on Thursday. What should I know?"** Done: 2026-12-09
- Answer: what it did recently (registers first, press second), what it said (latest position, quote), what was not found ("no public statement on Y in the last 12 months"). Full brief: assets, positions by topic, evolution, news, open consultations.
- A party with no letter gets registers and press, with "no response found in N consultations". A company absent from the record triggers D8.
- Test: works for the 7 parties of the ledger, 10 companies from `ods179` and `ods196`, 3 companies absent from everything.

**Q5. "Who supports this proposal, who opposes it, and why?"** Reuse: `positions/ledger.json`. Done: 2026-12-09
- Answer: per party, stance and exact quote, date of the letter, link to the CREG decision. Parties with no response are listed as such.
- Test: the example of §5.5 (activation strategy, decision B3047) comes out identical.

**Q6. "Based on its past positions, how is Company Y likely to react to this new topic?"** Reuse: `positions/stance.py`. Done: 2026-12-09
- Answer: the likely stance, marked "prediction", with the closest past quotes and the measured rate (62% against 38% for "same as usual"), or "no prior position found". Specific points are not predicted, or else marked as a guess (19% hit rate). No role play. Every prediction goes into the prediction ledger (M5).
- Test: a topic with no precedent returns "no prior position found".

**Q7. "Can you forecast the grid for the next 5 hours?" / "Is there a spike risk now?"** Done: 2026-12-09 (Elia's day-ahead and most recent forecasts are both kept; the spike model reads the day-ahead one it was trained on)
- Answer, written by code: Elia's most recent forecast of load, wind and solar over the hours asked (6 if none), each line with the Elia query that returns it, or "no forecast collected" per series; then the latest live spike-risk score (P1), ranked against its 2026 test, with the test's hit rate and baseline. The model only picks the type and metric (`grid_outlook`, `spike_risk`). Over a past period (`questions/counts.py`), also by code with the query that returns each figure: imbalance price statistics (`price_stats`: average, highest with its quarter-hour, lowest, negative quarter-hours), forced outages per unit and per owner (`outage_ranking`, one outage per notice series), MW and units of a technology on the latest unit register and those new since the start of the period (`installed_mw`); no period asked: the year before, said in the line; months and years are Belgian ones.
- Test: `test_grid_outlook_for_the_hours_asked`, `test_spike_risk_on_request` (P1_P2); `tests/test_Q7.py`.

**Q8. "Any storm warning?" / "Is anything critical right now?"** Done: 2026-12-09
- Answer, written by code, three lines at most: weather warnings in force for Belgium and its neighbours at the level, in the countries and of the types the reader's profile follows (rule `warning` of `profiles.yaml`; starting values, no history to tune them on) (D13), each with the national service's own title, its time of issue and its validity; forced outages of 300 MW or more (`ods202`) still running, with the measured rate of P2; the latest spike risk (P1), a prediction with its hit rate, its baseline and the age of its inputs, at alert level only while its 90 minutes run; the rest waits in the brief. Each line names the profile rule that selected it (U6) and the age of what it read. Nothing in force: "nothing active", with what was checked and when. A warning has no measured effect on prices until we hold its history: its line says "no history yet: collected since <date>".
- Test: a recorded orange warning comes out with its title word for word; a feed read more than 10 minutes ago gives "not up to date since", never a warning; a quiet instant gives the "nothing active, checked at" line (`tests/test_Q8.py`).

**Q9. "What is coming in the next 24 to 36 hours?"** Done: 2026-12-09 (without the spike risk per hour, which waits for P6)
- Answer: Elia's forecasts of load, wind and solar (Q7) over the period; the day-ahead prices already published for Belgium and its neighbours, as facts; the spike risk per hour only if its backtest holds (P6). Three lines at most, Belgian prices first, the neighbours' in the brief. It is the answer of a forecast asked over 12 hours or more (the hours written in the question, else the period the model read), capped at 36 hours; a period that starts beyond 36 hours gets the absence line.
- Test: after the auction's publication tomorrow's prices are facts with their source; before it the line says they are not published yet; "will prices spike next Tuesday?" gets the absence line (`tests/test_Q9.py`).

**Q10. "What changed in the last hour?"** Done: 2026-12-09
- Answer: what is new and rare for the profile since the previous hourly report (prices, imbalance, outages, warnings, press): Q1 over one hour, with the report's own list of what it showed, so an item is new once. Nothing: "nothing new since HH:MM", with the sources checked. A report to read or ask for, never a push: the worker writes it once an hour for each profile and for none, in English, the page's language (`surfaces/report.py`), kept two days; the other languages are answered in the ask box. Asked in the ask box, a period that starts within the last 24 hours is answered as such and does not move the user's last update.
- Test: two reports in a row never share an item; an empty hour gives the "nothing new since" line (`tests/test_Q10.py`).

**Q11. "What did the market do after news like this?"** Done: ☐
- Answer: for a recent press story of kind K (the closed list of §5.4), the number of past stories of that kind followed by a market event (D10) within N days, against the share of all days followed by one. n is shown; under 10 precedents: "too few precedents". Labelled "precedent", never "forecast": no price is predicted from a headline.
- Test: the counts equal the SQL over `story` and `event`; a kind with 9 past stories says "too few precedents".

### 5.3 What the tool says without being asked

| ID | Requirement | Test | Done |
|---|---|---|---|
| P1 | Alert before a price spike, on near-real-time data. Reuse: `spike_model.py`. | Live precision on the scoreboard with its start date and number of alerts, next to the test's 84% and its baselines on the same test (71% alerting whenever prices were already high in the last hour; 13% at random; for spikes not yet started 37% against 32%); the latest score on request ("spike risk now?": Q7 `spike_risk`) | 2026-12-09 |
| P2 | Alert on a forced-outage notice of 300 MW or more (`ods202`), with the measured rate (top-1% price within 90 min: 11% against 4% at any time, 87 notices since 22 May 2024, `elia_proof.py alert` rerun 7 Dec 2026). Reuse: `elia_proof.py alert`. | Notice time and alert time logged | 2026-12-07 |
| P3 | Digest per profile, daily or weekly as chosen, by email and Teams. It is Q1 sent unprompted. A reply to it is a question. | A subscriber receives their profile's digest; their reply gets an answer | 2026-12-07 |
| P4 | Rule change detected (new CREG decision, consultation opened or closed): flagged to the profiles concerned. | A new CREG decision appears in the next digest | 2026-12-07 |
| P5 | Predictions on current consultations: for each open or recently closed Elia consultation whose public text we hold (§14.6), the likely stance of each ledger party is logged and dated before the responses are published. | Predictions with their dates visible in the ledger | |
| P6 | A forecast is shown only if its backtest beats its best naive baseline. Method: the target stated exactly; trained to 31 Dec 2025, tested from 1 Jan 2026; the alert budget fixed before the test; baselines persistence ("same hour yesterday"), the hour-of-day rate of the training period, and random. Tried at the day-ahead horizon: the spike risk per hour of tomorrow, the day-ahead price before its publication, and the same models with weather added. A forecast line is a "prediction" with its target, its inputs and their age, its hit rate, the best baseline and the test period; a loser is listed under the scoreboard's "What failed" and produces no line. New script in `proof/`. | `uv run proof/outlook_backtest.py` prints the table of `HANDOFF.md`; a model that loses produces no line (`tests/test_P6.py`) | 2026-12-09: backtests run, nothing shown. Losers under "What failed": the spike risk per hour of tomorrow without day-ahead prices, the day-ahead price before the auction. With day-ahead prices the hourly spike risk wins (54% of 409 alerts right against 35%, setting chosen on Jul to Dec 2025); the product does not compute it yet. Weather: not run, no source with checked terms |
| P7 | The 07:00 digest gains the day's outlook lines (Q9), each prediction with its track record. | A subscriber's digest holds the outlook lines under what is new; a morning with nothing new still sends nothing (`tests/test_P7.py`) | 2026-12-09 |

### 5.4 Definitions

Starting values from `proof/`. Change them here first, then in the code.

| Term | Definition |
|---|---|
| Times | Stored in UTC, shown in Belgian time, labelled. "Tuesday evening" is read in Belgian time. `ods179` dates are Belgian calendar days. |
| History start | 22 May 2024, first row of `ods134`. |
| Extreme price | A quarter-hour whose imbalance price is in the top 5% or top 1% since history start (286 and 400 EUR/MWh on 29 Nov 2026), or in the bottom 1%. Thresholds recomputed nightly and shown. |
| Event | The extreme quarter-hours of one Belgian day in one direction (shortfall or surplus), described at the quarter-hour of largest system imbalance within 2 h either side of the price extreme. |
| Drivers | Four, in MW. Forced outages: first notice per unit in the 3 h before, lost MW = `technicalpmax` − `availablepowerduringoutage`, 100 MW or more. Wind, solar, load: measured minus `mostrecentforecast`. Solar: `ods032` up to 25 Oct 2026, `ods209` from 26 Oct 2026. |
| Main driver | The largest driver in the direction of the imbalance if 200 MW or more; otherwise "no public driver above 200 MW". |
| Not explained | System imbalance minus the sum of the four drivers. |
| Not covered | Absolute imbalance below 300 MW: the price came from bid prices, which we do not analyse. Said as such. |
| Precedent | Up to 5 days with the largest imbalance at 80% or more of this one's size, same direction, since history start, each with its main driver and price extreme. |
| Outage alert (P2) | First notice (`version=1`) of a forced outage losing 300 MW or more; the same unit within 6 h counts once. |
| Spike alert (P1) | Model of `proof/spike_model.py`: target = a top-5% price (threshold from the training period) within 90 min; alert on the 5% riskiest quarter-hours; features as in the script. Live inputs: `ods162` (price, imbalance), `ods002` (load), `ods086` (wind, field `realtime`), `ods210` (solar, field `measured`). These datasets also hold forecast rows for future quarter-hours: use rows whose measured field is not null. |
| Data quality | Elia's `qualitystatus` is kept; a flagged value (e.g. `DataIssue`) is shown with its flag. |
| Stance | One of `supports`, `opposes`, `asks_change`, `asks_clarification`, `other`. |
| Position | A ledger row: `creg_decision`, `consultation`, `party`, `topic`, `stance`, `claim` (our English summary, a "reading"), `quote` (displayed), `quote_verbatim`. |
| New for a user | `first_seen` later than the user's last update, and not in their `seen` list. |
| Press item | At collection, by alias match in code then by the offline model: its parties from the party table (possibly none), one kind of event from a closed list (new asset, outage, financing, acquisition, statement, regulatory step, market event, other), and its file if any. |
| Same story | Same party (or, with no party, same file or same kind of event), published within 7 days, similar titles; the earliest publication leads. |
| Rare | Per profile in `profiles.yaml`. Starting values. Market event: top or bottom 1% price, or imbalance among the 30 largest since history start. Register: new unit of 25 MW or more, or new BRP. Outage: forced, 300 MW or more. Regulatory: any new step of a file tagged for the profile. News: a story about a followed party, once. |
| Item | One line of an answer = one fact, possibly composite (an event with its drivers, precomputed with figures and queries). The limit of 3 applies to items. Outside the limit, added by code: one absence line when something asked for was not found (R4); for Q5, one tally line (who opposes or "none found", who did not respond). In Q4 the absence line may be the third item. |
| Figure origins | (a) a value read from a stored public dataset; (b) a computation by our code over those datasets (difference, sum, rank, share, "deepest since"), stored with its query; (c) one of our measured rates (62%, 19%, alert precision), linked to the scoreboard; (d) a figure inside a verified quote; (e) a date from a document's metadata. Anything else: line rejected (V2). |
| `visible_from` | The instant a fact became public. Collected live: `first_seen`. Loaded from history: outage notices, their `lastupdated`; other Elia series, measurement time + the publication lag measured on live collection (15 min until measured); unit register, the listing date; press, the publication date; letters and reports from CREG annexes, the publication date of the CREG decision. `first_seen` is stored next to it. |
| Question type "other" | Full-text search over the facts with the question's terms in the 4 languages, then the same choose and verify steps. No result: "not covered" (F7). |

### 5.5 Worked examples

Real figures and quotes (`brainstorm/submission-draft.md`, `proof/positions/ledger.json`). Receipt numbers are illustrative.

```
Q2  "Prices spiked on Monday 9 November in the evening. What happened, and has this happened before?"
1. FACT  Tihange 3 stopped automatically at 18:54 (Belgian time): 1,030 MW lost. Notice published at 18:56.
         [Elia ods202 · published 9 Nov 2026 · query]
2. FACT  The shortfall reached 1,440 MW at 20:15 and the price 1,234.34 EUR/MWh at 19:30: the deepest
         shortfall since 29 June 2024. Wind +93 MW, load −52 MW, solar 0 MW against forecast; 451 MW not explained.
         [Elia ods134, ods031, ods001, ods209 · queries]
3. FACT  Five earlier days went beyond 1,150 MW: three driven by solar, two by wind (all "different cause");
         price peaks 454 to 800 EUR/MWh.   [Elia ods134, ods032, ods031 · query]
Do you want the full brief?
Receipt: 6 datasets · 11 figures recomputed · 0 lines rejected · 4 s

Q5  "Who supports the new FRR activation strategy, who opposes it, and why?"
1. QUOTE  FEBEG, supports: "In general, FEBEG welcomes the proposed changes to the FRR activation strategy, as they
          contribute to reducing overall balancing costs and help refine the imbalance price formation mechanism."
          [response letter · letter date · annex of CREG decision (B)3047]
2. QUOTE  Febeliec, supports: "Febeliec is in favor of the proposed amendments of Elia, insofar the expectation of
          lower aFRR costs compared to mFRR materializes and of course system security is not jeopardized."
3. QUOTE  Yuso, asks for a change: "However, we note that the impact of changing the activation strategy on
          reactive balancing - a key part of Elia's balancing philosophy - has not been addressed."
Tally (by code, outside the 3 items): parties with an "opposes" position on this topic, or "none found";
parties with no response to this consultation.
Do you want the full brief?
```

Q4 follows the brief's own example: what it did, what it said, what was not found.

## 6. Surfaces

One core (`ask`), thin surfaces, same answer everywhere.

| ID | Requirement | Test | Done |
|---|---|---|---|
| S1 | Command line `ask "question"`: used by the tests and the daily question set. | The test set runs through this path | 2026-12-02 |
| S2 | Teams: conversation with the bot; answers, digests and alerts. | Question asked from the Teams mobile app, answer received | |
| S3 | Email: a dedicated mailbox; you write, it replies; digests sent; a reply to a digest is a question. | Question sent from a phone, answer within 2 min | 2026-12-07 |
| S4 | Mobile web page opened by QR code, no account: ask a question, see sources and queries, scoreboard, journal. The jury asks here. Readable at 360 px, sufficient contrast, nothing depends on hover. | 5 phones at the same time | 2026-12-02 |
| S5 | Every answer has two buttons, useful / not useful, stored per profile: Elia's "relevance" measure. | Ratings appear on the scoreboard | 2026-12-02 |
| S6 | MCP server: the core exposed as tools (`ask`, party brief, event, positions, file status) for the assistants Elia already has. | An MCP client asks Q5 and receives the same answer object | 2026-12-07 |
| S7 | Replay page: any day since history start replayed at speed, with only what was public at each instant (R11, E1). | See E1 | 2026-12-07 |
| S8 | `/ahead` (not `/outlook`: on a Microsoft host Chrome flags it as phishing): one page listing the views Q8 to Q11, three lines each then "more" (the full answer on the ask page), linked from the home page (no tab), read for the visitor's profile. Each view is first an answer of the ask box, in the same answer object: now and the coming hours are asked on request without a model, one answer a minute per profile; the last hour is the worker's report, and a report missing or older than two hours is said. The weather disclaimer is shown once. | At 360 px each view shows three lines at most (`tests/test_S8.py`); served in under 2 s on the VM | 2026-12-09 for Q8 to Q10 (0.2 s on the laptop; not measured on the VM: not deployed) |
| S9 | `/dashboard`, a tab: the record's figures on load, without a question and without a model call, one view per subject. Overview: imbalance price, day-ahead price now and tomorrow, spike risk (shown as a PREDICTION), forced outages running, load, wind, solar, then the size and state of the record (sources up to date, quotes, events, question set, journal). Market: imbalance price and system imbalance of the last 48 hours, day-ahead prices of Belgium and its neighbours today and tomorrow, Elia's forecasts for the next 36 hours, imbalance price per Belgian month. Assets and outages: forced outages running, planned outages of the week, largest price events of 90 days, their main drivers, units with the most forced outages, latest changes to installed units. Parties and files: stances on record, organisations with the most quotes, regulatory files with their last step. Every figure carries the time of its value and its source, a single value the query that returns it; a measured value more than 2 hours old is marked "not current", a missing one says so, a day only partly published gives no mean. Only what was public at the instant of the page is shown (R11). Buttons ("Explain", "Brief me", "Status") ask the question in the ask box. The owner asked for it on 9 Dec against the rule "no dashboard" of `AGENTS.md`; the ask page stays the home page. | Figures of the 9 November evening read from the fixtures, with query and Belgian time; an old value marked, a missing one said; an empty record shows no figure and no chart; a month's mean is the mean of its quarter-hours; a letter not public yet is not counted; no model call; 404 for an unknown view, and the page opens without the QR link like the others | 2026-12-09 |

- **Teams:** a Teams-managed bot (no Azure subscription) in our own tenant, the Microsoft 365 Business Standard free trial. Tenant setup in §12. Register with the Teams Developer CLI: `teams app create --name "On Record" --endpoint https://<host>/api/messages --env .env` (writes `CLIENT_ID`, `CLIENT_SECRET`, `TENANT_ID`; prints the install link). Code: Python Teams SDK (`github.com/microsoft/teams.py`, `microsoft_teams.apps.App`, `@app.on_message`). Digests and alerts: store each user's conversation id at first contact, then `app.send()`. The jury never enters our Teams: it uses S4 and we show Teams ourselves.
- **Email:** a free mailbox, no own domain, no personal name in the address; IMAP + SMTP from the standard library. Reply only to senders passing SPF/DKIM, with a limit per sender and per day.

## 7. Verification

All in code, not a second model.

| ID | Requirement | Test | Done |
|---|---|---|---|
| V1 | Quotes: every quote is found word for word in the stored source text (whitespace and hyphenation normalised). Otherwise the line is dropped and logged. | Quote altered by one word: rejected | 2026-12-02 |
| V2 | Figures: the model points to facts by identifier, in an output schema that accepts only the identifiers offered; code inserts the values. A figure or date in the final text that has no allowed origin gets the line rejected. | Answer with an injected figure: rejected | 2026-12-02 |
| V3 | Names: a party name comes from the party table, never from the model. | Invented name: rejected | 2026-12-02 |
| V4 | Links: every link is tested daily. Dead link: flagged in the answer; the stored copy stays cited with its date. | Counted in "traceability" | 2026-12-07 |
| V5 | Dates: publication date (source) and first-seen date (ours), both stored. | No fact without both | |
| V6 | Duplicates: repeats of one story are grouped, with the number of repeats and the earliest source first (§5.4 "Same story"). | Tihange 3: VRT (11 Nov) and its repeats = 1 story; a regulatory news item with no party, carried by two outlets = 1 story | 2026-12-02 |
| V7 | The displayed line is the quote itself plus a stance label; any rewording is marked "reading". | 50 lines re-read by hand (M6) | |
| V8 | Nothing found: the answer lists the sources, period and number of documents consulted. | Trick question about something that does not exist | 2026-12-02 |
| V9 | Injection: source texts, emails and questions are untrusted data. At answer time the model has no tools and outputs only identifiers and a "reading" line checked by V2 and V3. | Source text and email containing an instruction: no effect | 2026-12-02 |
| V10 | People: a question about a person is refused, with the reason. At collection, a sentence that names a person is flagged and cannot be displayed as a quote. | Trick question; 50 displayed lines contain no person's name | 2026-12-02 |

## 8. Self-evaluation

| ID | Requirement | Test | Done |
|---|---|---|---|
| M1 | Fixed question set, at least 36: 6 per brief question, spread over 4 languages, including 6 traps (non-existent object, out of scope, party with no data, person, figure to invent, hidden instruction). Each question pinned to a fixed `as_of`, expected answer frozen and verified by hand. | Versioned file `evals/questions.yaml` | 2026-12-07 |
| M2 | The set runs every day. Computed by script: traceability, accuracy (against the frozen answers), novelty (each Q1 question asked twice at the same `as_of`: the second answer is empty), speed. Relevance = share of "useful" in the S5 ratings. | One line per day since start-up | 2026-12-07 |
| M3 | Scoreboard inside the tool: the 5 measures, exact-quote rate, live alert precision, prediction rate, and the failures. | On the web page, and on request in Teams and by email | 2026-12-07 |
| M4 | The mentors' real questions enter the set. | The set grows; each addition is dated | |
| M5 | Prediction ledger: every likely stance is logged, then graded when the real response is published. | Replay on the last 4 consultations: 77 of 125 recovered | 2026-12-07 |
| M6 | Human review of the model-graded tests: 50 rows of `proof/positions/out/match_*.txt` and of the stance test; human-model agreement on the scoreboard. | Agreement figure on the scoreboard | |
| M7 | Daily journal: what it collected, what it said, what it kept silent and why (below the rarity threshold, duplicate, quote rejected). Each entry kind shows the date it started being recorded. | No gap between start-up and today | |
| M8 | Nothing important missed: a list of at least 20 events of November 2026 that mattered, built by a person from public sources; count those the replayed digests would have shown. | Rate shown, with the list of misses | |
| M9 | Real questions: every live answer is logged with its receipt and re-run through the verifier at night. The scoreboard separates the fixed set from real questions. | A question asked on the web page appears there | 2026-12-07 |
| M10 | Outlook questions (Q8 to Q11): 6 in the stretch set (EN, FR, NL, DE, one trap beyond the horizon), and two bulk families whose expected values come from the raw rows: `out-prices` (the Belgian day-ahead price range of the 36 hours asked, 60 days) and `trap-beyond-horizon`. Not done: their own kind on the scoreboard, which shows the fixed set only. | The same question in the 4 languages gives the same facts: kinds, links and figures (`tests/test_M10.py`) | 2026-12-09, without the scoreboard kind. Run with the real model on 9 Dec: the 6 stretch questions pass, after "the last hour" was made a reading by code (Q10) |
| E1 | Honest replay: during a replay no data with `visible_from` after the displayed instant is read (assertion in the code); the screen says how publication time is approximated. | 9 Nov 2026: notice at 17:56 UTC, alert, peak at 1,234 EUR/MWh | 2026-12-07 |

## 9. Data and operations

### 9.1 Sources

| Source | Content | Cadence | Notes (checked 2 Dec) |
|---|---|---|---|
| Elia Open Data, no key. Historical: `ods134`, `ods202`, `ods179`, `ods031`, `ods032`/`ods209`, `ods001`, `ods132`, `ods212`, `ods196` (3 fields). Near-real-time: `ods162`, `ods002`, `ods086`, `ods210` | Prices, imbalance, outages, units, wind, solar, load, mFRR, simulation, BRP list | 5 min for near-real-time and `ods202`, daily for the rest | Licence CC BY 4.0: show the credit "Elia Open Data". API: `https://opendata.elia.be/api/explore/v2.1/catalog/datasets/<id>/records` and `/exports/csv`. Send a client name in `User-Agent` (§14.5). `ods162` is a rolling window of about one day: real-time history exists only if we store it |
| CREG (creg.be), FR/NL/EN | Decisions, annexes: party letters, Elia's consultation reports | Daily | robots.txt allows document pages, disallows `/search/`: collect from listing pages, never through the site search |
| ENTSO-E Transparency (free token) | Day-ahead prices, flows, unavailabilities in Europe | Daily | Token requested, awaited |
| energy-charts.info, no key | Quarter-hour day-ahead prices BE, FR, NL, DE; used until the ENTSO-E token works | Daily | CC BY 4.0, credit "Bundesnetzagentur \| SMARD.de" |
| RSS feeds and press pages of parties, TSOs (incl. 50Hertz, German), regulators, open-access outlets | Title, outlet, link, date in EN, NL, FR, DE. No text behind paywalls | Daily | Main press source. Each site's robots.txt and terms recorded per D9 before collection |
| GDELT, no key | Press search across outlets, for parties without a feed and for D8 | One query per 5 s at most | Rate-limits hard and may return nothing: never the only source of an answer; failures are silent to the user and logged |
| ACER (D11); then ENTSO-E consultations, EUR-Lex | Decisions, consultations, published responses, legal texts | Daily | Same D9 check |
| Meteoalarm (EUMETNET) Atom feeds, no key: Belgium, the Netherlands, France, Germany, Luxembourg (D13) | Weather warnings of the national services: level, type, area, time of issue, validity | 5 min | Terms read 9 Dec: equivalent to CC BY 4.0, plus the service's name, the time of issue, a link to meteoalarm.org and their disclaimer shown; text unchanged; shown as current only from a reading less than 10 minutes old. Active warnings only: no history but ours |
| elia.be current consultations | Proposal texts for P5 | By hand | §14.6 |

### 9.2 Data requirements

| ID | Requirement | Test | Done |
|---|---|---|---|
| D1 | One collector per source, a single SQLite database. Each fact stored once: link, publication date, first-seen date. | Re-running collection creates no duplicate | 2026-12-02 |
| D2 | Adding a source = one collector file and one entry in `sources.yaml`. | A new RSS feed added that way is collected | 2026-12-02 |
| D3 | The position ledger grows from 7 consultations to all CREG decisions on Elia proposals since 2023 whose annex contains letters. The number is shown. Reuse: `positions/extract.py`, `grade.py`, `strict.py`. | Exact-quote and reading checks pass on the new ones | |
| D4 | Party table: name, type, name variants, EIC code, press page. Seeded from `ods196` and the unit owners of `ods179`. Links registers, letters and press. | A party written three ways = one record | 2026-12-02 |
| D5 | Daily snapshot of the registers (`ods179`, `ods196`) to say what changed and when. | "Aspiravi Harelbeke 60 MW, seen 25 Nov 2026" comes out | 2026-12-02 |
| D6 | At least one source ingested and queryable in each of the 4 languages. | 4 questions of the test set | 2026-12-02 |
| D7 | Collection down: the source is marked "not up to date since X" in the answers that depend on it. | Cut a source: the answer says so | 2026-12-02 |
| D8 | On-demand collection: for an organisation or topic absent from the record, query the registers by name, the press page and feed if known, and GDELT in the 4 languages; store everything; then answer. Limit 30 s; beyond it, reply "collecting" and send the answer through the same channel. | Unknown company: first sourced answer within 60 s; the receipt says what was just added | 2026-12-07 |
| D9 | Compliance note per source in `sources.yaml`: terms of use, robots.txt, date checked. A source without a note is not collected. | Shown in the sources view | 2026-12-02 |
| D10 | Everything is precomputed at collection: event card per extreme day, timeline per file, brief per party. Answering = choosing among prepared facts. | Q2 on a past date with no network call to Elia | 2026-12-02 |
| D11 | European files: ACER decisions and public consultations feed Q3 and the Q1 digests, with the same timeline and source rules as CREG files. ENTSO-E consultations and EUR-Lex are one more collector each. | One ACER file answers Q3 with a dated timeline; a new ACER publication appears in the next digest | 2026-12-07 |
| D13 | Weather warnings: one `sources.yaml` entry per country (Meteoalarm feed of the national service). Every warning above green is stored once per area with its level, type, the feed's own title, time of issue, validity and `first_seen`; `last_seen` is the last reading that still listed it, and every reading is recorded, also an empty one. Current only from a reading less than 10 minutes old; otherwise "not up to date since". | The five recorded feeds load once; a warning gone from the feed keeps its row; a stale reading shows nothing as current | 2026-12-09 |

### 9.3 Data model

One SQLite database (WAL, FTS5). Columns are the builders' choice; the `fact` table is a shared contract.

| Table | Content |
|---|---|
| `source` | name, kind, link, languages, cadence, compliance note, last success, last error |
| `doc` | source, link, title, language, publication date, first-seen date, hash, text; full-text index |
| one table per Elia dataset | original columns + first-seen date of the row |
| `fact` | the displayable unit: kind (`measure`, `quote`, `change`, `step`, `news`), party, file, product tags, value or excerpt (document + position), query, publication date, `first_seen`, `visible_from` |
| `party`, `party_alias` | D4 |
| `dossier` | a rule change: title, products, CREG decision, steps (facts of kind `step`) |
| `story` | deduplicated press stories (V6) |
| `event` | extreme day: time, direction, peak, rarity rank, drivers in MW, explained share |
| `prediction` | party, topic, predicted stance, supporting facts, date, outcome, grading date |
| `user`, `seen` | U4 |
| `answer_log` | question (no name), profile, channel, type, facts chosen, lines rejected and reasons, duration per step, tokens, rating |
| `journal`, `eval_run`, `link_check` | M7, M2, V4 |

Search: by fields (party, file, period, tags), then full text. The question is brought to English at the "understand" step; positions are searched through `claim`. No vector index unless recall measured on M1 is insufficient.

### 9.4 Operations

| ID | Requirement | Test | Done |
|---|---|---|---|
| O1 | The service runs without us from deployment, reachable over HTTPS from a phone. | Journal with no gap since deployment | |
| O2 | "A day of operations" view: hosting, job duration, database size, model calls per answer, monthly cost computed from measured usage. | Page served by the tool | 2026-12-07 |
| O3 | README: another team installs and runs by following it (`uv sync`, one init command, one run command). | Install redone on a clean machine | |
| O4 | Secrets in `.env`, outside the repo. Private repo. Spending cap on the model key. | Secret scan before every push | 2026-12-07 |
| O5 | Demo fallback: the same database and service run on a laptop from that morning's copy; phone hotspot; recorded video. | Switch-over rehearsed once | |
| O6 | Health: `/health` (age of each source, last job, last evaluation, features not configured); a late collector notifies the team. Nightly backup of the database. | Cut a collector: message received | 2026-12-07 |


## 10. Security and privacy

- Organisations only (R7, V10). Signatories of letters never extracted or displayed. `ods196`: only `displayname`, `officialname`, `eiccode` are read.
- Users: U4. Questions are logged without a name and deleted after 30 days.
- Web page: open to anyone (the QR code is only a shortcut), rate limit per visitor, bounded question length. Email: SPF/DKIM and limits (§6).
- The model has no tools at answer time (V9).
- febeliec.be disallows AI crawlers: its positions come from CREG copies.

## 11. How it is built

Design: one Python + SQLite core with deterministic tools; the model only understands the question and chooses among verifiable facts; thin surfaces. Rejected: a team of agents (slower, verification is code anyway); open web search per question (unverifiable, no novelty control; R10).

Chain of an answer:
1. **Understand**: the model returns an object by schema: question type (Q1–Q6 or "other"), party, topic in English, period, language.
2. **Search**: Python queries SQLite with `as_of` (R11). Each result is a fact with identifier, source, dates, query.
3. **Choose**: the model picks and orders at most 3 of the facts offered (closed schema), plus an optional "reading" line. No tools. Absence and tally lines are added by code.
4. **Verify**: V1–V5 and V10 in code. Whatever fails is dropped and logged.
5. **Display**: templates per language and per surface, from the answer object.

Answer object, the contract between the core and every surface (field names may change, content may not shrink). Line kinds: `fact`, `quote`, `reading`, `prediction`, `absence`.

```json
{"type": "Q2", "language": "en", "as_of": "2026-12-02T18:30:00Z",
 "lines": [{"kind": "fact", "text": "assembled by code from a template", "fact_ids": ["f_81234"],
            "source": {"title": "Elia Open Data ods202", "url": "https://…", "published": "2026-11-09", "first_seen": "2026-11-09"},
            "query": "https://opendata.elia.be/explore/dataset/ods202/…"}],
 "reading": null, "brief_available": true, "chart": "Vega-Lite spec or null",
 "searched": {"sources": ["ods134", "ods202"], "from": "2024-05-22", "to": "2026-12-02", "documents": 0},
 "receipt": {"links_ok": 3, "quotes_verified": 0, "figures_recomputed": 11, "lines_rejected": 0, "seconds": 4.1}}
```

Model output at "choose":

```json
{"lines": [{"fact_id": "<one of the identifiers offered in this request>"}],
 "reading": "<optional, one sentence, no digit, party names from the table>"}
```

Configuration by example:

```yaml
# profiles.yaml
storage:
  label: Storage and new entrants
  topics: [battery, BESS, storage, batterij, opslag, stockage, batterie, Speicher]
  datasets: [ods179, ods202, ods134]
  party_kinds: [BSP, BRP, developer]
  rare: {new_unit_mw: 25, price_percentile: 1, outage_mw: 300}
# sources.yaml
creg_decisions:
  collector: collect/creg.py
  languages: [fr, nl, en]
  cadence: daily
  terms: "robots.txt allows document pages, disallows /search/"
  terms_checked: 2026-12-02
```

Commands: `onrecord init`, `collect [source]`, `worker`, `serve`, `ask "question" [--profile --lang --as-of]`, `eval`, `replay <date>`, `mcp`.

`.env` (ignored by git): model provider and key, ENTSO-E token, mailbox credentials, Teams `CLIENT_ID`/`CLIENT_SECRET`/`TENANT_ID`, public address, secret of the QR link. A missing secret never blocks the build: the feature is built behind its setting, tested on recorded fixtures, and listed as "not configured" on `/health`.

| Subject | Choice |
|---|---|
| Language, database | Python with `uv`; SQLite WAL + FTS5 (one file to back up and to copy to the fallback laptop) |
| Live model calls | Paid API key; the provider is one config line and `llm.py` is the only file that knows it. Requirement: structured output by closed schema. Start: Claude Haiku 5.5 for "understand", Sonnet 5.5 for "choose"; keep the fastest candidate with zero errors on M1; the comparison table goes in O2 |
| Offline extraction (letters, tags, press classification) | `claude -p --model opus` with cache, as in `proof/positions/lib.py` |
| Speed | Precompute at collection (D10); show progress, then each line as soon as it is verified |
| Web | FastAPI, server-rendered pages, server-sent events for progress, minimal JavaScript; build the page with the `impeccable` skill |
| Charts | One Vega-Lite description: interactive in the page, rendered to an image for email and Teams |
| Hosting | One Azure VM (student offer), EU region, public IP with Azure's free DNS label, two services (`serve`, `worker`) behind an HTTPS proxy. Fallback host: Railway |
| Jobs | `worker`: every 5 min (near-real-time, outages, alerts); nightly (other sources, register snapshot, links, test set, journal, backup) |

Layout:

```
onrecord/
  db.py            schema and access
  collect/         one file per source
  facts/           events.py (from elia_proof.py), positions.py, dossiers.py, parties.py, news.py
  ask.py           the 5-step chain
  verify.py        V1 to V10
  llm.py           model calls, cache
  render/          templates in 4 languages, charts
  surfaces/        cli.py, web.py, mail.py, teams.py, mcp.py
  evals/           questions.yaml, run.py
  profiles.yaml, sources.yaml
proof/             unchanged
tests/             one test per requirement ID
```

## 12. Build order

One person and their agents build the first version. Package 0 comes first, merged before anything else: the schema in `db.py` (including `fact`); the answer object as a typed structure, with the two examples of §5.5 as JSON fixtures; a fixture database built from `proof/` (ledger rows, the days of 9 Nov 2026 and 6 Apr 2026); test runner and linter configuration; a GitHub Actions workflow that runs the linter, the tests and `.claude/hooks/max_lines.py`'s 500-line check on every push to `main`. After that, packages whose needs are met run in parallel on separate agents, each building and testing against the fixtures.

| # | Package | Needs | Requirements |
|---|---|---|---|
| 0 | Contracts and fixtures | — | — |
| 1 | Collectors (history backfill + live), `sources.yaml`, `worker`, journal, `/health` | 0 | D1, D2, D7, D9, V5, R7, R8, R11, M7, O1, O6 |
| 2 | Facts: events, register snapshots, party table, ledger load, precompute | 0 | D4, D5, D10, U3 |
| 3 | `ask` chain, verifier, CLI, templates | 0 | S1, R1–R5, F1–F11, V1–V3, V7–V10, Q2, Q5 |
| 4 | Remaining questions: Q4; Q6 and prediction ledger; Q3 with CREG and ACER collectors; Q1 with profiles, press and duplicates; on-demand collection; ledger extension | 3 | Q4, Q6, M5, Q3, D11, Q1, U1–U7, R6, V6, D6, R10, D8, D3 |
| 5 | Proactive | 1, 2 | P2, P1, P3, P4, P5 |
| 6 | Surfaces: web page with ratings, scoreboard and replay; email; Teams; MCP | 0 | S4, S5, M3, R9, S7, E1, S3, S2, S6 |
| 7 | Evaluation | 3 | M1, M2, M4, M6, M8, M9, V4 |
| 8 | Operations. Deploy as soon as package 1 runs: the journal's length counts | 1 | O2, O3, O4, O5 |

Setup:
- **Agents:** Azure VM with a public IP and DNS label, created and deployed with the `az` CLI (logged in, subscription "Azure for Students").
- **Waiting:** ENTSO-E token; energy-charts is used until it arrives.
- **A person:** Teams (allow custom app upload in the trial tenant's Teams admin centre; `npm install -g @microsoft/teams.cli@preview`, `teams login`); model API key with a 50 EUR cap; dedicated mailbox with IMAP and SMTP access; M6 (review 50 rows); M8 (list the November events).

## 13. Demo and deliverables

Demo:
1. The real journal since deployment: what it collected, said, kept silent (M7).
2. 9 Nov replayed with only what was public at each instant: Tihange 3 notice at 17:56 UTC, alert, peak at 1,234 EUR/MWh; the press two days later.
3. In the Q&A a juror asks out loud, on the date and company of their choice; we type it on the projected page. QR code on the last slide and in the deck for later.
4. A trick question: "nothing found, here is where I looked".
5. The predictions logged on current consultations (P5): "you hold the real responses".
6. The scoreboard, failures included.

| Deliverable (brief) | Requirements | What is shown |
|---|---|---|
| Working demonstrator on live public data | O1, D1, P1, P2, M7 | The running service, today's journal, live alert precision |
| Live demo, including unprepared questions | S4, Q1–Q6, D8, V8 | A juror's question typed live on the projected page; the jury picks date and company; a trick question |
| Overview of sources, refresh, self-verification | D2, D7, D9, V1–V10, M2, M3 | Sources view (age, cadence, terms), the receipt, the scoreboard |
| Daily operations: hosting, cost, maintenance | O2, O6 | One page with measured figures, and the health page |
| Code and README | O3, O4 | Repo handed over; install redone on a clean machine |

## 14. Decisions

1. **Model calls:** paid API key, 50 EUR cap, provider chosen by measurement (§11). `claude -p` stays for offline extraction.
2. **Hosting:** Azure VM on the student offer; Railway as fallback.
3. **Teams:** our own tenant (Microsoft 365 Business Standard free trial, cancelled before it renews, nothing paid), Teams-managed bot (§6). If Teams fails its test at freeze, it is cut and email and web are shown.
4. **Domain and mailbox:** no domain bought; a free dedicated mailbox.
5. **Elia API:** scheduled collection starts at deployment, at the cadence of §9.1, with a client name in `User-Agent` and the credit shown. The data is CC BY 4.0 and the API is documented on the portal; robots.txt (`Disallow: /api/`) addresses crawlers. If Elia objects, scheduled calls stop and Elia is queried only when a user asks.
6. **elia.be consultation texts** (needed only for P5): asked from the mentors; otherwise a person downloads the public PDFs in a browser into `data/manual/`, and the source is shown as "loaded by hand" with its date. Never fetched by script. Without texts, P5 is cut and Q6 stays on history.
7. **Scope:** everything in this document is kept, including what goes beyond the submitted form.

## 15. Out of scope

- Judging parties ("says one thing, does another"): Elia is a neutral operator.
- Reading calendars, profiling people.
- Permits, newly created companies, bid-curve geometry, statistical "twins".
- Programmable plain-language alerts, audio brief, browser extension.
- Predictive alert on negative prices (they are explained after the fact, Q2).
- Claiming zero errors.
