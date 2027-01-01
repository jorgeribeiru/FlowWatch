import duckdb
import pytest

from flowwatch.ingest import load
from flowwatch.profiles import ensure_profile, profile
from flowwatch.service import investigate


def test_sprint_one_legacy_db_remains_partial(local_case):
    db, q = local_case
    with duckdb.connect(db) as con:
        con.execute("DROP TABLE flowwatch_profile")
        assert profile(con) == "demo"
        with pytest.raises(ValueError, match="Perfil incompatível"):
            ensure_profile(con, "integral")
    assert investigate(db, q)["profile"] == "demo"
    load(db.parent / "entrada", db)
    with duckdb.connect(db) as con:
        assert profile(con) == "demo"


def test_demo_cannot_initialize_over_full_database(tmp_path):
    db = tmp_path / "integral.duckdb"
    with duckdb.connect(db) as con:
        ensure_profile(con, "integral")
    with pytest.raises(ValueError, match="Perfil incompatível"):
        load(tmp_path, db)
    with duckdb.connect(db) as con:
        assert profile(con) == "integral"
        assert con.execute("SHOW TABLES").fetchall() == [("flowwatch_profile",)]
