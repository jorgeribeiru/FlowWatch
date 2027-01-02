"""Prévia, sincronização e proteções de escrita com transporte simulado."""

import json
import os
import shutil
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import duckdb
import pytest
from support.archives import CALL, CALLS, package
from support.portal import Portal

from flowwatch.collection import _lock, _save, coverage, sync
from flowwatch.portal import HOME
from flowwatch.service import verify


def test_preview_revisions_rollbacks_and_unavailable_month(tmp_path):
    db = tmp_path / "history.duckdb"
    site = Portal(tmp_path)
    plan = sync(db, http=site, preview=True)
    assert plan["files"] == 1 and plan["known_bytes"] == len(site.files[CALLS][0])
    assert plan["free_bytes"] > 0 and not site.requests and not db.exists()
    first = sync(db, http=site)
    assert first["changed"] == 1 and first["rows"][0]["version"] == 1
    replay = sync(db, http=site)
    assert replay["unchanged"] == 1 and replay["downloaded_bytes"] == 0
    assert site.requests[-1][1] == '"v1"'
    site.revise(2)
    updated = sync(db, http=site)
    row = updated["rows"][0]
    assert row["version"] == 2 and len(row["editions"]) == 2
    assert row["validated"] and row["preserved"]
    assert verify(db)["rows"] == 2
    site.revise(3, wrong_type=True)
    failed = sync(db, http=site)
    assert failed["failed"] == 1 and failed["rows"][0]["version"] == 2
    assert failed["downloaded_bytes"] == len(site.files[CALLS][0])
    rejected = failed["rows"][0]["rejected_sha256"]
    assert (
        tmp_path / f"history.duckdb.files/coleta/quarentena/{rejected}.zip"
    ).read_bytes() == site.files[CALLS][0]
    site.fail.add(CALLS)
    failure = sync(db, http=site)["rows"][0]
    assert "404" in failure["reason"] and failure["validated"]
    assert failure["last_success"] == row["last_success"]
    site.files.clear()
    empty = sync(db, http=site)
    assert empty["issues"] and empty["rows"][0]["validated"]
    assert empty["rows"] == [failure]  # O catálogo ilegível não substitui a última tentativa.
    assert verify(db)["rows"] == 2
    site.fail.clear()
    site.revise(3)
    assert sync(db, http=site)["rows"][0]["version"] == 3
    with duckdb.connect(db, read_only=True) as con:
        assert con.sql("SELECT count(*) FROM revisoes_integrais").fetchone() == (3,)


def test_first_rejected_csv_allows_recovery_in_empty_database(tmp_path):
    db = tmp_path / "new.duckdb"
    site = Portal(tmp_path)
    invalid = package(tmp_path, [CALL], header="novo_esquema").split(";")[0]
    site.files[CALLS] = (tmp_path / invalid).read_bytes(), '"broken"'
    failure = sync(db, http=site)
    assert failure["failed"] == 1
    assert not coverage(db)["rows"][0]["validated"]
    site.revise(1)
    assert sync(db, http=site)["rows"][0]["validated"]
    assert verify(db)["rows"] == 1


def test_sync_cannot_replace_demo(local_case, tmp_path):
    db, _ = local_case
    with pytest.raises(ValueError, match="banco integral"):
        sync(db, http=Portal(tmp_path))
    assert verify(db)["rows"] == 16


def test_transient_inventory_lock_and_permanent_failure(tmp_path, monkeypatch):
    path = tmp_path / "estado.json"
    _save(path, {"revision": 1})
    replace = Path.replace
    attempts = []

    def blocked(source, target):
        attempts.append(target)
        if len(attempts) != 3:
            raise PermissionError
        return replace(source, target)

    monkeypatch.setattr(Path, "replace", blocked)
    delays = []
    monkeypatch.setattr("flowwatch.collection.time.sleep", delays.append)
    _save(path, {"revision": 2})
    with pytest.raises(PermissionError):
        _save(path, {"revision": 3})
    assert attempts == [path] * 7
    assert delays == [0.05, 0.15, 0.05, 0.15, 0.3]
    assert json.loads(path.read_text(encoding="utf-8")) == {"revision": 2}


def test_locks_scope_and_disk_guard(tmp_path, monkeypatch):
    db = tmp_path / "db"
    site = Portal(tmp_path)
    with _lock(tmp_path / "db.files" / "coleta"), pytest.raises(ValueError, match="andamento"):
        sync(db, http=site)
    with pytest.raises(ValueError, match="invertido"):
        sync(db, http=site, start="2026-11", end="2026-10")
    monkeypatch.setattr("flowwatch.collection.RESERVE", 10**20)
    assert "Espaço insuficiente" in sync(db, http=site)["rows"][0]["reason"]
    assert not site.requests


def test_conversion_rechecks_reserve_after_unknown_size_download(tmp_path, monkeypatch):
    db = tmp_path / "db"
    site = Portal(tmp_path)
    monkeypatch.setattr(site, "probe", lambda url: {"size": None})
    monkeypatch.setattr("flowwatch.collection.RESERVE", 10**12)
    monkeypatch.setattr(shutil, "disk_usage", lambda path: SimpleNamespace(free=10**12))

    result = sync(db, http=site)

    assert result["downloaded_bytes"] == len(site.files[CALLS][0])
    assert result["failed"] == 1 and not db.exists()
    assert "Espaço insuficiente para converter" in result["rows"][0]["reason"]


@pytest.mark.real
@pytest.mark.full
def test_offline_history_with_real_archives(tmp_path):
    """Transporte simulado, bytes reais. Nenhum acesso HTTP ou arquivo de controle."""
    if not os.getenv("FLOWWATCH_KIT_FULL"):
        pytest.skip("Defina FLOWWATCH_KIT_FULL para usar os quatro originais.")
    originals = Path(os.environ["FLOWWATCH_KIT_FULL"]) / "originais"

    class LocalPortal:
        def page(self, url):
            month = "2026-11" if url == HOME else "2026-10"
            return (
                f'<select name="mes"><option selected value="{month}"></option>'
                '<option value="2026-10"></option></select>'
                + "".join(
                    f'<a href="/arquivos/{p.name}">ZIP</a>' for p in originals.glob(month + "*.zip")
                )
            )

        def probe(self, url):
            path = originals / Path(urlsplit(url).path).name
            return dict(size=path.stat().st_size, etag=None, modified=None)

        def download(self, url, part, *, etag=None):
            shutil.copyfile(originals / Path(urlsplit(url).path).name, part)
            return {**self.probe(url), "unchanged": False}

    db = tmp_path / "offline.duckdb"
    site = LocalPortal()
    preview = sync(db, http=site, preview=True)
    backup = tmp_path / "outubro.duckdb"
    assert sync(db, http=site, end="2026-10")["changed"] == 2
    shutil.copyfile(db, backup)
    first = sync(db, http=site)
    assert preview["files"] == 4 and first["changed"] == first["unchanged"] == 2
    assert preview["known_bytes"] == first["downloaded_bytes"] == 92_774_338
    assert all(r["validated"] and r["preserved"] and r["indicators"] for r in first["rows"])
    assert verify(db)["rows"] == 5_101_906
    replay = sync(db, http=site)
    assert replay["unchanged"] == 4 and not replay["changed"]
    assert all(len(r["editions"]) == 1 for r in replay["rows"])
    expected = verify(db)
    assert expected["rows"] == 5_101_906
    shutil.copyfile(backup, db)
    recovered = sync(db, http=site)
    assert recovered["recovered"] == 2 and not recovered["failed"]
    assert verify(db) == expected
    assert sync(db, http=site)["unchanged"] == 4
    with duckdb.connect(db, read_only=True) as con:
        assert con.sql("SELECT count(*) FROM revisoes_integrais").fetchone() == (4,)
