"""Dados sintéticos para interfaces e carga compartilhada do perfil integral."""

import os
import shutil
from pathlib import Path

import pytest
from kit import checksums, make_kit, replace

from flowwatch.contracts import Query
from flowwatch.full import load_full
from flowwatch.ingest import load
from flowwatch.service import verify


@pytest.fixture
def local_case(tmp_path):
    data = make_kit(tmp_path)
    client, server = [f"00000000-0000-4000-8000-{i:012d}" for i in (1, 2)]
    for path in data.glob("*.csv"):
        replace(path, ",a,", f",{client},")
        replace(path, ",b,", f",{server},")
    checksums(tmp_path)
    db = tmp_path / "test.duckdb"
    load(data, db)
    return db, Query(client, server, "2026-10", "2026-11", 1)


@pytest.fixture(scope="session")
def _full_root():
    if not os.getenv("FLOWWATCH_KIT_FULL"):
        pytest.skip("Defina FLOWWATCH_KIT_FULL com a raiz do kit da Sprint 02.")
    return Path(os.environ["FLOWWATCH_KIT_FULL"]).resolve(strict=True)


@pytest.fixture(scope="session")
def _loaded_db(_full_root, tmp_path_factory):
    workspace = tmp_path_factory.mktemp("integral")
    root = workspace / "kit"
    (root / "originais").mkdir(parents=True)
    shutil.copyfile(_full_root / "manifesto.csv", root / "manifesto.csv")
    for path in (_full_root / "originais").glob("*.zip"):
        shutil.copyfile(path, root / "originais" / path.name)
    db = workspace / "primeira.duckdb"
    with pytest.MonkeyPatch.context() as environment:
        environment.chdir(workspace)
        environment.delenv("FLOWWATCH_KIT_FULL")
        sources = load_full(root, db)
        assert len(sources) == 4
        verified = verify(db)
        assert verified["rows"] == 5_101_906 and verified["sources"] == sources
    return db


@pytest.fixture
def full_kit(_full_root, monkeypatch, tmp_path):
    # A aplicação só pode usar caminhos explícitos, inclusive nas recargas.
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("FLOWWATCH_KIT_FULL")
    return _full_root


@pytest.fixture
def full_db(_loaded_db, full_kit):
    """Reusar a carga da sessão, com o isolamento de ambiente de cada teste."""
    return _loaded_db
