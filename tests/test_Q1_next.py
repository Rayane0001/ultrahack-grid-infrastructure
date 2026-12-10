"""Q1 (amended): "what's new" ends with what comes next for the profile, the next dated step of a file tagged for
it, as written in its source; none known is said, never a date guessed."""
from onrecord import ask as askm
from onrecord import db as dbm
from tests.fakes import AS_OF, fake_llm, understood
from tests.test_U1_U7_Q1 import Q1, week  # noqa: F401  (fixture)


def step(db, key, date, tags, visible="2026-10-01T12:00:00Z"):
    return dbm.add_fact(db, kind="step", key=key, dossier_id="creg_B9999", tags=tags, source_title="CREG B9999",
                        url="https://creg/B9999.pdf", published=visible, visible_from=visible,
                        payload={"step": "next_step", "date": date, "quote": f"au plus tard le {date}"})


def answer(db, monkeypatch, profile):
    fake_llm(monkeypatch, understood("Q1"))
    return askm.ask(Q1, conn=db, profile=profile, as_of=AS_OF)


def test_next_dated_step_of_a_file_of_the_profile_ends_the_answer(week, db, monkeypatch):  # noqa: F811
    db.execute("INSERT INTO dossier (id, title, authority) VALUES ('creg_B9999', 'mFRR design note', 'CREG')")
    step(db, "past", "2026-11-01", ["reserves"])  # passed: not what comes next
    later, soon = step(db, "later", "2027-03-31", ["reserves"]), step(db, "soon", "2026-12-31", ["reserves"])
    step(db, "other", "2026-11-20", ["storage"])  # another product's file
    db.commit()
    a = answer(db, monkeypatch, "reserves")
    assert len(a.lines) == 3 and a.brief_available is False  # the next step is the third line, not a fourth
    assert a.lines[-1].fact_ids == [soon] and later not in a.lines[-1].fact_ids
    assert a.lines[-1].text == ('Next step on mFRR design note, as written in CREG B9999: "au plus tard le '
                                '2026-12-31" (31 December 2026).')
    assert a.lines[-1].source.url == "https://creg/B9999.pdf"
    assert a.lines[-1].why == "aFRR/mFRR reserves (BSP) profile: next dated step of a file on your product"


def test_none_known_is_said(week, db, monkeypatch):  # noqa: F811
    a = answer(db, monkeypatch, "storage")
    assert a.lines[-1].kind == "absence"
    assert a.lines[-1].text == ("Next step: no dated step ahead is in the record for the files of Storage and new "
                                "entrants.")
    assert [ln.kind for ln in a.lines[:-1]] == ["fact", "fact"]


def test_busy_week_keeps_three_news_lines_and_a_user_sees_it_once(week, db, monkeypatch):  # noqa: F811
    db.execute("INSERT INTO dossier (id, title, authority) VALUES ('creg_B9999', 'mFRR design note', 'CREG')")
    soon = step(db, "soon", "2026-12-31", ["reserves"])
    db.commit()
    fake_llm(monkeypatch, *[understood("Q1")] * 4)
    busy = askm.ask(Q1, conn=db, as_of=AS_OF)  # unfiltered: four new items
    assert len(busy.lines) == 3 and soon not in [f for ln in busy.lines for f in ln.fact_ids] and busy.brief_available
    assert askm.ask(Q1, conn=db, as_of=AS_OF, brief=True).lines[-1].fact_ids == [soon]  # the brief ends with it
    first = askm.ask(Q1, conn=db, user="web:u", channel="web", profile="reserves", as_of=AS_OF)
    again = askm.ask(Q1, conn=db, user="web:u", channel="web", profile="reserves", as_of=AS_OF)
    assert first.lines[-1].fact_ids == [soon] and again.notice.startswith("Nothing new since")  # nothing new: said,
    assert all(ln.why == "already shown to you: not new" for ln in again.lines)  # the week again, each marked so
