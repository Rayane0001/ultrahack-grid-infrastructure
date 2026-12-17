# On Record — operations, evaluation and build log

The organisers' files (brief, onboarding, pitching training) were Restricted Distribution and are not in this repository.

- `docs/spec.md`, `docs/spec-freeze.md`: the requirements, one test file per ID in `tests/`.
- `docs/elia-context.md`: domain glossary. `docs/open-data-sources.md`: public data sources.
- `docs/pitch-numbers.md`: every figure of the pitch, with where to open it.
- `brainstorm/submission-draft.md`, `brainstorm/on-record.pdf`: what was submitted.
- `proof/`: scripts that reproduce the measured results.
- `CREDITS.md`: external assets and libraries, with their licences.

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

The Azure deployment was deleted on 17 December 2026, after the event; the notes below are how it ran.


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
- **Not done by a person yet**: expert ratings (M12), 5-second test (M13), 50 stances
  (M6, also V7), clean-machine install (O3); fallback from a real phone on the hotspot (O5), mentors' questions (M4),
  list of November events (M8), Teams asked from a phone (S2).
