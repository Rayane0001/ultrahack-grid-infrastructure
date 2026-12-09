"""S1: the command line runs the same chain the tests and the daily question set use."""
import json

from fakes import AS_OF, fake_handler, fake_llm, understood

from onrecord import cli
from onrecord import db as dbm


def test_ask_prints_answer_and_json(monkeypatch, capsys, tmp_path):
    db = dbm.connect()  # the CLI opens the database named by ONRECORD_DB (a temporary one in tests)
    rows = fake_handler(monkeypatch, db, 2)
    db.commit()
    fake_llm(monkeypatch, understood(), understood())
    assert cli.main(["ask", "What happened on 9 November?", "--as-of", AS_OF]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Read as: ") and "\nWhat is your product?" in out and "\n1. FACT" in out  # F14 first
    assert "Receipt:" in out and "[Elia Open Data ods202" in out
    cli.main(["ask", "What happened on 9 November?", "--as-of", AS_OF, "--json", "--user", "cli:other"])
    d = json.loads(capsys.readouterr().out)
    assert d["type"] == "Q2" and [line["fact_ids"][0] for line in d["lines"]] == [r["id"] for r in rows]
