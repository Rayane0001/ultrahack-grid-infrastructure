# On Record — Elia hackathon, Challenge 1 (Market Intelligence)

Private repo: the Elia files in `materials/` are Restricted Distribution. Never make it public.

- `AGENTS.md`: rules for everyone changing this repo.
- `context.md`: the event, its agenda and prize, what is still unknown.
- `HANDOFF.md`: state, measured results, code map.
- `docs/spec.md`: the specifications to build from.
- `docs/c1-brief.md`: the challenge brief. `docs/elia-context.md`: domain glossary. `docs/open-data-sources.md`: public data sources. `docs/competitors-c1.md`: competing entries.
- `brainstorm/submission-draft.md`, `brainstorm/on-record.pdf`: what was submitted.
- `proof/`: scripts that reproduce the measured results.
- `docs/pitch-notes.md`: pitch preparation, for the team.
- `CREDITS.md`: external assets and libraries, with their licences.
- `.agents/skills/`: shared agent skills (research, adversarial review, idea work).

## Run

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/) and `pdftotext` (poppler-utils).

```
uv sync --all-groups
uv run pytest -q                 # offline, under a minute
cp .env.example .env             # fill ONRECORD_LLM and its key; QR_SECRET for the web page
uv run onrecord init             # data/onrecord.db: every source backfilled, ledger loaded, facts precomputed
uv run onrecord serve            # http://localhost:8000/?k=<QR_SECRET>
uv run onrecord worker           # keeps collecting; alerts, digests, nightly evaluation and backup
uv run onrecord ask "Why was the imbalance price so high on 9 November 2026?"
```

`init` reads CREG and ACER decisions with the model: copy `data/extract/` from a running install to skip that (cached
extractions are reused). `onrecord collect <source>` reruns one source; `onrecord eval` runs the question set
(`onrecord eval --dev [q5 x-trap ...]` is the fast loop while changing the bot: see below);
`onrecord replay 2026-11-09` prints a day as it was public. MCP clients: command `uv run --directory <repo> onrecord mcp`
(stdio; tools `ask`, `party_brief`, `event`, `positions`, `file_status`).

### In a container (Docker or Podman)

```
cp .env.example .env && mkdir -p data    # .env filled as above
docker compose build
docker run --rm --network none onrecord pytest -q --ignore tests/test_O4.py   # test_O4 scans the git repository
docker compose run --rm web onrecord init                                    # once: fills ./data
docker compose up -d                     # web page on http://127.0.0.1:8000/?k=<QR_SECRET>, and the worker
```

The image holds the code and the locked dependencies; `.env`, `data/` and `materials/` stay on the host. Checked on
8 Dec with Podman: image built from a clean base, 152 tests passed with no network, the web page served an empty
database. `init`, the worker and the Teams bot were not run in a container. The VM does not use this image: it runs
the same commands under systemd (`deploy/`).

## Fast loop: did my change make the answers better?

```
uv run onrecord eval --dev            # 100 fixed questions + the stretch set (onrecord/evals/stretch.yaml)
uv run onrecord eval --dev q5 x-trap  # only the ids starting with these; prints each failing answer
```

It prints what is wrong, then `FIXED:` and `BROKEN:` against the previous dev run, then the score. Model answers are
kept in `data/llm_cache/` by prompt and model, so a run costs model calls only for the prompts your change altered:
about 5 s when nothing reaches the model, about 6 s more per question that does (free quota, shared with the VM).
Nothing goes to the scoreboard. A jury-style question the bot gets wrong goes into `stretch.yaml` first.

```
ONRECORD_LLM=nvidia uv run onrecord eval --bench   # every written question: fixed, stretch, hand-written (hand.yaml)
```

The benchmark: one table by kind of question (price events, files, trust, pushback, bait, vague...), dev beside
holdout, with answer time and length, and the movement since the last full run (`data/eval_history.jsonl`).
`hand.yaml` is human-written, each expected value read in the raw rows (`read:`); half of it is a holdout chosen by a
hash of the id: fix on dev failures only, never read the holdout's (`--holdout` prints its score alone).

At scale, with the expected values read from the source tables, never from the line under test
(`onrecord/evals/bulk.py`); every answer also passes a line audit: each cited fact exists and was public at `as_of`,
its link is its fact's source, its quote is word for word in its document, no person is named:

```
uv run onrecord eval --bulk                  # ~2,100 cases from the record, no model, ~40 s
uv run onrecord eval --bulk q2 trap          # only these families
uv run onrecord eval --bulk --all-langs      # every case in EN, FR, NL, DE: ~8,500 cases, ~2 min
uv run onrecord eval --bulk --model 6        # plus 6 cases per family asked as plain text through the model
uv run onrecord eval --bulk --online 25      # plus 25 links per kind opened on the live Elia API, figures compared
ONRECORD_DB=data/prod.db uv run onrecord eval --bulk   # the same on a copy of the production database
uv run onrecord eval --audit data/prod.db    # every real answer logged in production, audited line by line
```

Each family prints its rate and the 95% lower bound (Wilson) of what its cases prove; failures with their answers go
to `data/eval_bulk.failures.json`. Without `--model`, the question type and its fields are given, so these runs
measure search, wording and verification; only `--model` measures the understanding step. A production copy:
`ssh onrecord@<host> 'sqlite3 app/data/onrecord.db ".backup /tmp/a.db"'`, then `scp` it to `data/prod.db`.

## Add a source, a market, a topic (O8)

Each is one edit of one file, pinned by a test in `tests/test_O8.py`.
- **A source:** one entry in `onrecord/sources.yaml` with an existing collector (`rss`, `elia`, `gdelt`...), its
  `terms` and `terms_checked` (without them it is never collected). The worker collects it at its `cadence`
  (`test_a_source_is_one_entry`). A source we decide not to collect: `collected: false`, `why` and `reason`; `/sources`
  lists it (D17).
- **A market:** one line under `zones` of the `energycharts` entry in `onrecord/sources.yaml`: code, bidding zone, its
  name in EN, FR, NL, DE. Its day-ahead prices are collected and shown in the day view with their lowest and highest
  (`test_a_market_is_one_line`). Questions that name the country find it by the words in `onrecord/glossary.yaml`,
  `markets`.
- **A topic:** one word in a profile's `topics` in `onrecord/profiles.yaml` (any of the 4 languages; a word start
  matches, `flexibilit` finds flexibility and flexibilité). Facts collected from then on carry the profile's tag
  (`test_a_topic_is_one_word`); facts already stored keep theirs.

## Deployment

- Live: https://onrecord-c1.polandcentral.cloudapp.azure.com, health at `/health`.
- One Azure VM (Azure for Students, spending limit on: credit only, never a card charge; 100 USD credit, 1.69 USD used by 9 Dec, about 1 USD a day), resource group `onrecord-rg`, Poland Central, Standard_B2als_v2.
- `scripts/deploy.sh` pushes the code and restarts the web page and the worker; `scripts/deploy.sh --data` also copies this laptop's database (first time only).
- Tomorrow's risky hours (P9) need `data/risky_hours.pkl`, trained where the Elia cache is: `uv run python -c "from onrecord.facts import risky_hours; risky_hours.train('data/elia_cache', 'data/prod.db')"`, then `scp data/risky_hours.pkl onrecord@<host>:app/data/`. Without it the journal says "risky hours failed" every cycle.
- **Fallback (O5), the morning of the pitch:** `scp onrecord@onrecord-c1.polandcentral.cloudapp.azure.com:app/data/backup/onrecord-$(date -u +%F).db data/onrecord.db`
  (the 02:00 backup), then `uv run onrecord serve --host 0.0.0.0` on the laptop, phones on the laptop's hotspot at
  `http://<laptop IP>:8000/?k=<QR_SECRET>`. Rehearsed 8 Dec: the 135 MB backup downloads in under 2 minutes, a
  question is answered from a phone-sized browser on the laptop's network; not yet tried from a real phone on the
  hotspot.
- **After the pitch, delete everything:** `az group delete -n onrecord-rg --yes`. Shutting the VM down from inside keeps the compute billed; "deallocate" stops compute but the disk and public IP still bill; only deleting the group stops all of it. Check with `az resource list -g onrecord-rg` (it must fail: group not found).

## What does not work (freeze pass, 10 Dec 2026 00:00; a later push reopens it)

Shown as such in the product (scoreboard "What failed") or listed here; never demoed as working.
- **Three lines on one phone screen (R12):** at 360 × 740 px a price-event answer runs slightly past one screen and a
  who-supports answer takes about 1.5 screens (three whole quotes; a quote is never cut). The answer scrolls into view
  when it arrives; screenshots of the six example questions, 9 Dec.
- **Model quota:** the free NVIDIA endpoint answers 429 above a few dozen calls a minute. An answer retries for 14 s,
  then says "ask again in a minute"; the 7 Dec run of the question set on the VM, sharing the key with other runs,
  lost 13 of 42 questions to it. A paid key (People, not code) removes this; until then, avoid running the question set while the jury asks. The laptop's `.env` holds
  the same key: on 8 Dec an `eval --dev` run on the laptop blocked the VM's answers for over 10 minutes.
- **Teams (S2):** works only inside our Microsoft 365 trial tenant (Teams → Apps → Built for your org → On Record);
  the jury's phones use the web page. Seen in the Teams client on 9 Dec (teams-for-linux, our chat, driven by script
  with screenshots, no person at the keyboard): the 9 November answer as a card with its inline chart, links and
  receipt; a thumb up opens Teams' own "What did you like?" box and the rating is stored; "digest daily" then pushes
  the first digest at once; "digest now" answers "nothing new since". Not seen: the running-step lines (the answer
  came in 1.5 s), the follow-up buttons and the Q7 chart (not deployed yet). If Teams refuses the stream, the answer
  still arrives and the journal says "teams status lines failed" (none since 8 Dec).
- **Tester pass, 10 Dec (three outside testers on the deployed service):** fixed and tested offline, not yet seen on
  the deployed service: the formula answer quotes Elia's own go-live sentences from the ods212 dataset page (no go-live
  in 2026, aim end Q3 / begin Q4 2027), shown once `onrecord collect ods212` has run after the deploy; the company
  brief's market-event line links ods134 beside the notice and says when Elia flags the price; an outage link opens
  the notice as Elia serves it now, its latest version (the API returned no row for version 1 of an updated notice,
  checked on 3 notices; the line itself still states the first notice); CRM auction results
  are said as not collected; the spike risk is a level from zero to one hundred, its live record said to be short and
  graded by our own code. Not done: "what changed in (B)3035" (the changes CREG's page lists are not extracted into
  the step). Teams buttons now send `messageBack` (the chat shows the button's words, not "@On Record yes"): not seen
  in the Teams client; picking the team in the @ list goes away with app 1.2.0.
- **CREG from the VM:** creg.be's firewall answers 403 to the VM for a paged decision listing (`&page=N`), since 7 Dec.
  The VM reads the first page without a page number (200) and a daily run needs no other; a full backfill runs on the
  laptop. If the first page is refused too, `/sources` shows `creg` late and the journal says why.
- **Predictions on open consultations (P5):** blocked on the consultation texts.
- **Press history (D16, Q12), 9 Dec:** GDELT answered 429 to this laptop and to the VM, and `{}` (no article) for the
  week of 9 November from Belgian outlets. The backfill (`gdelt_history`, 12 weeks an hour) starts on the VM after the
  next deploy and resumes where GDELT stops it; until it finds the Tihange 3 press, the 9 November answer has no press
  line (the laptop record holds no press item from 9 to 11 November). Its test uses an article list written in GDELT's
  format, not a recording.
- **EU "Have your say" (D14):** not collected: the Commission licenses only content it owns, the feedback is its
  submitters', and the portal offers scripts no documented access. Listed on `/sources`.
- **ACER responses (D15):** PDFs only: DOCX amendments (network code on demand response) and spreadsheets of survey
  answers are not read. Stances of these quotes are model labels, not checked by a person.
- **Predictions on ACER's open consultation (P8):** the method's rate (77 of 125, model-graded) was measured on Elia
  consultations, never on ACER's; graded only once ACER publishes the responses, after 17 December.
- **Guessing the points a party will raise:** 12 of 64, no better than without history. Not offered.
- **Model-graded figures:** stance replay 77 of 125 and the reading test are graded by a model; the human check (M6)
  is not done. Stances of letters added from other CREG annexes (D3) are model labels; their reading check is not run.
- **Same question, same answer:** for Q2 to Q6 the model picks 3 of the candidate lines, so a re-run can pick others
  (3 of 4 identical on 7 Dec, M9). Q1, Q3 and Q5 keep a fixed order.
- **Spike alerts:** no live alert graded yet, so live precision is not measured; the replay does not replay spike risk.
- **On-demand collection (D8):** organisations only, one press query (GDELT often refuses or finds nothing), no
  "collecting, answer later" reply beyond 30 s.
- **Tomorrow's risky hours (P9):** live since 9 Dec 22:37 (first forecast: no hour of 10 Dec at alert level); no
  flagged hour graded yet, so its live rate is not measured. The backtest first written (54% of 409) did not reproduce
  on the laptop's cache; the rerun, 51% of 407 against 35%, is the one shown.
- **Jury pass, 10 Dec, left open:** "what it means for you" names the profiles a file touches, never units (nothing
  links a file to units); a company brief has no BSP status (no BSP register is collected); the elia.be consultation
  link given for an overdue step was never opened by script (rule), so a person must open it once; ENTSO-E news is not
  collected (its terms allow personal, non-commercial use only); a question naming a month for CREG decisions ("in
  October") is read over the whole record, the newest decision leads.
- **Not done by a person yet** (`docs/people-checklist.md`): expert ratings (M12), 5-second test (M13), 50 stances
  (M6, also V7), clean-machine install (O3); fallback from a real phone on the hotspot (O5), mentors' questions (M4),
  list of November events (M8), Teams asked from a phone (S2).

## Tasks

Pick an unchecked task: put your name after it, commit, push. Check it when its tests pass on `main`. IDs refer to `docs/spec.md`.

### Done
- [x] Core: schema, answer object, config, CI (lint + tests on every push)
- [x] Verifier: quotes, figures, names, people, dates (V1–V3, V5, V10); injection-safe model calls (V9)
- [x] Answer chain: understand, search, choose, verify; brief on "yes"; follow-ups; not covered (F1, F2, F7, F9, F11, V8)
- [x] Rendering: text, Markdown, HTML, note with sources, chart, 4 languages (F3, F5, F6, F8, F10, R5)
- [x] Collectors: Elia Open Data with history visibility (D1, R11), CREG decisions, energy-charts day-ahead, press RSS + GDELT (D6, V6); source registry with compliance notes and staleness (D2, D7, D9)
- [x] Data: party table (D4), 334 verified quotes from the ledger, register changes (D5), precomputed market events (D10)
- [x] Q1 with profiles: new since last update, rarity, why for you, profile command (Q1, U1–U7)
- [x] Q2 market events: drivers, precedents, neighbour prices, chart (Q2)
- [x] Command line (S1) and mobile web page: ask with live progress, ratings, note, sources, journal, /health (S4, S5, O6)

### To build
- [x] Q3 regulatory file status, timeline, next step, units touched (Q3) — needs ACER for EU files — Claude
- [x] Q4 company brief: registers, press, quotes, assets, absence lines; sources that disagree (Q4, F4) — design in `advancement_specs.md` — Claude
- [x] Q5 who supports / opposes, with the code-made tally (Q5) — Claude
- [x] Q6 likely reaction with the past quotes behind it and the measured rate; prediction ledger (Q6, M5) — Claude
- [x] ACER decisions and consultations collector (D11) — Claude
- [ ] Ledger extension to all CREG decisions on Elia proposals since 2023 (D3) — Claude (collector done; run finished 7 Dec: 88 decisions read, 153 quotes kept; reading check `strict.py` on the new letters not run)
- [x] On-demand collection for a missing company (D8; a missing topic is not collected) — Claude
- [x] Worker: scheduled collection, then parties/events/registers precompute; daily link check (O6, V4) — Claude
- [x] Alerts: spike model on near-real-time data, outage notice of 300 MW or more (P1, P2) — Claude
- [x] Digest per profile, and rule-change flags (P3, P4) — after the worker and a surface — Claude
- [ ] Predictions on current consultations (P5) — blocked: needs the consultation texts in `data/manual/` (spec §14) — Claude
- [x] Email surface: mailbox in, replies and digests out (S3) — needs the mailbox — Claude
- [x] Teams bot (S2) — Claude
- [x] Teams: `digest now` (P3); chart on the Q7 outlook and spike alerts pushed as that answer (Q7, P1); follow-up buttons (F11, F12, Q7) — Claude. The "today" line of the 07:00 digest is P7 (Mirac), not built twice
- [x] MCP server (S6) — Claude
- [x] Replay page with honest visibility (S7, E1) — Claude
- [x] Evaluation: question set of 42, nightly run, scoreboard page, real questions re-run (M1–M3, M9) — Claude. Mentors' questions (M4) are added to `onrecord/evals/questions.yaml` when we have them
- [x] Operations: deploy on the Azure VM over HTTPS (O1), cost view (O2), README install path (O3), secret scan (O4), laptop fallback written (O5) — Claude. Still to do by a person: install on a clean machine (O3), rehearse the switch-over (O5)
- [x] Write the date in the spec's "Done" column for every requirement whose test passes — Claude
- [x] README section "what does not work" — Claude
- [x] Press history and press beside market events (D16, Q12); positions from the EU portal and ACER (D14, D15); dated predictions on an open consultation (P8) — b-content. D14 not collected (terms); after deploy, copy `data/extract/` to the VM before `onrecord collect acer_responses`, so the 59 cached extractions are reused and the NVIDIA quota is not spent
- [ ] Outlook, what is happening now and in the next hours, each view an answer of the ask box first: weather warnings collector (D13), critical situations now (Q8), day-ahead-horizon backtests (P6), next 24–36 h (Q9), last hour (Q10), daily outlook in the digest (P7), its evals (M10), `/ahead` page (S8), news with precedents (Q11) — Claude (Mirac). Done: D13 (9 Dec; the five feeds are collected every 5 minutes); Q8 (9 Dec; "is anything critical right now?" answers in three lines at most, the rest in the brief: warnings at the profile's level with the service's own title, forced outages of 300 MW or more still running with P2's rate, the spike risk as a PREDICTION line with the age of its inputs; a feed read more than 10 minutes ago or a score older than its 90 minutes shows nothing as current. `eval --dev` with the real model, 9 Dec: the 6 outlook and 3 forecast questions pass, after two readings were moved to code: "the last hour" (the model placed it an hour early, as a forecast) and the weather asked for itself (the frozen trap came back as tomorrow's prices). The whole dev set on this laptop: 42 wrong of 214 before these fixes; 0 wrong of 214 (4 honest 'not found') on 9 Dec at 22:00 with the free NVIDIA model, after the Q1, Q3, Q5, Q7 and routing fixes of that evening; in the 20 readings looked at outside the consultation files, none is a forecast or a recent period; the others were not looked at one by one. Not deployed: the VM refuses this laptop's ssh key); Q9 (9 Dec; a forecast asked over 12 hours or more, up to 36, is the day view: the Belgian day-ahead prices already published, Elia's forecasts of load, wind and solar, then the neighbours' prices in the brief; a period beyond 36 hours gets the line that says nothing is predicted beyond what is published. The spike risk per hour of tomorrow is not shown: its backtest is P6); Q10 (9 Dec; the worker writes an hourly report per profile and language, Q1 over the time since the previous report plus the warnings first read since, each item new once; an empty hour says "nothing new since" with what was checked; never pushed); P7 (9 Dec; a digest that is sent carries the three lines of the day's outlook under what is new; a morning with nothing new still sends nothing); S8 (9 Dec; `/outlook`, linked from the home page: critical now, next 36 hours, last hour, three lines each then "More"; the hourly report is now written in English only, so that 5 answers an hour reach the journal and not 20. Not done: its timing on the VM, which waits for a deploy); M10 (9 Dec; 6 outlook questions in the stretch set, two bulk families read from the raw rows, `out-prices` 60 of 60 and `trap-beyond-horizon` 8 of 8, bulk 0 wrong of 2,057; the same view in the 4 languages gives the same kinds, links and figures. Not done: the stretch questions with a model, and their own kind on the scoreboard); P6 (9 Dec; `proof/outlook_backtest.py`, table in `HANDOFF.md`: the day-ahead price before the auction loses to "same hour today" (42.5 against 32.7 EUR/MWh) and the spike risk per hour of tomorrow loses without day-ahead prices (34% against 35%), both under the scoreboard's "What failed"; with day-ahead prices it wins (54% of 409 alerts right against 35% for "same hour yesterday"). Not done: that winner is not computed by the product, so no line shows it; weather not tested, no source with usable terms); Q11 not built (9 Dec): its own rule needs 10 past press stories of a kind and the laptop record holds 3 press stories in all, so every answer would be "too few precedents"; it is first in the cut order

- [x] Answers: how the question was read, asking back, source age; plain first sentence; meeting card and CSV (F14, F15, V11, R12, F16, F17) — a-answers. Dev set, the 47 questions with cue words (claude-cli, 9 Dec): 0 wrong before and after, ask-back fired 0 times. Bulk with the plain-first-sentence rule: 0 wrong of 2,160
- [x] Proof on screen: left out, next step, recall, expert ratings, 5-second test, privacy, journal, one-edit additions (U8, Q1, M11, M12, M13, D17, V12, O7, O8) — c-proof. Measured 9 Dec: M11 24 of 24 over 30 days on the laptop record (98 of 98 over 120 days; 6 decisions touch no profile, among them CREG B3313 on flexibility needs); V12 on the production copy 141 answers, 0 name a person, 0 quotes off, 0 dead links. Waiting on people (docs/people-checklist.md): expert ratings (M12), 5-second test (M13), 50 stances (M6, sheet in data/manual/m6.csv); all need a deploy first
- [x] Tomorrow's risky hours: the P6 winner computed live, shown in the day view, graded (P9) — Claude

### Data runs (real database)
- [x] `ONRECORD_LLM=claude-cli onrecord collect creg` again (stopped at the usage limit; 38 extractions cached) — Claude
- [x] `onrecord collect energycharts` again (server disconnected) — Claude
- [x] `ONRECORD_LLM=claude-cli onrecord collect gdelt` again (rate-limited) — Claude

### Jury pass, 10 Dec (four role-play reviews merged; each fix starts as a failing case in `stretch.yaml` or bulk)
- [x] **W1 Q2 price events** (`facts/events.py`, `questions/q2.py`) — Claude. Every extreme episode of a day is kept (not
  one per day); "morning / evening / night / at 19:30" picks the matching one in Belgian time ("Tuesday evening" got
  11:00, not 1,000 EUR/MWh at 19:30). "Happened before?" always answered on price too: quarter-hours at or above this
  price since 2024, last 3 dates. Says when a price is the highest in the record (14,400 EUR/MWh, 7 Dec). Elia's
  quality flags in plain words ("Elia marks this value as possibly wrong"); a flagged value is left out of averages,
  and the answer says so. "Belgian time" on every time.
- [x] **W2 Q5, Q6, analysis** (`q5.py`, `q6.py`, `analysis.py`) — Claude. A file is found by name or code whatever its
  date ("T&C BSP mFRR": B2755, B3035; "new imbalance price formula"; ACER `PC_2024_E_07`, `PC_2026_E_10`); a weak
  match says "closest file found". "No response" lists only parties that answer that authority's consultations
  (not 36 ACER respondents for a CREG file); one line per party, duplicates merged, a mixed party shown with its
  counts. Quotes on the topic asked only: an off-topic quote is dropped and counted under lines rejected (analysis
  claimed FEBEG, BOP, Centrica objected to the imbalance formula with quotes from other files). Q6 and the analysis
  share one quote selection; both baselines shown (62% with history, 55% without, 38% same as usual). A trend in the
  analysis only from a line written by code. No position: the files the party could have answered, with their count.
- [x] **W3 Q1 and news** (`q1.py`, `facts/news.py`) — Claude. Deadlines, file steps and news rank before bid-driven
  spikes, merged into one line; the week's biggest event always shows (marked "already shown" if seen); profiles get
  different answers (reserves and storage got the same three price lines); an empty section says "nothing new in X
  (checked …)"; the full brief never starts with "Nothing new"; one story is one line (La Libre twice); "what did the
  press say about Elia" goes to the press items. More news: RSS feeds of ENTSO-E, ACER, CREG where their terms allow.
- [x] **W4 Q3, Q4** (`q3.py`, `q4.py`, `facts/dossiers.py`) — Claude. A "Projet de décision" is a draft, its next step
  the final decision (B3313 was called a decision). "What it means for you", written by code and marked as our
  reading: units affected, profiles touched, Elia's simulation, or "no impact assessment published". A past next-step
  date says "overdue since …" and links the elia.be page for the reader (never fetched). "Recent decisions": the last
  3 to 5, dated, with an English label. Company brief in the brief's order: the asset that matters for the reader's
  product (no 3 MW wind unit), the company's units in recent market events (Engie brief missed Tihange 3, 9 Nov),
  BSP/BRP status, press, dated positions, what was not found.
- [x] **W5 Understanding and polish** (`ask.py`, `questions/route.py`, `counts.py`, `llm.py`, `render/`) — Claude. A
  false premise is said first with the real figure ("negative prices last weekend": the low was 173.7 EUR/MWh); a
  negative-price question lists negative prices only, with how often per year. Counts and period comparisons by code
  ("above 1,000 EUR/MWh in 2026 vs 2025"); BE vs FR day-ahead and averages from stored prices. Both parts of a
  question answered, or the part left out named. A company carries over only to a short follow-up. "This proposal"
  with no file asks back with the 3 latest files for the reader's product. Data we do not collect says so and where
  we looked, never other data. "Are you sure?" keeps the minus sign; "not up to date since" shows date and time;
  no English labels in FR, NL, DE answers; code writes outage counts.
- [x] **W6 Elia Open Data for reserves** (`collect/elia.py`, `sources.yaml`) — Claude. aFRR/mFRR capacity bids and
  awarded prices (`ods206`, `ods207`, after checking they hold no personal field), balancing energy prices, Belgium's
  net position; each its `sources.yaml` entry (CC BY 4.0, same terms) and answered by "aFRR capacity prices" instead
  of "not covered".
- [x] **Testers, 10 Dec, points 5, 7, 8, 9** — Claude (Mirac). 5: a forced outage asked for hours of a day ("on
  9 November between 19:00 and 20:30") is routed by its words and lists the forced outages running then (`counts.py`).
  7: a follow-up never gets the previous card again: the model picks among every line found, or the answer says
  nothing in the record answers it; a detail asked of a file keeps the file (`ask.py`). Left: a follow-up the model
  reads as a new question ("what concretely changed?" went to the week's news on NVIDIA). 8: alpha, MIP and MDP are
  collected (`ods134`; the next collection reads the history once to fill the stored rows) and answered with the
  activated aFRR and mFRR volumes of `ods132` (`questions/balancing.py`). 9: a precedent shows the price of its own
  quarter-hour.
- [ ] **Testers, 10 Dec, point 6: CREG B3034** — the collector skipped it because its title does not write "Elia";
  fixed (`collect/creg.py`). Still to do where the full record is (not Mirac's laptop: 20 CREG files, `creg` never
  finished there): `onrecord collect creg`, then copy `data/extract/` to the VM.
- Not before the freeze (each needs a terms read and a collector): EUR-Lex/Cellar, regelleistung.net, neighbouring
  TSOs' feeds, companies' press pages, annual reports, ACER DOCX and spreadsheet responses, federation membership
  ("via FEBEG"), the marginal price breakdown inside a spike's own card (alpha, MIP and MDP are answered when asked
  for: `questions/balancing.py`). Already built, not redone: press beside an event
  (Q12), sources that disagree (F4).
- Refused: elia.be or febeliec.be by script, EU "Have your say", LinkedIn or X, paywalled press, open web search
  without a terms check, anything about a person, guessing the points a party will raise (12 of 64).
- The jury's Q&A runs on the paid Gemini key; NVIDIA NIM is for tests only. People: the list under "People, not code".

### People, not code
- [x] Teams: tenant (M365 Business Standard trial), admin toggle, `teams login`
- [ ] Model API key with a 50 EUR cap, in `.env`
- [x] Free mailbox for S3, credentials in `.env`
- [ ] ENTSO-E: token in `.env` and working (8 Dec: same day-ahead values as energy-charts, and a public page per day to link). Not collected yet: its terms page (transparencyplatform.zendesk.com/hc/en-us/articles/40921911218961) refuses scripts, so a person must read the re-use terms first
- [ ] Human review of 50 model-graded rows (M6)
- [ ] List of 20+ November 2026 events that mattered (M8), built from public sources, not from our record: `onrecord/evals/november.yaml`, one line each, `- {date: 2026-11-09, what: "...", source: "<url>", match: ["<a unit, decision or party name that a line about it would hold>"]}`; then `uv run onrecord eval --recall` writes "X of N found" and the misses to the scoreboard
- [ ] elia.be consultation texts from the mentors, or downloaded by hand into `data/manual/`
