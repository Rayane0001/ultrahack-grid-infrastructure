"""V6 same story grouped, earliest first; R6 one story counts once; D6 press in 4 languages, queryable.

The model is replaced by a fake classifier: these tests judge the code's rules, not the model.
"""
import gzip
import json
import re
from pathlib import Path

import httpx
import pytest

from onrecord.collect import compliant, gdelt, sources
from onrecord.collect.rss import parse
from onrecord.facts import news, parties

ENGIE = "p_engie_electrabel"


def fake_extract(monkeypatch, verdicts):
    """verdicts: title -> (parties, kind, same_as_title or None); titles absent from it are irrelevant."""
    def extract(step, prompt, schema):
        heads = re.findall(r"^\[(\d+)\] (\(stored\) )?\S+ [^:]+: (.*)$", prompt, re.M)
        number = {title: int(n) for n, _, title in heads}
        out = []
        for n, stored, title in heads:
            p, kind, same = verdicts.get(title, ([], "other", None))
            if not stored:
                out.append({"n": int(n), "relevant": title in verdicts, "parties": p, "kind": kind, "dossier": None,
                            "same_as": number.get(same), "english": title})
        return {"items": out}
    monkeypatch.setattr(news.llm, "extract", extract)


def item(title, day, outlet="VRT NWS", lang="nl"):
    return {"title": title, "url": f"https://press.example/{abs(hash(title))}", "published": f"2026-11-{day}T08:00:00Z",
            "outlet": outlet, "language": lang}


def test_same_story_grouped(db, monkeypatch):
    parties.build(db)
    t1, t2, t3 = "Kerncentrale Tihange 3 automatisch stilgevallen", "Arrêt automatique du réacteur Tihange 3", \
        "Tihange 3: Reaktor schaltet sich ab"
    r1, r2 = "Netbeheerders herzien balanceringsregels", "Les règles d'équilibrage révisées"
    late = "Tihange 3 weer opgestart"
    fake_extract(monkeypatch, {t1: ([ENGIE], "outage", None), t2: ([ENGIE], "outage", t1),
                               t3: ([ENGIE], "outage", t1), r1: ([], "regulatory step", None),
                               r2: ([], "regulatory step", r1), late: ([ENGIE], "outage", t1)})
    assert news.matched(db, t1) == [ENGIE]  # a unit of the party, named in the headline
    assert news.store(db, [item(t2, 12, "La Libre", "fr"), item(t1, 11), item(r1, 13), item("Weerbericht", 13)],
                      source="press_vrt", live=False) == 3
    # a later run: one more repeat, and a "same story" 18 days on that the 7-day rule refuses
    news.store(db, [item(t3, 12, "BRF", "de"), item(r2, 14, "La Libre", "fr"), item(late, 29)], "press_brf", False)
    stories = {r["first_published"][:10]: r for r in db.execute("SELECT * FROM story")}
    assert sorted(stories) == ["2026-11-11", "2026-11-13", "2026-11-29"]
    assert stories["2026-11-11"]["repeats"] == 2 and stories["2026-11-13"]["repeats"] == 1
    lead = db.execute("SELECT url FROM fact WHERE id=?", (stories["2026-11-11"]["lead_fact_id"],)).fetchone()[0]
    assert lead == item(t1, 11)["url"]  # the earliest publication leads
    assert db.execute("SELECT count(*) FROM press_seen WHERE relevant=0").fetchone()[0] == 1
    assert news.store(db, [item(t1, 11)], "press_vrt", False) == 0  # stored once


def test_earlier_repeat_takes_the_lead(db, monkeypatch):
    parties.build(db)
    a, b = "Engie stopt Tihange 3", "Engie arrête Tihange 3"
    fake_extract(monkeypatch, {a: ([ENGIE], "outage", None), b: ([ENGIE], "outage", a)})
    news.store(db, [item(a, 12)], "press_vrt", False)
    news.store(db, [item(b, 11, "La Libre", "fr")], "press_lalibre", False)
    s = db.execute("SELECT * FROM story").fetchall()
    assert len(s) == 1 and s[0]["first_published"].startswith("2026-11-11") and s[0]["repeats"] == 1


def test_press_in_four_languages(db, monkeypatch):
    parties.build(db)
    feeds = {"vrt": "nl", "lalibre": "fr", "brf": "de", "cleanenergywire": "en"}
    langs = {lang for c in sources().values() if c["collector"] in ("rss", "gdelt") and compliant(c)
             for lang in c["languages"]}
    assert langs >= set(feeds.values())
    items = {lang: parse(gzip.open(Path(__file__).parent / f"fixtures/press/{n}.xml.gz").read(), n, lang)
             for n, lang in feeds.items()}
    # the source link is the article, never the feed entry or its picture (VRT lines linked to a .jpg until 9 Dec)
    assert items["nl"][0]["url"] == "https://vrtnws.be/p.ZWKGm8W4E"
    entry = ('<entry><title>Prices spike tomorrow</title><published>2026-03-24T09:31:48Z</published><updated>{}'
             '</updated><link href="https://x.be/liveblog/1" rel="alternate"/></entry>')
    left = []  # a live blog: started in March, today's headline, so no date to show for it
    feed = "<feed>" + entry.format("2026-12-03T17:00:00Z") + entry.format("2026-03-24T10:00:00Z") + "</feed>"
    assert [i["published"] for i in parse(feed.encode(), "x", "en", left)] == ["2026-03-24T09:31:48Z"]
    assert left == ["Prices spike tomorrow"]
    assert not [i["url"] for v in items.values() for i in v if re.search(r"\.(jpe?g|png|webp|xml)$", i["url"])]
    monkeypatch.setattr(news, "ENERGY", re.compile("."))  # every recorded headline passes the prefilter
    fake_extract(monkeypatch, {i[0]["title"]: ([], "other", None) for i in items.values()})
    news.store(db, [i for v in items.values() for i in v], "press", live=True)
    for lang, its in items.items():
        word = max(re.findall(r"\w{5,}", its[0]["title"]), key=len)
        hit = db.execute("SELECT f.payload FROM fact_fts JOIN fact f ON f.rowid = fact_fts.rowid "
                         "WHERE fact_fts MATCH ?", (f'"{word}"',)).fetchone()
        assert hit and json.loads(hit[0])["language"] == lang


def test_gdelt_articles(monkeypatch):
    monkeypatch.setattr(gdelt, "SPACING", 0)
    arts = {"articles": [
        {"url": "https://x.be/a", "title": " Tihange 3  stilgelegd ", "seendate": "20261111T083000Z", "domain": "x.be",
         "language": "Dutch"},
        {"url": "https://y.it/b", "title": "Altro", "seendate": "20261111T090000Z", "domain": "y.it",
         "language": "Italian"}]}
    ok = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=arts)))
    assert gdelt.search("Tihange", client=ok) == [{"title": "Tihange 3 stilgelegd", "url": "https://x.be/a",
                                                   "outlet": "x.be", "language": "nl",
                                                   "published": "2026-11-11T08:30:00Z"}]
    refused = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="Please limit requests")))
    with pytest.raises(RuntimeError, match="refused"):
        gdelt.search("Tihange", client=refused)


def test_an_article_moved_to_another_section_is_one_line(db, monkeypatch):  # La Libre, 9 Dec: the same headline
    parties.build(db)  # under 'belgique/' and 'economie/' gave two lines
    title = "La Belgique n'a jamais importé autant d'électricité qu'en 2026"
    fake_extract(monkeypatch, {title: ([], "market event", None)})
    one, moved = item(title, 19, "La Libre", "fr"), {**item(title, 19, "La Libre", "fr"), "url": "https://press.example/b"}
    assert news.store(db, [one], "press_lalibre", True) == 1
    assert news.store(db, [moved], "press_lalibre", True) == 0  # the next reading: the moved link
    assert news.store(db, [{**moved, "url": "https://x/c"}, {**moved, "url": "https://x/d"}], "press_lalibre",
                      True) == 0
    assert db.execute("SELECT count(*) FROM fact WHERE kind = 'news'").fetchone()[0] == 1


def test_acer_news_feed_keeps_its_links_and_dates():  # ACER's feed: the link is an <a> in the title, the date a
    xml = gzip.open(Path(__file__).parent / "fixtures/press/acer.xml.gz").read()  # <time> (recorded 10 Dec 2026)
    items = parse(xml, "ACER", "en", base="https://www.acer.europa.eu/rss.xml")
    assert len(items) == 10 and items[0] == {
        "title": "ACER to consult on amendments to the electricity day-ahead capacity calculation methodology for "
                 "Central Europe", "outlet": "ACER", "language": "en", "published": "2026-12-08T13:29:12Z",
        "url": "https://www.acer.europa.eu/news/acer-consult-amendments-electricity-day-ahead-capacity-calculation-"
               "methodology-central-europe"}
    assert all(i["url"].startswith("https://www.acer.europa.eu/news/") for i in items)
