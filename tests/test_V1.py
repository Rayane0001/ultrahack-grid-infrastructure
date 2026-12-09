"""V1: every quote is found word for word in the stored source text, or the line is dropped."""
import json
from pathlib import Path

from onrecord import db as dbm
from onrecord.verify import quote_found, quote_ok

LETTER = Path("proof/positions/txt/B3047__FEBEG.txt")
QUOTE = next(x["quote"] for x in json.loads(Path("proof/positions/ledger.json").read_text(encoding="utf-8"))
             if x["creg_decision"] == "B3047" and x["party"] == "FEBEG" and x["quote_verbatim"])


def test_real_quote_found():
    assert quote_found(QUOTE, LETTER.read_text(encoding="utf-8", errors="ignore"))


def test_one_word_altered_rejected():
    words = QUOTE.split()
    words[len(words) // 2] = "not"
    assert not quote_found(" ".join(words), LETTER.read_text(encoding="utf-8", errors="ignore"))


def test_whitespace_and_hyphenation_normalised():
    text = "Elia should   recon-\n   sider the “activation”\nstrategy."
    assert quote_found('Elia should reconsider the "activation" strategy.', text)
    assert not quote_found("", text)


def test_quote_ok_reads_stored_doc(db):
    db.execute("INSERT INTO doc (id, text) VALUES ('d1', ?)", (LETTER.read_text(encoding="utf-8", errors="ignore"),))
    fid = dbm.add_fact(db, kind="quote", source_title="FEBEG letter", url="u", published="2025-06-01",
                       visible_from="2025-06-01T00:00:00Z", payload={"quote": QUOTE, "doc_id": "d1"}, key="q")
    fact = dbm.visible(db, "2026-01-01T00:00:00Z", "id = ?", (fid,))[0]
    assert quote_ok(db, fact)
    assert not quote_ok(db, {**fact, "payload": {"quote": QUOTE + " Always.", "doc_id": "d1"}})
    assert not quote_ok(db, {**fact, "payload": {"quote": QUOTE, "doc_id": "missing"}})
