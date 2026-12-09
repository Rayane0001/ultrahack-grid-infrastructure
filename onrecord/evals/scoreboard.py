"""Scoreboard (M3, M9, P1, P2, M5) and a day of operations (O2): every figure read from the database or a measured
constant with its source, nothing typed by hand on the page."""
import json
import os
import pickle
import statistics

from onrecord import db as dbm
from onrecord.evals import audit
from onrecord.facts import alerts, open_consultation, predictions, risky_hours
from onrecord.facts.positions import PROOF
from onrecord.render import eur, when
from onrecord.surfaces.digest import alert_text

# Azure Retail Prices API (prices.azure.com), Poland Central, pay-as-you-go, read 7 Dec 2026
HOSTING = {"vm": "Standard_B2als_v2", "vm_hour": 0.0432, "disk": "Premium SSD P6 (64 GB)", "disk_month": 11.227,
           "ip_hour": 0.005, "currency": "USD", "read": "2026-12-07",
           "source": "https://prices.azure.com/api/retail/prices"}
HOURS_PER_MONTH = 730


def _runs(conn, n=30):
    runs = [{"at": r["at"], **json.loads(r["measures"]), "failures": json.loads(r["failures"])}
            for r in conn.execute("SELECT * FROM eval_run ORDER BY id DESC LIMIT ?", (n,))]
    for r in runs:  # no answer at all (model quota, crash) is a failure, but not a wrong fact: counted apart
        r["unanswered"] = sum(f["wrong"][0].startswith("error:") for f in r["failures"])
    return runs


def _alerts(conn) -> dict:
    out = {}
    for kind in ("spike", "outage"):
        r = conn.execute("SELECT count(*), sum(outcome = 'right'), sum(outcome IS NOT NULL), min(at) FROM alert "
                         "WHERE kind = ?", (kind,)).fetchone()
        out[kind] = {"sent": r[0], "right": r[1] or 0, "graded": r[2] or 0, "since": r[3]}
    m = pickle.loads(alerts.MODEL.read_bytes()) if alerts.MODEL.exists() else None
    out["spike"]["test"] = m and {k: m[k] for k in ("precision", "baseline", "chance", "calm", "calm_baseline",
                                                    "calm_chance", "alerts", "test_from", "test_to")}
    out["outage"]["test"] = alerts.OUTAGE_RATE
    out["recent"] = []
    for r in conn.execute("SELECT * FROM alert ORDER BY at DESC LIMIT 10"):
        a = {**dict(r), "payload": json.loads(r["payload"])}
        p = a["payload"]
        out["recent"].append({"text": alert_text(a, "en"), "outcome": a["outcome"], "followed": "peak" in p and (
            f"Then: highest imbalance price {eur(p['peak'], 'en')} in the quarter-hour of {when(p['peak_at'], 'en')}"
            f"; the alert counts as right from {eur(p['limit'], 'en')}.")})
    return out


def _operations(conn) -> dict:
    live = conn.execute("SELECT tokens, timings FROM answer_log WHERE origin = 'live'").fetchall()
    calls = [len(json.loads(r["timings"]).get("models", [])) for r in live]
    days = conn.execute("SELECT julianday(max(at)) - julianday(min(at)) FROM answer_log WHERE origin = 'live'"
                        ).fetchone()[0]
    cycles = [json.loads(r[0]).get("seconds") for r in conn.execute(
        "SELECT data FROM journal WHERE kind = 'job' AND text LIKE 'cycle:%' ORDER BY id DESC LIMIT 500")]
    cycles = [s for s in cycles if s is not None]
    nightly = {}
    for r in conn.execute("SELECT data FROM journal WHERE kind = 'job' AND text LIKE 'nightly %' ORDER BY id"):
        d = json.loads(r[0])
        nightly[d["job"]] = d["seconds"]
    h = HOSTING
    monthly = round(HOURS_PER_MONTH * (h["vm_hour"] + h["ip_hour"]) + h["disk_month"], 2)
    path = conn.execute("PRAGMA database_list").fetchone()["file"]
    return {
        "hosting": h, "hosting_month": monthly,
        "answers": len(live), "answers_per_day": round(len(live) / days, 1) if days and days >= 1 else None,
        "calls_per_answer": round(statistics.mean(calls), 1) if calls else None,
        "tokens_per_answer": round(statistics.mean(r["tokens"] or 0 for r in live)) if live else None,
        "cycle_median": statistics.median(cycles) if cycles else None, "cycles": len(cycles), "nightly": nightly,
        "db_mb": round(os.path.getsize(path) / 1e6, 1) if path else None,
        "model": os.environ.get("ONRECORD_LLM"),
    }


# `ONRECORD_DB=data/prod.db uv run proof/outlook_backtest.py data/elia_cache`, run 9 Dec 2026 22:15 on the laptop
# (spec P6; the Elia cache ends 6 Dec): forecasts for the hours of tomorrow, trained to 31 Dec 2025. Hit rates in % of
# the alerts (the 5% riskiest hours of the test); `hourly` is the setting chosen on July to December 2025, before its
# test, and the model the product runs (P9); `price` is a mean absolute error in EUR/MWh.
BACKTESTS = {"test_from": "2026-01-01", "test_to": "2026-12-06", "alerts": 407,
             "hourly": {"right": 51, "baseline": 35}, "hourly_no_prices": {"right": 32, "baseline": 35},
             "price": {"mae": 42.3, "baseline": 32.6}}


def data(conn) -> dict:
    ledger = len(json.loads((PROOF / "ledger.json").read_text(encoding="utf-8")))
    quotes = conn.execute("SELECT count(*) FROM fact WHERE kind = 'quote' AND json_extract(payload, '$.consultation') "
                          "IS NOT NULL AND json_extract(payload, '$.origin') IS NULL").fetchone()[0]
    annex = conn.execute("SELECT count(DISTINCT json_extract(data, '$.decision')), sum(json_extract(data, "
                         "'$.letters')), sum(json_extract(data, '$.quotes')), sum(json_extract(data, '$.extracted')) "
                         "FROM journal WHERE kind = 'collect' AND text LIKE 'annexes of %'").fetchone()
    live = conn.execute("SELECT count(*), sum(rating = 'useful'), count(rating) FROM answer_log WHERE origin = 'live'"
                        ).fetchone()
    recall = conn.execute("SELECT at, data FROM journal WHERE kind = 'eval' AND text LIKE 'M8 recall:%' "
                          "ORDER BY id DESC LIMIT 1").fetchone()
    complete = conn.execute("SELECT at, data FROM journal WHERE kind = 'eval' AND text LIKE 'M11 recall:%' "
                            "ORDER BY id DESC LIMIT 1").fetchone()  # M11
    human = conn.execute("SELECT at, data FROM journal WHERE kind = 'eval' AND text LIKE 'M6 agreement:%' "
                         "ORDER BY id DESC LIMIT 1").fetchone()
    five = conn.execute("SELECT coalesce(sum(passed), 0), count(*) FROM five").fetchone()  # M13
    return {
        "now": dbm.now(), "runs": _runs(conn),
        "quotes": {"exact": quotes, "ledger": ledger, "annex": {"decisions": annex[0], "letters": annex[1] or 0,
                                                                "kept": annex[2] or 0, "extracted": annex[3] or 0}},
        "real": {"answers": live[0], "useful": live[1] or 0, "rated": live[2]},
        "alerts": _alerts(conn), "predictions": predictions.rates(conn), "rate": predictions.RATE,
        "open": open_consultation.view(conn),  # P8
        "backtests": BACKTESTS, "recall": recall and {"at": recall["at"], **json.loads(recall["data"])},
        "complete": complete and {"at": complete["at"], **json.loads(complete["data"])},
        "human": human and {"at": human["at"], **json.loads(human["data"])},
        "audit": audit.totals(conn),  # V12
        "experts": [dict(r) for r in conn.execute("SELECT role, sum(rating = 'useful') AS useful, count(*) AS n FROM "
                                                  "review GROUP BY role ORDER BY role")],  # M12
        "five": {"passed": five[0], "n": five[1]},
        "operations": _operations(conn), "risky": risky_hours.live(conn),
    }
