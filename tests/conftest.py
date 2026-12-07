import pytest

from onrecord import db as dbm


@pytest.fixture(autouse=True)
def offline_env(monkeypatch, tmp_path):
    monkeypatch.setenv("ONRECORD_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("ONRECORD_LLM", "replay")
    from onrecord import config

    for var in {v for vs in config.FEATURES.values() for v in vs} - {"ONRECORD_LLM"}:  # .env secrets: never in tests
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def db(tmp_path):
    conn = dbm.connect(str(tmp_path / "test.db"))
    yield conn
    conn.close()


@pytest.fixture(scope="session")
def elia_db_path(tmp_path_factory):
    """All recorded Elia slices (tests/fixtures/elia), loaded once as history."""
    from pathlib import Path

    from onrecord.collect import elia

    path = str(tmp_path_factory.mktemp("elia") / "elia.db")
    conn = dbm.connect(path)
    for f in sorted((Path(__file__).parent / "fixtures/elia").glob("*.csv.gz")):
        elia.load_fixture(conn, f.name.split(".")[0], f)
    conn.close()
    return path


@pytest.fixture
def elia_db(elia_db_path, tmp_path):
    """A private copy of the Elia fixture database, safe to write to."""
    import shutil

    path = str(tmp_path / "elia.db")
    shutil.copy(elia_db_path, path)
    conn = dbm.connect(path)
    yield conn
    conn.close()
