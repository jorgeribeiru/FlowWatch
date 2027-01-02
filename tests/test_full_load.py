"""Recarga, reconstrução e conferência do inventário integral."""

import duckdb
import pytest
from support.integral import control

from flowwatch.catalog import query_catalog
from flowwatch.full import load_full
from flowwatch.service import verify

pytestmark = [pytest.mark.real, pytest.mark.full]


def test_full_replay_and_independent_rebuild(full_db, full_kit):
    expected = {
        (
            r["conjunto"],
            r["mes"],
            int(r["versao"]),
            int(r["linhas"]),
            r["arquivo_zip"],
            r["sha256_zip"],
            r["sha256_csv"],
            r["origem"],
        )
        for r in control(full_kit, "particoes.csv")
    }
    root = full_db.parent / "kit"
    assert {p.name for p in root.iterdir()} == {"manifesto.csv", "originais"}
    with duckdb.connect(full_db, read_only=True) as con:
        first = query_catalog(con, "coverage", {})
    initial = verify(full_db)["sources"]
    for db in (full_db, full_db.parent / "reconstruida.duckdb"):
        sources = load_full(root, db)
        assert sources == initial
        assert len(sources) == len(expected) == 4
        assert {
            (
                s["kind"],
                s["mes"],
                s["versao"],
                s["linhas"],
                s["arquivo"],
                s["sha256"],
                s["sha256_csv"],
                s["origem"],
            )
            for s in sources
        } == expected
        assert all(s["cobertura"] == "integral" for s in sources)
        assert all(s["cliente_id"] is s["servidor_id"] is None for s in sources)
        assert verify(db)["rows"] == 5_101_906
        with duckdb.connect(db, read_only=True) as con:
            assert con.sql("SELECT count(*) FROM funil").fetchone() == (127_464,)
            assert con.sql("SELECT count(*) FROM chamadas").fetchone() == (4_974_442,)
            assert query_catalog(con, "coverage", {}) == first


def test_full_inventory_and_valid_calls(full_db, full_kit):
    expected = {
        (r["mes"], r["conjunto"], int(r["versao"]), r["grupo"]): (
            int(r["linhas"]),
            int(r["pares_distintos"]),
            int(r["chamadas_validas"]) if r["chamadas_validas"] else None,
        )
        for r in control(full_kit, "grupos.csv")
    }
    with duckdb.connect(full_db, read_only=True) as con:
        groups = query_catalog(con, "coverage", {})
        stages = query_catalog(con, "stages", {})
        volumes = query_catalog(con, "volumes", {})
    assert len(groups) == len(expected) == 16
    assert {
        (r["mes"], r["conjunto"], r["versao"], r["grupo"]): (
            r["linhas"],
            r["pares_distintos"],
            r["chamadas_validas"],
        )
        for r in groups
    } == expected
    for (month, kind, _, group), (count, _, valid) in expected.items():
        if kind == "funil":
            rows = [r for r in stages if r["mes"] == month and r["fluxo"] == group]
        else:
            rows = [r for r in volumes if r["mes"] == month and r["base"] == group]
            assert sum(r["validas"] for r in rows) == valid
        assert sum(r["linhas"] for r in rows) == count
    assert sum(r["chamadas"] for r in volumes) == 119_674_689_228
    assert sum(r["erros_cliente"] for r in volumes) == 1_788_559_226
    assert sum(r["sucessos"] for r in volumes) == 117_586_421_103
    assert sum(r["falhas"] for r in volumes) == 299_708_899
