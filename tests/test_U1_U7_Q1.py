"""Profiles (U1-U7) and Q1 "what happened this week that matters for my product?"."""
import pytest
import yaml

from onrecord import ask as askm
from onrecord import db as dbm
from onrecord import tags
from onrecord.questions import q1
from tests.fakes import AS_OF, fake_handler, fake_llm, understood

Q1 = "What happened this week that matters for my product?"
DAY = "2026-11-10T08:00:00Z"


def add(db, kind, key, payload, text, dataset=None, party=None, published=DAY):
    return dbm.add_fact(db, kind=kind, key=key, payload=payload, source_title="test", url=f"https://x/{key}",
                        published=published, visible_from=published, party_id=party, tags=tags.tag(text, dataset),
                        search=text)


@pytest.fixture
def week(db):
    """One item per kind, each rare for some profiles only; plus one small unit no profile flags."""
    db.execute("INSERT INTO party (id, name, type) VALUES ('voltra', 'Voltra', 'BSP')")
    ids = {
        "outage": add(db, "measure", "o1", {"template": "outage", "unit": "DOEL 4", "lost_mw": 400,
                                            "start": DAY, "notice": DAY}, "forced outage", "ods202"),
        "unit": add(db, "change", "u1", {"template": "change", "change": "new_unit", "name": "Harelbeke BESS",
                                         "mw": 60, "fuel": "Storage", "day": DAY}, "new unit", "ods179"),
        "small": add(db, "change", "u2", {"template": "change", "change": "new_unit", "name": "Tiny BESS",
                                          "mw": 5, "fuel": "Storage", "day": DAY}, "new unit", "ods179"),
        "brp": add(db, "change", "b1", {"template": "change", "change": "new_brp", "name": "Voltra Energy BV",
                                        "day": DAY}, "new brp", "ods196"),
    }
    for n, outlet in enumerate(["De Tijd", "L'Echo"]):  # one story, two outlets: the earliest leads
        ids[f"news{n}"] = add(db, "news", f"n{n}", {"template": "news", "outlet": outlet,
                                                    "title": "Voltra wins mFRR contract", "story": "s1"},
                              "Voltra wins mFRR contract",
                              party="voltra", published=f"2026-11-1{n}T09:00:00Z")
    db.execute("INSERT INTO story (id, lead_fact_id, first_published, repeats) VALUES ('s1', ?, ?, 1)",
               (ids["news0"], "2026-11-10T09:00:00Z"))
    db.commit()
    return ids


def shown(db, profile, user=None):
    return q1.search(db, {"language": "en", "user": user}, AS_OF, profile)


def test_four_profiles_load_and_filter_differently(week, db):  # U2
    got = {p: {i.key for i in shown(db, p).items} for p in tags.profiles()}
    assert len(got) == 4 and len(set(map(frozenset, got.values()))) == 4
    assert got["storage"] == {week["outage"], week["unit"]}
    assert week["small"] not in set().union(*got.values())


def test_adding_a_profile_is_editing_the_file(week, db, tmp_path, monkeypatch):  # U1
    data = yaml.safe_load(tags.PROFILES_FILE.read_text(encoding="utf-8"))
    data["solar"] = {"label": "Solar", "topics": ["solar", "zonne"], "datasets": ["ods179"], "party_kinds": [],
                     "rare": {"new_unit_mw": 50}}
    (tmp_path / "profiles.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    monkeypatch.setattr(tags, "PROFILES_FILE", tmp_path / "profiles.yaml")
    tags.profiles.cache_clear()
    try:
        solar = tags.tag("", "ods179") and '["solar"]'
        db.execute("UPDATE fact SET tags = ? WHERE kind != 'news'", (solar,))  # a rebuild retags the units; a
        # headline on mFRR is no solar story
        assert [i.key for i in shown(db, "solar").items] == [week["unit"]]
        assert "Solar profile: new unit of 50 MW or more" in shown(db, "solar").items[0].line.why
    finally:
        tags.profiles.cache_clear()


def test_same_question_two_profiles(week, db, monkeypatch):  # U3, U6, R6
    fake_llm(monkeypatch, understood("Q1"), understood("Q1"))
    a = askm.ask(Q1, conn=db, profile="storage", as_of=AS_OF)
    b = askm.ask(Q1, conn=db, profile="imbalance", as_of=AS_OF)
    assert [ln.fact_ids[0] for ln in a.lines[:-1]] == [week["unit"], week["outage"]]  # a units-first profile; last:
    assert [ln.fact_ids[0] for ln in b.lines[:-1]] == [week["outage"], week["brp"]]  # the next step (test_Q1_next)
    assert a.lines[0].why == "Storage and new entrants profile: new unit of 25 MW or more"
    assert a.lines[1].why != b.lines[1].why and "Imbalance (BRP) profile" in b.lines[1].why


def test_changing_profile_changes_or_removes_reason(week, db):  # U6
    why = {p: {i.key: i.line.why for i in shown(db, p).items} for p in ("storage", "clients", "reserves")}
    assert why["storage"][week["unit"]] != why["clients"][week["unit"]]
    assert week["outage"] in why["reserves"] and week["outage"] not in why["clients"]


def test_story_across_outlets_once(week, db):  # Q1, R6
    add(db, "news", "n9", {"template": "news", "outlet": "L'Echo", "title": "Voltra wins mFRR contract", "story": "s1"},
        "Voltra wins mFRR contract", party="voltra", published="2026-11-11T10:00:00Z")  # moved: same outlet, new link
    db.commit()
    lines = [i.line.text for i in shown(db, "reserves").items]
    assert 'De Tijd: "Voltra wins mFRR contract" (also carried by 1 other outlets)' in lines
    assert sum("Voltra wins" in x for x in lines) == 1


def test_q1_twice_same_user(week, db, monkeypatch):  # U4
    fake_llm(monkeypatch, understood("Q1"), understood("Q1"), understood("Q2"))
    user = "web:cookie-1"
    db.execute("INSERT INTO user (id, channel, profile) VALUES (?, 'web', 'storage')", (user,))
    first = askm.ask(Q1, conn=db, user=user, channel="web", as_of=AS_OF)
    assert len(first.lines) == 3  # the last is the next step (test_Q1_next)
    row = dict(db.execute("SELECT * FROM user WHERE id = ?", (user,)).fetchone())
    assert set(row) == {"id", "channel", "profile", "language", "last_update", "cadence", "conversation",
                        "last_question"}
    assert row["last_update"] == AS_OF and row["profile"] == "storage"
    assert {r[0] for r in db.execute("SELECT fact_id FROM seen")} == {week["unit"], week["outage"]}
    second = askm.ask(Q1, conn=db, user=user, channel="web", as_of=AS_OF)
    assert second.notice.startswith("Nothing new since")  # asked again: said first, then the week, each line marked
    assert second.lines and all(ln.why == "already shown to you: not new" for ln in second.lines)  # never as new
    fake_handler(monkeypatch, db, 1)
    askm.ask("What happened on 9 November?", conn=db, user=user, channel="web", as_of="2026-11-13T12:00:00Z")
    assert db.execute("SELECT last_update FROM user WHERE id = ?", (user,)).fetchone()[0] == AS_OF  # Q2: unchanged


def test_a_period_asked_beats_the_last_update(week, db):  # "most interesting of 2026", asked right after a Q1
    user = "teams:19:abc"
    db.execute("INSERT INTO user (id, channel, last_update) VALUES (?, 'teams', ?)", (user, AS_OF))
    again = q1.search(db, {"language": "en", "user": user}, AS_OF, None)
    assert again.notice.startswith("Nothing new since") and {i.line.why for i in again.items} == {
        "already shown to you: not new"}
    year = q1.search(db, {"language": "en", "user": user, "period_from": "2026-01-01T00:00:00Z"}, AS_OF, None)
    assert len(year.items) == 4 and year.searched.start == "2026-01-01"
    half = {"period_from": "2026-01-01T00:00:00Z", "period_to": "2026-06-30T23:59:59Z"}  # ends before them: nothing
    assert not q1.search(db, {"language": "en", "user": user, **half}, AS_OF, None).items  # (h-y-fr-2025 showed 2026)
    week = q1.search(db, {"language": "en", "user": user, "period_from": "2026-11-05T12:00:00Z"}, AS_OF, None)
    assert week.notice and all(i.line.why == "already shown to you: not new" for i in week.items)  # "this week" again
    kinds = [q1._kind(i.facts[0]) for i in year.items]  # a long period: one of each kind first, the market's first,
    assert kinds[:3] == ["news", "outage", "change"] and year.items[2].facts[0]["payload"]["mw"] == 60  # the brief's
    # Area 1 is news first among what moved the market, after a price event (10 Dec: EU news never reached Q1)


def test_quiet_day_is_logged(db):  # U5
    add(db, "change", "u2", {"template": "change", "change": "new_unit", "name": "Tiny BESS", "mw": 5,
                             "fuel": "Storage", "day": DAY}, "new unit", "ods179")
    c = shown(db, "storage")
    assert not c.items and c.extra[0].line.text.startswith("Nothing new since")
    log = [r[0] for r in db.execute("SELECT text FROM journal WHERE kind = 'silent' ORDER BY id")]
    assert log[0].startswith("kept silent: 1 items below the rarity threshold for profile storage")
    assert log[1].startswith("nothing notable since")


@pytest.mark.parametrize("channel", ["cli", "web", "teams", "email"])
def test_first_contact(db, monkeypatch, channel):  # U7
    fake_handler(monkeypatch, db, 1)
    fake_llm(monkeypatch, understood(), understood(), understood("Q1"), understood())
    user = f"{channel}:new"
    a = askm.ask("What happened on 9 November?", conn=db, user=user, channel=channel, as_of=AS_OF)
    assert a.notice.startswith("What is your product?") and "unfiltered" in a.notice and a.lines
    again = askm.ask("And on 10 November?", conn=db, user=user, channel=channel, as_of=AS_OF)
    assert again.notice is None  # a price event is the same for every product: nothing to say about the profile
    new = askm.ask(Q1, conn=db, user=user, channel=channel, as_of=AS_OF)
    assert not new.notice.startswith("What is your product?") and "unfiltered" in new.notice
    set_ = askm.ask("profile mFRR", conn=db, user=user, channel=channel, as_of=AS_OF)
    assert set_.notice.startswith("Profile set: aFRR/mFRR reserves (BSP)")
    assert db.execute("SELECT profile FROM user WHERE id = ?", (user,)).fetchone()[0] == "reserves"
    assert askm.ask("What happened on 9 November?", conn=db, user=user, channel=channel, as_of=AS_OF).notice is None


def test_largest_first_within_a_kind(week, db):  # the 3 shown are the biggest, not the oldest
    big = add(db, "measure", "o2", {"template": "outage", "unit": "TIHANGE 3", "lost_mw": 1030, "start": DAY,
                                    "notice": DAY}, "forced outage", "ods202", published="2026-11-09T17:56:00Z")
    db.commit()
    keys = [i.key for i in shown(db, "storage").items]
    assert keys.index(big) < keys.index(week["outage"])


def test_product_named_in_the_question_filters_that_answer_only(db, week, monkeypatch):  # U7
    fake_llm(monkeypatch, understood("Q1"), understood("Q1"), understood("Q1"), choose=[])
    add(db, "change", "pv", {"template": "change", "change": "capacity_change", "name": "Jemeppe PV", "mw": 41,
                             "old_mw": 60, "fuel": "Solar", "day": DAY}, "capacity", "ods179")  # in storage's dataset
    db.commit()
    storage = "What happened this week that matters for storage?"
    a = askm.ask(storage, conn=db, user="web:v", channel="web", as_of=AS_OF)
    assert a.notice == ('Product read from your question: Storage and new entrants. Reply "profile" and your '
                        "product to keep it.")
    assert a.lines and all(x.why.startswith("Storage and new entrants profile") for x in a.lines[:-1])  # no new BRP
    assert any("Tiny BESS" in x.text for x in a.lines)  # below the 25 MW rule, but storage is what was asked
    assert not any("Jemeppe" in x.text for x in a.lines)  # a PV plant is not storage, named or not
    assert db.execute("SELECT profile FROM user WHERE id = 'web:v'").fetchone()[0] is None
    again = askm.ask(storage, conn=db, user="web:v", channel="web", as_of=AS_OF)
    assert not {x.text for x in again.lines[:-1] if x.why != "already shown to you: not new"} & {
        x.text for x in a.lines[:-1]}  # shown once as new
    rest = askm.ask(Q1, conn=db, user="web:v", channel="web", as_of=AS_OF)  # the other products' news is still new
    assert "unfiltered" in rest.notice and any("Voltra Energy BV" in x.text for x in rest.lines)


def test_each_kind_in_turn_in_the_first_three(week, db):  # h-q1-fr-imbalance: 3 of a kind hid a 559 MW outage
    for n in (2, 3, 4):
        add(db, "change", f"u{n}0", {"template": "change", "change": "new_unit", "name": f"Big BESS {n}", "mw": 100 * n,
                                     "fuel": "Storage", "day": DAY}, "new unit", "ods179")
    db.commit()
    first = [q1._kind(i.facts[0]) for i in shown(db, "storage").items[:3]]
    assert first == ["change", "outage", "change"]


def test_on_the_page_the_product_is_asked_after_the_answer_with_one_tap_each(db, monkeypatch):  # U7, 360 px
    from onrecord.render.text import html_lines

    db.execute("INSERT INTO user (id, channel) VALUES ('web:1', 'web')")
    db.commit()
    fake_llm(monkeypatch, understood("Q1"))
    out = html_lines(askm.ask(Q1, conn=db, user="web:1", as_of=AS_OF))
    assert 'class="notice"' not in out
    assert out.index('class="receipt"') > out.index('profile-pick') > out.index("</ol>")
    assert 'name="q" value="profile storage"' in out


def _eu_news(db, key, published, title="Commission welcomes deal to modernise Europe's grids"):
    fid = add(db, "news", key, {"template": "news", "outlet": "European Commission", "title": title},
              title, published=published)
    db.execute("INSERT INTO story (id, lead_fact_id, first_published, repeats) VALUES (?, ?, ?, 0)",
               (f"s_{key}", fid, published))
    return fid


def test_market_news_is_in_the_week_and_leads_an_eu_question(week, db, monkeypatch):  # 10 Dec: 'what happened in the
    eu = _eu_news(db, "eu1", "2026-11-11T09:00:00Z")  # EU market this week?' answered with Belgian data only
    eu2 = _eu_news(db, "eu2", "2026-11-11T07:00:00Z", title="Parliament votes the grid package")
    db.commit()
    first = [i.key for i in q1.search(db, {"language": "en", "user": None}, AS_OF, None).items[:3]]
    assert eu in first or eu2 in first  # unfiltered: a market story the press filter kept is news of the week
    asked = {"language": "en", "user": None, "question": "What happened in the EU electricity market this week?"}
    items = q1.search(db, asked, AS_OF, None).items
    assert {i.key for i in items[:2]} == {eu, eu2} and items[0].facts[0]["source_title"] == "test"  # news first
    assert {i.key for i in q1.search(db, asked, AS_OF, "reserves").items[:2]} == {eu, eu2}  # whatever the profile


def test_an_old_article_first_read_today_is_not_news_of_the_week(db):  # a new feed's first reading holds weeks of
    _eu_news(db, "old", "2026-10-01T09:00:00Z")  # headlines: published before the period, never new
    db.execute("UPDATE fact SET visible_from = ?", (AS_OF[:10] + "T00:00:00Z",))
    db.commit()
    assert not q1.search(db, {"language": "en", "user": None}, AS_OF, None).items


def test_the_eu_week_answer_keeps_the_format(week, db, monkeypatch):  # three dated, sourced lines, then the offer
    for n in range(4):
        _eu_news(db, f"eu{n}", f"2026-11-1{n}T08:00:00Z", title=f"Commission adopts grid measure {n}")
    db.commit()
    fake_llm(monkeypatch, understood("Q1"))
    a = askm.ask("What happened in the EU electricity market this week?", conn=db, as_of=AS_OF)
    assert a.read and len(a.lines) == 3 and a.brief_available
    assert all(x.source and x.source.url and x.source.published for x in a.lines)
    assert a.lines[0].text.startswith('European Commission: "Commission adopts grid measure')


def _event(db, key, at, price, covered, imbalance=-100.0):
    p = {"template": "event", "day": at[:10], "direction": "shortfall", "sgn": -1, "at": at, "imbalance": imbalance,
         "quality": "Validated", "price": price, "price_at": at, "price_quality": "Validated",
         "level": "top1" if price > 0 else "bottom1", "drivers": {"outages": -264.0, "wind": 0.0, "solar": None,
                                                                   "load": None}, "units": [], "main_driver": "outages",
         "unexplained": 0.0, "covered": covered, "rank": 24 if covered else 900, "deeper_since": "2026-11-01",
         "precedents": []}
    return add(db, "measure", key, p, "imbalance price event", "ods134", published=at)


@pytest.fixture
def spiky(week, db):
    """10 Dec: the reserves and storage readers got the same three bid-set price lines; a 31 Dec deadline was line 8."""
    from tests.test_Q1_next import step
    db.execute("INSERT INTO dossier (id, title, authority) VALUES ('creg_B9999', 'T&C BSP mFRR', 'CREG')")
    ids = {"top": _event(db, "top", "2026-11-11T16:00:00Z", 14400.0, True, -923.0),
           "deadline": step(db, "soon", "2026-12-31", ["reserves"]),
           "spikes": [_event(db, f"s{n}", f"2026-11-0{n + 6}T10:00:00Z", price, False)
                      for n, price in enumerate([1000.0, 780.8, -1000.0])]}
    db.commit()
    return week | ids


def test_bid_set_spikes_are_one_line_after_deadlines_and_news(spiky, db, monkeypatch):
    keys = [i.key for i in shown(db, "reserves").items]
    assert keys == [spiky["top"], spiky["news0"], spiky["outage"], spiky["deadline"], spiky["spikes"][0]]
    merged = shown(db, "reserves").items[-1]
    assert merged.line.text == ("3 other price spikes set by the activated bids, not by a large imbalance, 6 November "
                                "2026 to 8 November 2026; the highest 1,000.00 EUR/MWh on 6 November 2026 at 11:00. "
                                "The lowest -1,000.00 EUR/MWh on 8 November 2026 at 11:00.")
    assert sorted(merged.line.fact_ids) == sorted(spiky["spikes"])  # all three count as shown
    fake_llm(monkeypatch, understood("Q1"), understood("Q1"))
    a = askm.ask(Q1, conn=db, profile="reserves", as_of=AS_OF)
    b = askm.ask(Q1, conn=db, profile="storage", as_of=AS_OF)
    assert [x.text for x in a.lines] != [x.text for x in b.lines]  # two products, two answers
    assert all("-1,000.00" in x.text for x in (a, b) for x in x.lines if spiky["spikes"][0] in x.fact_ids)


def test_the_most_extreme_price_always_shows_marked_if_seen(spiky, db):
    user = "web:seen"
    db.execute("INSERT INTO user (id, channel) VALUES (?, 'web')", (user,))
    db.execute("INSERT INTO seen (user_id, fact_id) VALUES (?, ?)", (user, spiky["top"]))
    db.commit()
    items = q1.search(db, {"language": "en", "user": user}, AS_OF, "clients").items  # no price rule for clients
    assert items[1].key == spiky["top"] and items[1].line.why == "already shown to you: not new"
    fresh = q1.search(db, {"language": "en", "user": None}, AS_OF, "clients").items
    assert fresh[1].key == spiky["top"] and fresh[1].line.why == "the most extreme price of the period"


def test_each_profile_gets_its_news_and_the_market_news_after(week, db):  # VRT, 9 Dec: a pumped storage hill and
    hill = _eu_news(db, "hill", "2026-11-11T09:00:00Z", "Zutendaal gets an energy hill: pumped storage like Coo")
    grid = _eu_news(db, "grid", "2026-11-11T10:00:00Z", "At 12 places the Flemish grid runs up against its limits")
    db.commit()  # the grid's limits reached no profile
    storage = shown(db, "storage")
    keys = [i.key for i in storage.items]
    assert keys.index(hill) < keys.index(grid) and storage.items[keys.index(hill)].line.why == (
        "Storage and new entrants profile: story on your product")
    clients = [i.key for i in shown(db, "clients").items]
    assert grid in clients and hill not in clients


def test_an_empty_press_section_says_where_it_looked(db):
    add(db, "change", "u1", {"template": "change", "change": "new_unit", "name": "Big BESS", "mw": 60,
                             "fuel": "Storage", "day": DAY}, "new unit", "ods179")
    db.execute("INSERT INTO source (name, kind, last_success) VALUES ('press_vrt', 'press', '2026-11-12T10:00:00Z')")
    db.commit()
    extra = [i.line.text for i in shown(db, "storage").extra]
    assert extra[-1].startswith("Nothing new in the press for Storage and new entrants (checked ")
    assert "VRT NWS" in extra[-1] and extra[-1].endswith(", 12 November 2026, 11:00 (Belgian time)).")


def test_the_full_brief_never_opens_on_nothing_new(spiky, db, monkeypatch):  # 10 Dec: 'yes' after a Q1 began with
    fake_llm(monkeypatch, understood("Q1"))  # 'Nothing new': the answer had just marked its three lines as seen
    user = "web:brief"
    db.execute("INSERT INTO user (id, channel, profile) VALUES (?, 'web', 'reserves')", (user,))
    first = askm.ask(Q1, conn=db, user=user, channel="web", as_of=AS_OF)
    brief = askm.ask("yes", conn=db, user=user, channel="web", as_of=AS_OF)
    assert not (brief.notice or "").startswith("Nothing new") and len(brief.lines) > len(first.lines) == 3
    assert brief.lines[0].text == first.lines[0].text and spiky["deadline"] in brief.lines[3].fact_ids


def test_what_the_press_said_about_a_party_is_its_press_items(week, db):  # 10 Dec: 'What did the press say about
    db.execute("INSERT INTO party (id, name, type) VALUES ('p_elia', 'Elia', 'TSO')")  # Elia this week?' got a BRP
    db.execute("INSERT INTO party_alias (alias, party_id) VALUES ('elia', 'p_elia')")  # registration
    grid = _eu_news(db, "grid", "2026-11-11T10:00:00Z", "At 12 places the Flemish grid runs up against its limits")
    db.execute("UPDATE fact SET payload = json_set(payload, '$.parties', json('[\"p_elia\"]')) WHERE id = ?", (grid,))
    named = _eu_news(db, "named", "2026-11-11T11:00:00Z", "Elia publishes its adequacy study")  # classifier missed it
    db.commit()
    asked = {"language": "en", "user": None, "question": "What did the press say about Elia this week?",
             "party": "Elia"}
    assert sorted(i.key for i in q1.search(db, asked, AS_OF, "imbalance").items) == sorted([grid, named])
    none = q1.search(db, {**asked, "party": "Voltra Energy", "question": "Press on Voltra Energy?"}, AS_OF, None)
    assert not none.items and none.extra[0].line.text.startswith("Nothing new in the press for Voltra Energy (checked")


def test_a_draft_decision_is_named_a_draft_in_the_week(db):  # W4, 10 Dec: B3313 'Projet de décision' was a 'decision'
    db.execute("INSERT INTO dossier (id, title, authority) VALUES ('B3313', 'Projet de décision relative au rapport', "
               "'CREG')")
    fid = dbm.add_fact(db, kind="step", key="s1", payload={"template": "step", "step": "decision",
                                                           "date": "2026-10-08"}, source_title="test",
                       url="https://x/s1", published=DAY, visible_from=DAY, dossier_id="B3313", search="decision")
    f = dict(db.execute("SELECT * FROM fact WHERE id = ?", (fid,)).fetchone())
    f["payload"] = {"template": "step", "step": "decision", "date": "2026-10-08"}
    assert "draft decision" in q1.line(db, f, "en").line.text
    db.execute("UPDATE dossier SET title = 'Projet de décision relative aux besoins en flexibilité' WHERE id = 'B3313'")
    assert q1.line(db, f, "en").line.text.startswith("flexibility needs assessment (FNA) report: regulator's draft")
    assert q1.line(db, f, "fr").line.text.startswith("Projet de décision relative aux besoins")  # its own words in FR
