"""Integridade física do perfil integral e inspeção dos originais recebidos."""

from io import BytesIO
from zipfile import ZipFile

import duckdb
import pytest
from support.archives import CALL, CALLS, FINISH, FUNNEL, PAYMENT, manifest, package
from support.portal import Portal

from flowwatch import full
from flowwatch.collection import sync
from flowwatch.ingest import sources


@pytest.mark.parametrize("automatic", [True, False])
def test_reject_damaged_jsonl_even_with_matching_zip_hash(tmp_path, automatic):
    db = tmp_path / "db"
    site = Portal(tmp_path)
    assert sync(db, http=site)["changed"] == 1
    site.revise(2)
    data, etag = site.files[CALLS]
    with ZipFile(BytesIO(data)) as archive:
        member = next(name for name in archive.namelist() if name.endswith(".jsonl"))
        body = archive.read(member)
    assert data.count(body) == 1
    damaged = data.replace(body, bytes([body[0] ^ 1]) + body[1:])
    with ZipFile(BytesIO(damaged)) as archive:
        assert archive.testzip() == member
    if automatic:
        site.files[CALLS] = damaged, etag
        result = sync(db, http=site)
        assert result["failed"] == 1 and "CRC" in result["rows"][0]["reason"]
        assert result["downloaded_bytes"] == len(damaged)
    else:
        path = next((tmp_path / "originais").glob("*.zip"))
        path.write_bytes(damaged)
        manifest(tmp_path, ";".join(map(str, full.inspect_original(path, path.name).values())))
        with pytest.raises(ValueError, match="CRC"):
            full.load_full(tmp_path, db)
    [quarantined] = (tmp_path / "db.files").glob("quarentena/*/original.zip")
    assert quarantined.read_bytes() == damaged
    assert member in quarantined.with_name("motivo.txt").read_text(encoding="utf-8")
    with duckdb.connect(db, read_only=True) as con:
        assert con.sql("SELECT versao FROM revisoes_integrais").fetchall() == [(1,)]
        full.verify_artifacts(con, db)


@pytest.mark.parametrize("limit", ["MEMBER_LIMIT", "EXPANSION_LIMIT"])
def test_check_limits_before_opening_dictionary(tmp_path, monkeypatch, limit):
    path = tmp_path / package(tmp_path, [CALL]).split(";")[0]
    monkeypatch.setattr(full, limit, 1)
    monkeypatch.setattr(ZipFile, "open", lambda *_: pytest.fail("Leitura antes dos limites"))
    with pytest.raises(ValueError, match="acima do limite"):
        full.inspect_original(path, path.name)


@pytest.mark.parametrize("limit", ["MEMBER_LIMIT", "EXPANSION_LIMIT"])
def test_limits_also_apply_during_import_and_archive_preservation(tmp_path, monkeypatch, limit):
    db = tmp_path / "db"
    site = Portal(tmp_path)
    original = site.files[CALLS]
    site.files = {"consentimentos": original}
    path = next((tmp_path / "originais").glob("*.zip"))
    manifest(tmp_path, ";".join(map(str, full.inspect_original(path, path.name).values())))
    monkeypatch.setattr(full, limit, 1)
    with pytest.raises(ValueError, match="acima do limite"):
        full.load_full(tmp_path, db)
    [quarantined] = (tmp_path / "db.files/quarentena").glob("*/original.zip")
    assert quarantined.read_bytes() == original[0]
    result = sync(db, http=site)
    assert result["failed"] == 1 and "acima do limite" in result["rows"][0]["reason"]
    assert not result["rows"][0]["preserved"]


@pytest.mark.parametrize("artifact", ["parquet", "bronze", "dicionario"])
def test_inherited_revision_must_be_intact_before_publishing(tmp_path, artifact):
    db = tmp_path / "db"
    manifest(tmp_path, package(tmp_path, [CALL]))
    original = full.load_full(tmp_path, db)
    path = tmp_path / "db.files" / original[0][artifact]
    intact = path.read_bytes()
    if artifact == "parquet":
        changed = tmp_path / "changed.parquet"
        with duckdb.connect() as con:
            con.execute(
                "COPY (SELECT * REPLACE (1::BIGINT AS chamadas) FROM read_parquet($src)) TO $dst",
                dict(src=str(path), dst=str(changed)),
            )
        changed.replace(path)
        with duckdb.connect(db, read_only=True) as con:
            assert con.sql("SELECT count(*), sum(chamadas) FROM chamadas").fetchone() == (1, 1)
    elif artifact == "bronze":
        path.unlink()
    else:
        path.write_text("Dicionário trocado", encoding="utf-8")

    manifest(tmp_path, package(tmp_path, [PAYMENT, FINISH], kind=FUNNEL))
    with pytest.raises(ValueError, match="Integridade"):
        full.load_full(tmp_path, db)
    with duckdb.connect(db, read_only=True) as con:
        assert sources(con) == original
        assert con.sql("SELECT count(*) FROM funil").fetchone() == (0,)
        with pytest.raises(ValueError, match="Integridade"):
            full.verify_artifacts(con, db)
    path.write_bytes(intact)
    assert len(full.load_full(tmp_path, db)) == 2


@pytest.mark.parametrize("kind,rows", [(CALLS, [CALL]), (FUNNEL, [PAYMENT, FINISH])])
def test_inspect_original_returns_manifest_without_reading_csv(tmp_path, kind, rows, monkeypatch):
    expected = package(tmp_path, rows, kind=kind)
    path = tmp_path / expected.split(";")[0]
    read = ZipFile.open

    def only_dictionary(self, name, *args, **kwargs):
        assert name == "LEIA-ME.txt"
        return read(self, name, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(ZipFile, "open", only_dictionary)
        info = full.inspect_original(path, path.name)
    assert ";".join(map(str, info.values())) == expected
    manifest(tmp_path, expected)
    db = tmp_path / "db"
    full.load_full(tmp_path, db)
    with duckdb.connect(db, read_only=True) as con:
        full.verify_artifacts(con, db)


def test_inspect_rejects_unsafe_members_and_mismatched_edition(tmp_path):
    path = tmp_path / package(tmp_path, [CALL]).split(";")[0]
    for invalid in ("../" + path.name, path.name.replace("10_", "11_"), "2026-10_outro.zip"):
        with pytest.raises(ValueError):
            full.inspect_original(path, invalid)
    for option in ("extra", "wrong_type"):
        package(tmp_path, [CALL], **{option: True})
        with pytest.raises(ValueError):
            full.inspect_original(path, path.name)
    with ZipFile(path, "w") as archive:
        archive.writestr(path.stem + ".csv", "")
        archive.writestr(path.stem + ".jsonl", "")
        archive.writestr("LEIA-ME.txt", b"x" * (1024**2 + 1))
    with pytest.raises(ValueError, match="acima do limite"):
        full.inspect_original(path, path.name)
    path.write_bytes(b"indisponivel")
    with pytest.raises(ValueError):
        full.inspect_original(path, path.name)
