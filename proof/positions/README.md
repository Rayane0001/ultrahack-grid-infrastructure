# Position ledger: measured on 29 Nov 2026

Source: annexes of CREG decisions on Elia proposals (public, creg.be): 7 consultations, 21 response letters, Elia's 7 consultation reports. `txt/` holds the `pdftotext -layout` output.
Each step runs headless Claude sessions (`claude -p --model opus`, no tools) and caches every answer in `out/`. Delete a file in `out/` to rerun it.

| Step | Command | Result (logs in `out/*.log`) |
|---|---|---|
| Extract positions from the letters only | `python3 extract.py` | 340 positions, 334 quotes found word for word in the letter, 6 flagged (all in one letter) |
| Reading test: key built from Elia's report alone, then matched without the report | `python3 strict.py` | 150 of 157 points in Elia's reports found (96%); the 7 misses are thanks, a typo remark and two substantive points |
| Same test, one session sees report and extraction together | `python3 grade.py` | 327 of 336 (97%) |
| Stance per topic for the 4 latest consultations | `python3 stance.py` | 77 of 125 right with the party's history (62%), 69 without (55%), 47 for "most frequent past stance" (38%) |
| Guess which 8 points a party will raise, from the explanatory note | `python3 predict.py`, `python3 prec.py` | came true: 12 of 64 with history (19%), 11 of 64 without (17%). Honest result: this does not work yet |

Limits: stance labels and all matching were done by a model, not checked by a person. Topic wording in the stance test comes from the letter itself. Small sample: 7 parties, 2 of them in every consultation.
`ledger.json`: the 340 positions (decision, consultation, party, topic, stance, claim, quote, quote_verbatim).
