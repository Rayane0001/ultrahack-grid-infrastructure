"""D13: weather warnings of the national services (Meteoalarm feeds), stored once with their history; shown as
current only from a reading less than 10 minutes old (their terms). Feeds recorded on 9 Dec 2026 around 16:58 UTC."""
import gzip
from pathlib import Path

import httpx
import pytest

from onrecord import collect
from onrecord.collect import meteoalarm

FIX = Path(__file__).parent / "fixtures/meteoalarm"
COUNTRIES = ("be", "nl", "fr", "de", "lu")
READ = "2026-12-09T16:58:00Z"


def load(conn, country: str, now: str) -> int:
    return meteoalarm.load_fixture(conn, f"meteoalarm_{country}", FIX / f"{country}.xml.gz", now)


def test_each_country_is_a_registered_source_with_its_terms():
    for c in COUNTRIES:
        cfg = collect.sources()[f"meteoalarm_{c}"]
        assert collect.compliant(cfg) and cfg["cadence"] == "5min" and cfg["provider"] and cfg["country"] == c.upper()


def test_five_feeds_stored_once_with_what_the_terms_require(db):
    added = {c: load(db, c, READ) for c in COUNTRIES}
    # green entries say "no warning": Belgium listed 31 of them and 2 yellow ones; Luxembourg listed nothing
    assert added == {"be": 2, "nl": 10, "fr": 38, "de": 2579, "lu": 0}
    assert {c: load(db, c, "2026-12-09T17:03:00Z") for c in COUNTRIES} == dict.fromkeys(COUNTRIES, 0)
    rows = [dict(r) for r in db.execute("SELECT * FROM warning")]
    assert {r["level"] for r in rows} == {"Yellow", "Orange", "Red"}
    assert all(r["first_seen"] == READ and r["last_seen"] == "2026-12-09T17:03:00Z" for r in rows)
    r = db.execute("SELECT * FROM warning WHERE level = 'Red' AND area = 'Kreis Lindau (Bodensee)'").fetchone()
    assert r["title"] == "Red Snow-ice Warning issued for Germany - Kreis Lindau (Bodensee)"
    assert (r["country"], r["type"], r["event"]) == ("DE", "Snow-ice", "heavy snowfall")
    assert (r["sent"], r["onset"], r["expires"]) == ("2026-12-08T23:07:00Z", "2026-12-09T11:00:00Z",
                                                     "2026-12-11T17:00:00Z")
    assert r["url"] == "https://meteoalarm.org?geocode=EMMA_ID:DE280"
    assert "/api/v1/warnings/feeds-germany/" in r["cap_url"]


def test_in_force_at_an_instant_and_kept_after_it_left_the_feed(db):
    load(db, "be", "2026-12-09T08:00:00Z")
    rows, read, stale = meteoalarm.current(db, "2026-12-09T08:05:00Z")
    assert {(r["level"], r["type"], r["area"]) for r in rows} == {("Yellow", "Snow-ice", "Luxembourg")}
    assert read == {"meteoalarm_be": "2026-12-09T08:00:00Z"} and "meteoalarm_de" in stale  # never read: never current
    # past its `expires`, a warning is no longer in force even while the feed still lists it
    load(db, "be", "2026-12-09T09:30:00Z")
    assert meteoalarm.current(db, "2026-12-09T09:31:00Z")[0] == []
    # the next reading no longer lists it (a cancellation removes it): the row stays, with the last reading that held it
    empty = gzip.decompress((FIX / "lu.xml.gz").read_bytes())
    cfg = collect.sources()["meteoalarm_be"]
    assert meteoalarm.store(db, "meteoalarm_be", cfg, meteoalarm.parse(empty), "2026-12-09T09:35:00Z") == 0
    assert {r[0] for r in db.execute("SELECT last_seen FROM warning")} == {"2026-12-09T09:30:00Z"}
    # history: at 08:05 it was in force, and still reads so afterwards
    assert len(meteoalarm.current(db, "2026-12-09T08:05:00Z")[0]) == 2


def test_cancelled_before_it_expires_is_not_in_force(db):
    load(db, "nl", READ)
    assert len(meteoalarm.current(db, "2026-12-09T17:00:00Z")[0]) == 10  # yellow wind, valid until 10 Dec
    empty = gzip.decompress((FIX / "lu.xml.gz").read_bytes())
    meteoalarm.store(db, "meteoalarm_nl", collect.sources()["meteoalarm_nl"], meteoalarm.parse(empty),
                     "2026-12-09T17:03:00Z")
    rows, read, _ = meteoalarm.current(db, "2026-12-09T17:04:00Z")
    assert rows == [] and read == {"meteoalarm_nl": "2026-12-09T17:03:00Z"}


def test_a_reading_older_than_ten_minutes_shows_nothing_as_current(db):
    load(db, "de", READ)
    rows, read, stale = meteoalarm.current(db, "2026-12-09T17:05:00Z")
    assert {r["level"] for r in rows} >= {"Orange", "Red"} and read == {"meteoalarm_de": READ}
    rows, read, stale = meteoalarm.current(db, "2026-12-09T17:09:00Z")
    assert rows == [] and read == {} and stale["meteoalarm_de"] == READ  # said as "not up to date since", never shown


def test_collected_through_the_registry(db, monkeypatch):
    feed = gzip.decompress((FIX / "fr.xml.gz").read_bytes())
    monkeypatch.setattr(meteoalarm.httpx, "get", lambda url, **kw: httpx.Response(200, content=feed,
                                                                                  request=httpx.Request("GET", url)))
    assert collect.run(db, "meteoalarm_fr") == 38 and collect.run(db, "meteoalarm_fr") == 0
    assert db.execute("SELECT count(*) FROM warning_read WHERE source = 'meteoalarm_fr'").fetchone()[0] >= 1


def test_an_entry_it_cannot_read_fails_the_collection(db):
    feed = gzip.decompress((FIX / "nl.xml.gz").read_bytes()).replace(b"Yellow Wind Warning", b"Purple Wind Notice", 1)
    with pytest.raises(ValueError, match="Purple Wind Notice"):
        meteoalarm.parse(feed)
