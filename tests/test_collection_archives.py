"""Preservação, competência e versão de originais sem interpretador."""

import hashlib
from zipfile import ZipFile

import pytest
from support.archives import CALLS
from support.portal import Portal

from flowwatch.collection import coverage, sync


def test_unknown_dataset_preserved_despite_another_failure(tmp_path):
    db = tmp_path / "collection.duckdb"
    site = Portal(tmp_path)
    site.fail.add(CALLS)
    other = tmp_path / "other.zip"
    with ZipFile(other, "w") as z:
        z.writestr("LEIA-ME.txt", "Versão do arquivo 7\nDados até 2026-10-15")
        z.writestr("dados.csv", "a,b")
    site.files["outro"] = (other.read_bytes(), None)
    first = sync(db, http=site)
    assert first["failed"] == first["changed"] == 1
    row = coverage(db, dataset="outro")["rows"][0]
    assert row["status"] == "preserved" and row["version"] == 7
    assert row["preserved"] and not row["validated"] and not row["indicators"]
    assert row["dados_ate"] == "2026-10-15" and row["last_success"]
    again = sync(db, http=site, dataset="outro")
    assert again["unchanged"] == 1 and again["downloaded_bytes"] == other.stat().st_size
    assert len(list(tmp_path.glob("*.files/coleta/originais/*.zip"))) == 1
    (tmp_path / "collection.duckdb.files" / row["original"]["path"]).unlink()
    missing = coverage(db, dataset="outro")["rows"][0]
    assert missing["status"] == "failed" and not missing["preserved"]
    assert sync(db, http=site, dataset="outro")["rows"][0]["preserved"]
    site.fail.clear()
    sync(db, http=site, dataset=CALLS)
    assert len(coverage(db)["rows"]) == 2
    assert coverage(db, start="2026-11")["rows"] == []


@pytest.mark.parametrize("name", ["consentimentos", "chamadas-de-apis"])
def test_institutional_archives_are_versioned_without_enabling_metrics(tmp_path, name):
    db = tmp_path / "family.duckdb"
    site = Portal(tmp_path)
    site.files.clear()
    path = tmp_path / "original.zip"

    def receive(version, day):
        dictionary = f"Versão do arquivo {version}\nDados até 2026-10-{day}"
        with ZipFile(path, "w") as archive:
            archive.writestr("LEIA-ME.txt", dictionary)
        site.files[name] = path.read_bytes(), None
        return sync(db, http=site), hashlib.sha256(dictionary.encode()).hexdigest()

    result, digest = receive(1, 12)
    [row] = result["rows"]
    assert row["preserved"] and not row["validated"] and not row["indicators"]
    assert row["original"]["dictionary_sha256"] == digest
    assert row["original"]["reference_month"] is None
    assert row["methodology"]["partial"]
    assert sync(db, http=site)["unchanged"] == 1
    rejected, _ = receive(1, 17)
    assert rejected["failed"] == 1 and len(rejected["rows"][0]["editions"]) == 1
    revised, _ = receive(2, 30)
    [latest] = revised["rows"]
    assert len(latest["editions"]) == 2 and latest["version"] == 2
    assert all(edition["preserved"] for edition in latest["editions"].values())
    method = latest["methodology"]
    if name == "consentimentos":
        assert method["aggregation"] == "snapshot" and not method["partial"]
        assert (method["window_start"], method["window_end"]) == ("2026-09-26", "2026-10-30")
    else:
        assert method["aggregation"] == "sum_single_role" and method["partial"]
        assert (method["window_start"], method["window_end"]) == ("2026-10-01", "2026-10-31")
    assert not db.exists()


@pytest.mark.parametrize("name", ["consentimentos", "chamadas-de-apis"])
@pytest.mark.parametrize("prior", [False, True])
def test_reference_month_checked_before_reserving_version(tmp_path, monkeypatch, name, prior):
    db = tmp_path / "month.duckdb"
    store = tmp_path / "month.duckdb.files"
    site = Portal(tmp_path)
    path = tmp_path / "edition.zip"

    def offer(version, reference, until=""):
        with ZipFile(path, "w") as archive:
            archive.writestr(
                "LEIA-ME.txt",
                f"Mês de referência  {reference} (31 dias)\nVersão do arquivo {version}\n{until}",
            )
            archive.writestr("dados.csv", "data\n")
        data = path.read_bytes()
        site.files = {name: (data, None)}
        return data, hashlib.sha256(data).hexdigest()

    if prior:
        with monkeypatch.context() as patch:
            patch.setattr("flowwatch.collection._now", lambda: "2026-10-01T12:00:00+00:00")
            first, digest = offer(1, "2026-10", "Dados até 2026-09-30")
            [before] = sync(db, http=site)["rows"]
            assert before["version"] == 1 and before["methodology"]["partial"]

    version = 2 if prior else 1
    wrong, rejected = offer(version, "2026-11", "Dados até 2026-11-30" if prior else "")
    [bad] = sync(db, http=site)["rows"]
    assert bad["status"] == "failed" and bad["rejected_sha256"] == rejected
    quarantine = store / "coleta" / "quarentena" / f"{rejected}.zip"
    assert quarantine.read_bytes() == wrong
    assert quarantine.with_suffix(".txt").read_text(encoding="utf-8") == bad["reason"]
    assert "2026-10" in bad["reason"] and "2026-11" in bad["reason"]
    if prior:
        assert bad["editions"] == before["editions"] and bad["original"] == before["original"]
        assert bad["last_success"] == before["last_success"]
    else:
        assert not bad.get("editions") and bad["methodology"]["partial"] is None

    correct, accepted = offer(version, "2026-10", "Dados até 2026-10-30")
    [row] = sync(db, http=site)["rows"]
    assert row["version"] == version and row["status"] == "preserved"
    assert row["original"]["reference_month"] == "2026-10"
    assert row["methodology"]["partial"] == (name == "chamadas-de-apis")
    assert not row["indicators"] and not row["validated"]
    assert sync(db, http=site)["unchanged"] == 1
    [saved] = coverage(db)["rows"]
    assert set(saved["editions"]) == ({digest, accepted} if prior else {accepted})
    assert (store / saved["original"]["path"]).read_bytes() == correct
    if prior:
        assert (store / saved["editions"][digest]["path"]).read_bytes() == first
        assert saved["editions"][digest]["collected"] == "2026-10-01"
