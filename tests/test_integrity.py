"""Integridade física do perfil integral e inspeção dos originais recebidos."""

from zipfile import ZipFile

import duckdb
import pytest
from test_full import CALL, CALLS, FINISH, FUNNEL, PAYMENT, manifest, package

from flowwatch import full
from flowwatch.ingest import sources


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
