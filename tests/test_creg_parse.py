import gzip
from pathlib import Path

import httpx

from onrecord.collect import creg
from onrecord.facts import dossiers

FIX = Path(__file__).parent / "fixtures/creg"
TEXT = ("La consultation publique organisée par Elia s'est déroulée du 18 mai 2026 au 19 juin 2026. "
        "Elia a introduit sa proposition auprès de la CREG le 3 juillet 2026.")


def test_listing_parsed_from_recorded_page(monkeypatch):
    monkeypatch.setattr(creg, "PAUSE", 0)
    page = gzip.decompress((FIX / "listing_0.html.gz").read_bytes()).decode()
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text=page)))
    items = creg.listing(0, client)
    assert len(items) == 8 and all(i["decision"].startswith("B") and i["date"][:2] == "20" for i in items)
    assert any("Elia" in i["title"] for i in items)


def test_a_balancing_decision_is_kept_when_its_title_does_not_name_elia():  # B3034 was skipped (tester, 10 Dec 2026)
    b3034 = ("Décision relative à la demande d’approbation d’une proposition de modification des conditions "
             "applicables au fournisseur de services d'équilibrage ou « BSP » (Balancing Service Provider) pour les "
             "réserves de restauration de la fréquence avec activation automatique (aFRR)")
    assert creg.wanted(b3034) and creg.wanted("Décision sur les règles d'équilibrage d'Elia")
    assert not creg.wanted("Décision relative aux règles d'équilibrage du réseau de transport de gaz naturel")
    assert not creg.wanted("Décision sur les tarifs de distribution") and not creg.wanted("Autre")


def test_steps_kept_only_when_quote_is_verbatim(db):
    item = {"decision": "B9999", "url": "https://www.creg.be/fr/publications/decision-b9999",
            "date": "2026-09-01T12:00:00Z", "title": "Décision sur les règles d'équilibrage d'Elia", "text": TEXT,
            "steps": [
                {"step": "consultation_opened", "date": "2026-05-18", "quote": "s'est déroulée du 18 mai 2026"},
                {"step": "proposal_to_creg", "date": "2026-07-03",
                 "quote": "proposition auprès de la CREG le 3 juillet 2026"},
                {"step": "consultation_closed", "date": "2026-06-20", "quote": "au 20 juin 2026"}]}  # altered: rejected
    assert creg.store(db, item) == 3
    steps = [f["payload"]["step"] for f in dossiers.timeline(db, "creg_B9999", "2026-12-01T00:00:00Z")]
    assert steps == ["consultation_opened", "proposal_to_creg", "decision"]
    assert dossiers.timeline(db, "creg_B9999", "2026-08-31T00:00:00Z") == []
    assert db.execute("SELECT count(*) FROM journal WHERE kind='rejected'").fetchone()[0] == 1


def test_first_page_asked_without_page_number_and_a_daily_run_reads_it_alone(db, monkeypatch):
    asked = []
    page = gzip.decompress((FIX / "listing_0.html.gz").read_bytes()).decode()
    client = httpx.Client(transport=httpx.MockTransport(lambda r: asked.append(str(r.url)) or httpx.Response(200,
                                                                                                          text=page)))
    monkeypatch.setattr(creg, "PAUSE", 0)
    creg.listing(0, client), creg.listing(2, client)
    assert "page=" not in asked[0] and asked[1].endswith("&page=2")  # CREG's firewall refuses "&page=0" (403)
    pages = []
    monkeypatch.setattr(creg, "listing", lambda p, c: pages.append(p) or [
        {"decision": f"B{p}{i}", "url": "u", "date": "2026-12-01T10:00:00Z", "title": "Autre"} for i in range(8)])
    monkeypatch.setattr(creg.positions, "DECISIONS", {})
    db.execute("INSERT INTO source (name, last_success) VALUES ('creg', '2026-12-08T21:00:00Z')")
    assert creg.collect(db, "creg", {}) == 0 and pages == [0]  # nothing new on the page: no page 1
