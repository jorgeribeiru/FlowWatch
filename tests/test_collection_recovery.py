"""Restauração do catálogo e conflitos entre edições ativas e históricas."""

import json
import shutil

import duckdb
import pytest
from support.archives import CALL, CALLS, package
from support.portal import Portal

from flowwatch.collection import sync
from flowwatch.service import verify


@pytest.mark.parametrize("response", ["304", "200", "older", "offline"])
def test_restore_republishes_latest_local_revision(tmp_path, monkeypatch, response):
    db = tmp_path / "base.duckdb"
    backup = tmp_path / "antes.duckdb"
    site = Portal(tmp_path)
    first = site.files[CALLS]
    sync(db, http=site)
    shutil.copyfile(db, backup)
    site.revise(2)
    with monkeypatch.context() as patch:
        patch.setattr("flowwatch.collection._now", lambda: "2026-11-04T03:00:00+00:00")
        original = sync(db, http=site)["rows"][0]["original"]
    if response == "200":
        site.files[CALLS] = site.files[CALLS][0], None
        # Antes da R04 a data ficava somente na fotografia da fonte ativa.
        sync(db, http=site)
        path = tmp_path / "base.duckdb.files/coleta/estado.json"
        state = json.loads(path.read_text(encoding="utf-8"))
        [row] = state["rows"].values()
        for edition in [row["original"], *row["editions"].values()]:
            del edition["collected"]
        path.write_text(json.dumps(state), encoding="utf-8")
    elif response == "older":
        site.files[CALLS] = first
    elif response == "offline":
        site.files.clear()
    shutil.copyfile(backup, db)
    assert verify(db)["rows"] == 1
    result = sync(db, http=site)
    assert result["recovered"] == 1 and not result["failed"]
    assert not result["unchanged"]
    assert result["rows"][0]["version"] == 2
    if response in ("304", "200"):
        assert (result["downloaded_bytes"] == 0) == (response == "304")
    verified = verify(db)
    assert verified["rows"] == 2
    [source] = verified["sources"]
    assert source["coletado_em"] == "2026-11-04"
    assert source["origem"] == original["origin"]
    assert source["sha256"] == original["sha256"]
    again = sync(db, http=site)
    assert again["recovered"] == 0 and again["rows"][0]["version"] == 2
    if response != "offline":
        assert again["unchanged"] == 1
    with duckdb.connect(db, read_only=True) as con:
        assert con.sql("SELECT count(*) FROM revisoes_integrais").fetchone() == (2,)


def test_failed_recovery_keeps_previous_edition_and_rejects_same_version_conflict(tmp_path):
    db = tmp_path / "base.duckdb"
    backup = tmp_path / "antes.duckdb"
    site = Portal(tmp_path)
    sync(db, http=site)
    shutil.copyfile(db, backup)
    site.revise(2)
    latest = sync(db, http=site)["rows"][0]["original"]
    path = tmp_path / "base.duckdb.files" / latest["path"]
    saved = path.read_bytes()
    shutil.copyfile(backup, db)
    path.write_bytes(b"danificado")
    failed = sync(db, http=site)
    assert failed["failed"] == 1 and "recuperação" in failed["rows"][0]["reason"]
    assert verify(db)["rows"] == 1
    path.write_bytes(saved)
    changed = package(tmp_path, [CALL], version=2).split(";")[0]
    site.files[CALLS] = (tmp_path / changed).read_bytes(), '"different"'
    conflict = sync(db, http=site)
    assert conflict["failed"] == 1 and "sem mudança de versão" in conflict["rows"][0]["reason"]
    assert verify(db)["rows"] == 2 and path.read_bytes() == saved


def test_restore_refuses_conflicting_history_before_advancing(tmp_path):
    db = tmp_path / "base.duckdb"
    backup = tmp_path / "antes.duckdb"
    site = Portal(tmp_path)
    old = sync(db, http=site)["rows"][0]["original"]
    shutil.copyfile(db, backup)
    site.revise(2)
    sync(db, http=site)
    shutil.copyfile(backup, db)
    path = tmp_path / "base.duckdb.files/coleta/estado.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    [row] = state["rows"].values()
    row["editions"][old["sha256"]]["sha256"] = "0" * 64
    path.write_text(json.dumps(state), encoding="utf-8")
    result = sync(db, http=site)
    assert result["failed"] == 1 and "Conflito" in result["rows"][0]["reason"]
    assert result["recovered"] == 0 and verify(db)["rows"] == 1


@pytest.mark.parametrize("response", ["conflict", "identical", "unknown_date", "latest"])
def test_restored_catalog_protects_intermediate_editions(tmp_path, monkeypatch, response):
    db = tmp_path / "base.duckdb"
    backup = tmp_path / "v1.duckdb"
    site = Portal(tmp_path)
    for version in (1, 2, 3):
        site.revise(version)
        now = f"2026-11-0{version}T03:00:00+00:00"
        monkeypatch.setattr("flowwatch.collection._now", lambda now=now: now)
        result = sync(db, http=site)
        assert result["changed"] == 1
        if version == 1:
            shutil.copyfile(db, backup)
        if version == 2:
            saved = site.files[CALLS]
            original = result["rows"][0]["original"]
    shutil.copyfile(backup, db)
    monkeypatch.setattr("flowwatch.collection._now", lambda: "2026-11-04T03:00:00+00:00")
    digest = original["sha256"]
    store = tmp_path / "base.duckdb.files"
    if response == "conflict":
        name = package(tmp_path, [CALL], version=2).split(";")[0]
        site.files[CALLS] = (tmp_path / name).read_bytes(), '"other"'
    elif response != "latest":
        site.files[CALLS] = saved
        if response == "unknown_date":
            path = store / "coleta/estado.json"
            state = json.loads(path.read_text(encoding="utf-8"))
            [row] = state["rows"].values()
            del row["editions"][digest]["collected"]
            assert row["active"]["sha256"] == digest
            del row["active"]["collected"]
            path.write_text(json.dumps(state), encoding="utf-8")

    result = sync(db, http=site)
    [row] = result["rows"]
    assert result["recovered"] == 1 and row["version"] == 3
    assert len(row["editions"]) == 3 and row["editions"][digest]["origin"] == original["origin"]
    assert (store / original["path"]).read_bytes() == saved[0]
    expected_date = None if response == "unknown_date" else "2026-11-02"
    assert row["editions"][digest].get("collected") == expected_date
    with duckdb.connect(db, read_only=True) as con:
        versions = con.sql(
            "SELECT sha256, coletado_em FROM revisoes_integrais WHERE versao=2"
        ).fetchall()
    if response == "conflict":
        assert result["failed"] == 1 and not versions
        rejected = store / "coleta/quarentena" / (row["rejected_sha256"] + ".zip")
        assert rejected.read_bytes() == site.files[CALLS][0]
        assert "v2" in rejected.with_suffix(".txt").read_text(encoding="utf-8")
        site.revise(4)
        assert sync(db, http=site)["rows"][0]["version"] == 4
    else:
        assert result["failed"] == 0 and row["last_success"].startswith("2026-11-04")
        assert versions == ([] if response == "latest" else [(digest, expected_date)])
    replay = sync(db, http=site)
    assert not replay["recovered"] and replay["unchanged"] == 1
    assert verify(db)["rows"] == (4 if response == "conflict" else 3)
