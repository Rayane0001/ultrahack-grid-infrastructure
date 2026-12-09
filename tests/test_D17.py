"""D17: /sources lists what is not collected and why, read from sources.yaml; such an entry is never collected."""
import yaml
from fastapi.testclient import TestClient

from onrecord import collect
from onrecord.surfaces import web


def test_uncollected_sources_are_listed_with_their_reason_and_never_collected(db, tmp_path, monkeypatch):
    data = yaml.safe_load(collect.SOURCES_FILE.read_text(encoding="utf-8"))
    data["paywalled_news"] = {"collected": False, "title": "A paywalled newspaper", "url": "https://news.example",
                              "why": "login", "reason": "Behind a paywall: never scraped."}
    (tmp_path / "sources.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    monkeypatch.setattr(collect, "SOURCES_FILE", tmp_path / "sources.yaml")
    for f in (collect.entries, collect.sources):
        f.cache_clear()
    try:
        assert "paywalled_news" not in collect.sources() and "elia_website" not in collect.sources()
        collect.register(db)
        assert not db.execute("SELECT 1 FROM source WHERE name IN ('paywalled_news', 'elia_website')").fetchone()
        page = " ".join(TestClient(web.app).get("/sources").text.split())
        missing = page.split("Not collected, and why")[1]
        assert ('<a href="https://news.example">A paywalled newspaper</a></td> <td data-label="Why"><b>login</b>'
                "<small>Behind a paywall: never scraped.</small>") in missing
        assert "ENTSO-E Transparency Platform" in missing and "elia.be refuses scripts" in missing
    finally:
        for f in (collect.entries, collect.sources):
            f.cache_clear()
