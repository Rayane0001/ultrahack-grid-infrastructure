"""Elia Open Data collector: one table per dataset (original columns + first_seen, visible_from).

First run backfills from history start through the CSV export; later runs fetch the recent window.
"""
import csv
import gzip
import html
import io
import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from onrecord import db as dbm

API = "https://opendata.elia.be/api/explore/v2.1/catalog/datasets"
PAGE = "https://opendata.elia.be/explore/dataset"
UA = {"User-Agent": "OnRecord/0.1 (hackathon research client)"}
HISTORY_START = "2024-05-22T00:00:00Z"
LAG = timedelta(minutes=30)  # quarter-hour end + 15 min until measured, as seen on live collection (spec §5.4)
WIND = "datetime,sum(measured) as measured,sum(mostrecentforecast) as mostrecentforecast"

# dataset: key columns, time column for the incremental window, select, where, group_by
DATASETS = {
    # alpha and the marginal prices of the activations (MIP, MDP): added 10 Dec 2026, `added` refills stored rows
    "ods134": dict(key=["datetime"], time="datetime", added=["alpha", "marginalincrementalprice",
                                                              "marginaldecrementalprice"],
                   select="datetime,qualitystatus,systemimbalance,imbalanceprice,alpha,marginalincrementalprice,"
                          "marginaldecrementalprice"),
    "ods162": dict(key=["datetime"], time="datetime", where="imbalanceprice is not null",
                   select="datetime,qualitystatus,systemimbalance,imbalanceprice"),
    "ods202": dict(key=["mrid", "version"], time="lastupdated", where='startdatetime>="2024-05-22T00:00:00Z"',
                   select="startdatetime,enddatetime,productionunitname,uniteic,technicalpmax,"
                          "availablepowerduringoutage,outagereason,outagestatus,type,mrid,version,lastupdated"),
    "ods179": dict(key=["date", "technicalunit"], time="date",
                   select="date,technicalunit,unittype,technicalpmax,fueltypepublication"),
    "ods196": dict(key=["eiccode"], time=None, select="displayname,officialname,eiccode"),  # R7: these 3 only
    "ods031": dict(key=["datetime"], time="datetime", select=WIND, group_by="datetime"),
    "ods086": dict(key=["datetime"], time="datetime", where="realtime is not null", group_by="datetime",
                   select="datetime,sum(realtime) as measured,sum(mostrecentforecast) as mostrecentforecast"),
    "ods032": dict(key=["datetime"], time="datetime", where='region="Belgium"',
                   select="datetime,measured,mostrecentforecast"),
    "ods209": dict(key=["datetime"], time="datetime", where='region="Belgium" and gridconnectiontype="Total"',
                   select="datetime,measured_upscaled as measured,mostrecentforecast"),
    "ods210": dict(key=["datetime"], time="datetime", where='region="Belgium" and gridconnectiontype="Total" '
                   "and measured is not null", select="datetime,measured,mostrecentforecast"),
    "ods001": dict(key=["datetime"], time="datetime", select="datetime,totalload as measured,mostrecentforecast"),
    "ods002": dict(key=["datetime"], time="datetime", where="measured is not null",
                   select="datetime,measured,mostrecentforecast"),
    "ods132": dict(key=["datetime"], time="datetime",
                   select="datetime,afrrbeup,mfrrbesaup,mfrrbedaup,afrrbedown,mfrrbesadown,mfrrbedadown"),
    # forecasts of the near-real-time series: day-ahead for the spike model's live inputs (P1), most recent for Q7
    "ods002_da": dict(api="ods002", key=["datetime"], time="datetime", where="dayaheadforecast is not null",
                      select="datetime,dayaheadforecast,mostrecentforecast"),
    "ods086_da": dict(api="ods086", key=["datetime"], time="datetime", where="dayaheadforecast is not null",
                      select="datetime,sum(dayaheadforecast) as dayaheadforecast,sum(mostrecentforecast) as "
                      "mostrecentforecast", group_by="datetime"),
    "ods210_da": dict(api="ods210", key=["datetime"], time="datetime",
                      select="datetime,dayaheadforecast,mostrecentforecast",
                      where='region="Belgium" and gridconnectiontype="Total" and dayaheadforecast is not null'),
    # balancing capacity auctions, one per delivery day: the awarded bids summed per 4-hour block and direction
    # (pay-as-bid: eur / mw is the volume-weighted average price, pmax the highest bid awarded), in EUR/MW/h
    "ods207": dict(key=["datetime", "capacitybiddeliveryperiod", "regulationdirection"], time="datetime",
                   field="deliverydate", where="afrrawardedvolumemw > 0",
                   group_by="deliverydate,tenderdate,capacitybiddeliveryperiod,regulationdirection",
                   select="deliverydate as datetime,tenderdate,capacitybiddeliveryperiod,regulationdirection,"
                          "sum(afrrawardedvolumemw) as mw,sum(afrrawardedvolumemw*price) as eur,max(price) as pmax"),
    "ods206": dict(key=["datetime", "capacitybiddeliveryperiod", "regulationdirection"], time="datetime",
                   field="deliverydate", where="mfrrstdawardedvolume > 0",
                   group_by="deliverydate,tenderdate,capacitybiddeliveryperiod,regulationdirection",
                   select="deliverydate as datetime,tenderdate,capacitybiddeliveryperiod,regulationdirection,"
                          "sum(mfrrstdawardedvolume) as mw,sum(mfrrstdawardedvolume*mfrrstdcapbidprice) as eur,"
                          "max(mfrrstdcapbidprice) as pmax"),
    # Belgium's day-ahead net position (MW, exports positive), public the day before: visible by its day's start
    "ods023": dict(key=["datetime"], time="datetime", select="datetime,implicitnetposition", by_day=True),
    "ods212": dict(key=["datetime"], time="datetime", select="datetime,qualitystatus,systemimbalance,imbalanceprice",
                   published="2026-05-18T00:00:00Z",  # Elia's simulation, published for its 18 May 2026 consultation
                   note=True),  # its page says when the formula could go live: kept, see note()
}


def columns(ds: str) -> list[str]:
    return [c.split(" as ")[-1].strip() for c in DATASETS[ds]["select"].split(",")]


def table(conn, ds: str) -> str:
    name = f"elia_{ds}"
    cols = ", ".join(f"{c} {'TEXT' if c in ('datetime', 'date', 'lastupdated') else ''}" for c in columns(ds))
    conn.execute(f"CREATE TABLE IF NOT EXISTS {name} ({cols}, first_seen TEXT NOT NULL, visible_from TEXT NOT NULL,"
                 f" PRIMARY KEY ({', '.join(DATASETS[ds]['key'])}))")
    have = {r[1] for r in conn.execute(f"PRAGMA table_info({name})")}
    for c in columns(ds):  # a column added to a dataset later: the next collection fills it
        if c not in have:
            conn.execute(f"ALTER TABLE {name} ADD COLUMN {c}")
    return name


def utc(s: str) -> str:
    return datetime.fromisoformat(s).astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")


def history_visible(ds: str, row: dict) -> str:
    """When a backfilled row became public (spec §5.4 visible_from)."""
    cfg = DATASETS[ds]
    if "published" in cfg:
        return cfg["published"]
    if ds == "ods202":
        return utc(row["lastupdated"])
    if ds == "ods179" or cfg.get("by_day"):  # Belgian calendar day of listing; a day-ahead result: by its day's start
        day = datetime.fromisoformat(row.get("date") or row["datetime"]).astimezone(ZoneInfo("Europe/Brussels")).date()
        return utc(datetime.combine(day, datetime.min.time(), ZoneInfo("Europe/Brussels")).isoformat())
    if cfg["time"] == "datetime":
        return utc((datetime.fromisoformat(row["datetime"]) + LAG).isoformat())
    return dbm.now()


def fetch(ds: str, where: str | None = None, client: httpx.Client | None = None) -> list[dict]:
    cfg = DATASETS[ds]
    conds = [c for c in (cfg.get("where"), where) if c]
    params = {"delimiter": ";", "select": cfg["select"]}
    if conds:
        params["where"] = " and ".join(f"({c})" for c in conds)
    if "group_by" in cfg:
        params["group_by"] = cfg["group_by"]
    c = client or httpx.Client(headers=UA, timeout=300)
    r = c.get(f"{API}/{cfg.get('api', ds)}/exports/csv", params=params)
    r.raise_for_status()
    return list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";"))


def store(conn, ds: str, rows: list[dict], live: bool) -> int:
    """Insert rows once (D1). Live rows become visible when first seen; backfilled ones by §5.4 rules."""
    name, cols, now = table(conn, ds), columns(ds), dbm.now()
    before = conn.total_changes
    verb = "REPLACE" if "api" in DATASETS[ds] else "IGNORE"  # forecasts days ahead are revised: keep the latest
    conn.executemany(
        f"INSERT OR {verb} INTO {name} ({', '.join(cols)}, first_seen, visible_from) "
        f"VALUES ({', '.join('?' * (len(cols) + 2))})",
        [[_value(c, r.get(c)) for c in cols] + [now, now if live else history_visible(ds, r)] for r in rows])
    conn.commit()
    return conn.total_changes - before


def fill(conn, ds: str, rows: list[dict], cols: list[str]) -> None:
    """Columns added to a dataset after its backfill: their values for the rows already stored, whose first_seen and
    visible_from stay (store() never rewrites a stored row)."""
    key = DATASETS[ds]["key"]
    conn.executemany(f"UPDATE elia_{ds} SET {', '.join(f'{c} = ?' for c in cols)} WHERE "
                     f"{' AND '.join(f'{k} = ?' for k in key)}",
                     [[_value(c, r.get(c)) for c in (*cols, *key)] for r in rows])
    conn.commit()


def _value(col: str, v):
    if v in (None, ""):
        return None
    if col in ("datetime", "date", "lastupdated", "startdatetime", "enddatetime"):
        return utc(v)
    try:
        return float(v)
    except ValueError:
        return v


def note(conn, ds: str, client: httpx.Client | None = None) -> None:
    """The dataset page's own description, as Elia wrote it: each wording kept once, with when we first read it (the
    page does not date its text). ods212, 10 Dec 2026: no go-live in 2026, aim end Q3 / begin Q4 2027."""
    r = (client or httpx.Client(headers=UA, timeout=60)).get(f"{API}/{ds}")
    r.raise_for_status()
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", r.json()["metas"]["default"]["description"])).split())
    conn.execute("CREATE TABLE IF NOT EXISTS elia_note (dataset TEXT NOT NULL, text TEXT NOT NULL, first_seen TEXT "
                 "NOT NULL, PRIMARY KEY (dataset, text))")
    conn.execute("INSERT OR IGNORE INTO elia_note VALUES (?,?,?)", (ds, text, dbm.now()))
    conn.commit()


def collect(conn, name: str, cfg: dict) -> int:
    ds = cfg.get("dataset", name)
    if DATASETS[ds].get("note"):
        note(conn, ds)
    tbl, tcol = table(conn, ds), DATASETS[ds]["time"]
    field = DATASETS[ds].get("field", tcol)  # the API's name of the time column, when the table renames it
    if not conn.execute(f"SELECT 1 FROM {tbl} LIMIT 1").fetchone():
        start = HISTORY_START if "api" not in DATASETS[ds] else (datetime.now(UTC) - timedelta(days=3)).strftime(
            "%Y-%m-%dT%H:%M:%SZ")  # live inputs: no history needed
        return store(conn, ds, fetch(ds, f'{field}>="{start}"' if tcol else None), live=False)
    if tcol is None:
        return store(conn, ds, fetch(ds), live=True)
    # before the new rows bring their own values: while no stored row holds one, the whole history is read again
    if empty := [c for c in DATASETS[ds].get("added", ()) if not conn.execute(
            f"SELECT 1 FROM {tbl} WHERE {c} IS NOT NULL LIMIT 1").fetchone()]:
        fill(conn, ds, fetch(ds, f'{field}>="{HISTORY_START}"'), empty)
    last = conn.execute(f"SELECT max({tcol}) FROM {tbl}").fetchone()[0]
    since = datetime.fromisoformat(last) - timedelta(days=1)
    if "api" in DATASETS[ds]:  # forecasts run days ahead and are revised: from a day ago, not from the last row
        since = min(since, datetime.now(UTC) - timedelta(days=1))
    return store(conn, ds, fetch(ds, f'{field}>="{since.strftime("%Y-%m-%dT%H:%M:%SZ")}"'), live=True)


def load_fixture(conn, ds: str, path) -> int:
    """Load a recorded export (tests/fixtures/elia/<ds>.csv.gz) as history."""
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return store(conn, ds, list(csv.DictReader(f, delimiter=";")), live=False)
