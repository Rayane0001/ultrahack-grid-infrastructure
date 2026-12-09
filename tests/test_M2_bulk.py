"""M2 at scale (`onrecord eval --bulk`): the line audit catches what it must, the generated traps pass offline."""
from fakes import AS_OF, facts

from onrecord.answer import Answer, Line, Receipt, Searched, Source
from onrecord.evals import bulk


def answer(db, line: Line, as_of=AS_OF) -> list[str]:
    return bulk.audit(db, Answer("Q2", "en", as_of, [line], Searched([], "", "", 0), Receipt()), [])


def test_audit_flags_bad_lines(db):
    f = facts(db, 1)[0]
    src = Source(f["source_title"], f["url"], f["published"], f["first_seen"])
    good = Line("fact", "Unit loss 100 MW", [f["id"]], src)
    assert answer(db, good) == []
    assert "after as_of" in answer(db, good, as_of="2026-11-01T00:00:00Z")[0]
    assert "not its fact's source" in answer(db, Line("fact", "x", [f["id"]], Source("t", "https://other", "2026-11-09",
                                                                                         "2026-11-09")))[0]
    assert "no source link" in answer(db, Line("fact", "x", [f["id"]]))[0]
    assert "not in the record" in answer(db, Line("fact", "x", ["f_missing"], src))[0]
    assert "names a person" in answer(db, Line("absence", "Mr. Peeters said so"))[0]


def test_proven_rate_is_a_lower_bound():
    assert bulk.low(100, 100) < 0.97 and bulk.low(3000, 3000) > 0.998 and bulk.floor1(99.96) == "99.9"


def test_generated_traps_pass_offline(db):
    cs = [c for c in bulk.cases(db, AS_OF) if c["family"] != "trap-quiet-day"]  # needs price tables (test_Q2 has them)
    assert {"trap-person", "trap-no-such-file", "trap-unknown-firm", "q1-week"} <= {c["family"] for c in cs}
    by, failures = bulk.measure(db, [(c, False) for c in cs])
    assert sum(b["n"] for b in by.values()) == len(cs) and failures == []


def test_bench_groups_by_kind_and_split():
    from onrecord.evals import bench

    assert [bench.kind(i) for i in ("h-q2-en-jan25", "x-trap-future", "q5-nl-brp", "h-t-en-sure")] == \
        ["Price events", "Traps", "Who supports, who opposes", "Are you sure?"]
    card = bench.scorecard({"dev": [{"id": "h-q2-a", "outcome": "right"}, {"id": "h-t-b", "outcome": "wrong"}],
                            "holdout": [{"id": "h-q2-c", "outcome": "honest"}]})
    assert card["ALL"] == {"dev": {"right": 1, "honest": 0, "wrong": 1},
                           "holdout": {"right": 0, "honest": 1, "wrong": 0}}
    assert card["Price events"]["holdout"]["honest"] == 1
