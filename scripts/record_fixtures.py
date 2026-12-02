"""Record the Elia slices the offline tests run on: uv run python scripts/record_fixtures.py"""
import csv
import gzip
import json
from datetime import date
from pathlib import Path

import httpx

from onrecord.collect import energycharts
from onrecord.collect.elia import DATASETS, UA, columns, fetch

OUT = Path(__file__).parent.parent / "tests/fixtures/elia"
DAYS = ["2026-11-09", "2026-11-10", "2026-04-06", "2026-08-15"]  # Tihange 3, -15,000 EUR/MWh, spike without shortfall


def days(col):
    return " or ".join(f'({col}>="{d}T00:00:00Z" and {col}<"{d}T23:59:59Z")' for d in DAYS)


SLICES = {  # dataset: where clause of the recorded slice
    "ods134": 'datetime>="2024-05-22T00:00:00Z"',  # full history: thresholds, ranks and precedents need it
    "ods202": f'({days("startdatetime")}) or (type="Forced" and technicalpmax - availablepowerduringoutage >= 300)',
    "ods179": 'date>="2026-10-01" or fueltypepublication="Energy Storage"',
    "ods196": None,
    "ods212": None,
    **{ds: days("datetime") for ds in ("ods031", "ods032", "ods209", "ods001", "ods132")},
}

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for ds, where in SLICES.items():
        rows = fetch(ds, where)
        with gzip.open(OUT / f"{ds}.csv.gz", "wt", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, columns(ds), delimiter=";", extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        print(ds, len(rows))
    assert set(SLICES) <= set(DATASETS)
    with httpx.Client(headers=UA, timeout=120) as c:
        da = [r for d in DAYS for z in energycharts.ZONES
              for r in energycharts.fetch(z, date.fromisoformat(d), date.fromisoformat(d), c)]
    with gzip.open(OUT.parent / "dayahead.json.gz", "wt") as f:
        json.dump(da, f)
    print("dayahead", len(da))
