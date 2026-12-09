"""Worker (O1, O6, V4): every minute, collect the sources that are due, then precompute facts and alerts; at night,
check links, run the question set, measure recall on the complete lists (M11), audit the day's answers (V12), delete
questions older than 30 days, back up the database. Late sources notify the team once per outage."""
import sqlite3
import sys
import time
import traceback
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from onrecord import collect, config
from onrecord import db as dbm
from onrecord.collect.elia import UA
from onrecord.evals import audit, complete
from onrecord.facts import events, open_consultation, parties, positions, predictions, registers, risky_hours

NIGHT_HOUR, BACKUPS, KEEP_DAYS = 2, 3, 30  # Belgian time; backups kept; days a question is kept (§10)


def precompute(conn) -> None:
    """D10: everything an answer needs is prepared at collection. Alerts read the fresh facts (P1, P2)."""
    from onrecord.facts import alerts

    parties.build(conn)
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'elia_ods134'").fetchone():
        events.build(conn)
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'elia_ods179'").fetchone():
        registers.build(conn)
    alerts.check(conn)
    open_consultation.load(conn)  # P8: the committed predictions, graded once the responses are published
    open_consultation.grade(conn)
    try:  # P9 fails alone, loudly in the journal: the other facts are already built
        risky_hours.decide(conn)
        risky_hours.grade(conn)
    except Exception as e:
        conn.rollback()
        dbm.log(conn, "error", f"risky hours failed: {e!r}"[:300])


def cycle(conn, now: datetime | None = None) -> dict:
    names, failed, t0 = collect.due(conn, now), [], time.monotonic()
    for name in names:
        try:
            collect.run(conn, name)
        except Exception:  # run() stored and journaled the error; the other sources still run
            failed.append(name)
    if len(failed) < len(names):
        precompute(conn)
    late(conn, now)
    surfaces(conn)
    if names:
        dbm.log(conn, "job", f"cycle: {len(names) - len(failed)} sources collected, {len(failed)} failed",
                collected=[n for n in names if n not in failed], failed=failed,
                seconds=round(time.monotonic() - t0, 1))
    return {"collected": [n for n in names if n not in failed], "failed": failed}


def surfaces(conn) -> None:
    """Mail in, digests and alerts out (S3, P1-P4), the hourly report written (Q10); each step fails alone, loudly
    in the journal."""
    from onrecord.surfaces import digest, mail, report

    steps = [("digests", digest.send_digests), ("alerts", digest.push_alerts), ("report", report.hourly)]
    if not config.missing().get("mail"):
        steps.insert(0, ("mail", mail.poll))
    for name, step in steps:
        try:
            step(conn)
        except Exception as e:
            conn.rollback()
            dbm.log(conn, "error", f"{name} failed: {e!r}"[:300])


def late(conn, now: datetime | None = None) -> list[str]:
    """O6: a source past its maximum age notifies the team once, until it succeeds again."""
    out = []
    for name, since in collect.stale(conn, collect.sources(), now).items():
        last = conn.execute("SELECT last_success FROM source WHERE name = ?", (name,)).fetchone()
        told = conn.execute("SELECT 1 FROM journal WHERE kind = 'late' AND json_extract(data, '$.source') = ? AND "
                            "at >= ?", (name, (last and last[0]) or "")).fetchone()
        if told:
            continue
        text = f"{name} is late: last success {since}"
        dbm.log(conn, "late", text, source=name, since=since)
        notify(f"On Record: {name} is late", text)
        out.append(name)
    return out


def notify(subject: str, text: str) -> None:
    if config.missing().get("team"):
        return  # not configured: the journal line and /health carry it
    from onrecord.surfaces import mail

    mail.send(config.get("TEAM_EMAIL"), subject, text)


def links(conn, pause: float = 1.0) -> dict:
    """V4: every distinct link behind a displayable fact, tested once a night."""
    urls = [r[0] for r in conn.execute("SELECT DISTINCT url FROM fact WHERE kind IN ('quote', 'step', 'news', "
                                       "'change')")]
    ok = 0
    with httpx.Client(headers=UA, timeout=30, follow_redirects=True) as client:
        for url in urls:
            try:
                status = client.head(url).status_code
                if status in (403, 405):  # some sites refuse HEAD: ask for the page itself
                    status = client.get(url).status_code
            except httpx.HTTPError:
                status = 0
            conn.execute("INSERT OR REPLACE INTO link_check VALUES (?,?,?,?)", (url, dbm.now(), status,
                                                                             int(200 <= status < 400)))
            ok += 200 <= status < 400
            time.sleep(pause)
    conn.commit()
    dbm.log(conn, "job", f"link check: {ok} of {len(urls)} links live", ok=ok, total=len(urls))
    return {"ok": ok, "total": len(urls)}


def backup(conn, folder: str = "data/backup") -> Path:
    """O6: nightly copy (SQLite online backup), the last few kept."""
    Path(folder).mkdir(parents=True, exist_ok=True)
    path = Path(folder) / f"onrecord-{dbm.now()[:10]}.db"
    with sqlite3.connect(path) as out:
        conn.backup(out)
    for old in sorted(Path(folder).glob("onrecord-*.db"))[:-BACKUPS]:
        old.unlink()
    dbm.log(conn, "job", f"backup: {path.name}")
    return path


def purge(conn) -> None:
    """§10: real questions and mail addresses are deleted after 30 days. Kept: the fixed question set (ours) and
    digest subscribers, who leave with 'digest off'."""
    cutoff = (datetime.now(UTC) - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    silent = "channel = 'mail' AND cadence IS NULL AND substr(id, 6) NOT IN (SELECT sender FROM mail_in)"
    n = conn.execute("DELETE FROM answer_log WHERE origin = 'live' AND at < ?", (cutoff,)).rowcount
    conn.execute("DELETE FROM mail_in WHERE at < ?", (cutoff,))
    conn.execute(f"DELETE FROM seen WHERE user_id IN (SELECT id FROM user WHERE {silent})")
    m = conn.execute(f"DELETE FROM user WHERE {silent}").rowcount
    conn.execute("UPDATE journal SET data = json_remove(data, '$.user') WHERE at < ?", (cutoff,))
    conn.commit()
    dbm.log(conn, "job", f"purge: {n} questions and {m} mail addresses older than {KEEP_DAYS} days deleted")


def nightly(conn) -> None:
    for name, job in (("links", links), ("eval", _eval), ("recall", complete.main), ("audit", audit.nightly),
                      ("purge", purge),
                      ("backup", backup)):
        t0 = time.monotonic()
        try:
            job(conn)
            dbm.log(conn, "job", f"nightly {name} done", job=name, seconds=round(time.monotonic() - t0, 1))
        except Exception as e:
            dbm.log(conn, "error", f"nightly {name} failed: {e!r}"[:300])
            notify(f"On Record: nightly {name} failed", traceback.format_exc())


def _eval(conn) -> None:
    from onrecord.evals import run

    if config.missing().get("model"):
        raise RuntimeError("ONRECORD_LLM is not configured: the question set cannot run")
    run.run(conn)


def init() -> None:
    """onrecord init: database, every source backfilled, ledger loaded, facts precomputed. Fails loudly at the end."""
    conn, failed = dbm.connect(), []
    collect.register(conn)
    for name, cfg in collect.sources().items():
        if cfg["cadence"] == "manual" or not collect.compliant(cfg):
            continue
        try:
            print(name, collect.run(conn, name), flush=True)
        except Exception as e:
            print(name, "FAILED", repr(e)[:200], flush=True)
            failed.append(name)
    print("positions", positions.load(conn), "replay", predictions.replay(conn))
    precompute(conn)
    if failed:
        sys.exit(f"init: {len(failed)} sources failed: {', '.join(failed)} (rerun `onrecord collect <name>`)")


def main() -> None:
    conn, last_night = dbm.connect(), None
    dbm.log(conn, "job", "worker started")
    while True:
        cycle(conn)
        today = datetime.now(UTC).astimezone(ZoneInfo("Europe/Brussels"))
        if today.hour == NIGHT_HOUR and last_night != today.date():
            nightly(conn)
            last_night = today.date()
        time.sleep(60)
