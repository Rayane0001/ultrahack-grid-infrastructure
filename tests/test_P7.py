"""P7: the morning digest carries the day's outlook (Q9) under what is new; a morning with nothing new stays silent."""
from datetime import UTC, datetime
from pathlib import Path

from onrecord import db as dbm
from onrecord.collect import energycharts
from onrecord.surfaces import digest
from tests.test_S3_P3_P4 import outbox  # noqa: F401  (the fixture that catches outgoing mail)


def test_the_digest_holds_the_outlook_under_what_is_new(db, outbox, monkeypatch):  # noqa: F811
    def send(when):
        monkeypatch.setattr(dbm, "now", lambda: when.strftime("%Y-%m-%dT%H:%M:%SZ"))
        return digest.send_digests(db, when)

    energycharts.load_fixture(db, Path(__file__).parent / "fixtures/dayahead.json.gz")
    db.execute("INSERT INTO user (id, channel, cadence, language) VALUES ('mail:analyst@example.org', 'mail', 'daily', "
               "'en')")
    db.execute("INSERT INTO dossier (id, title, authority) VALUES ('creg_B9999', 'Balancing rules (2026)', 'CREG')")
    dbm.add_fact(db, kind="step", key="s", dossier_id="creg_B9999", tags=["reserves"], source_title="CREG decision "
                 "(B)9999", url="https://www.creg.be/x", published="2026-11-08T10:00:00Z", first_seen="2026-11-08",
                 visible_from="2026-11-08T10:00:00Z", payload={"step": "decision", "date": "2026-11-08"})
    db.commit()
    assert send(datetime(2026, 11, 9, 7, 30, tzinfo=UTC)) == 1
    text = outbox[0]["text"]
    new = text.index("Balancing rules (2026): regulator's decision, 8 November 2026.")
    ahead = text.index("Day-ahead price, Belgium, 9 November 2026, 08:30 (Belgian time) to 10 November 2026, 01:00 "
                       "(Belgian time):")
    assert new < ahead and "highest at 9 November 2026, 17:45 (Belgian time)" in text
    assert "api.energy-charts.info/price?bzn=BE" in text  # the outlook line keeps its source
    # the next morning nothing is new: nothing is sent, outlook or not
    assert send(datetime(2026, 11, 10, 7, 30, tzinfo=UTC)) == 0 and len(outbox) == 1
