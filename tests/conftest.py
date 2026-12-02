import pytest

from onrecord import db as dbm


@pytest.fixture(autouse=True)
def offline_env(monkeypatch, tmp_path):
    monkeypatch.setenv("ONRECORD_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("ONRECORD_LLM", "replay")


@pytest.fixture
def db(tmp_path):
    conn = dbm.connect(str(tmp_path / "test.db"))
    yield conn
    conn.close()
