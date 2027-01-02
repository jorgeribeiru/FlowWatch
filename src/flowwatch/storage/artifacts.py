"""Em disco, um diretório por banco e um caminho por edição verificada."""

import csv
import hashlib
import zipfile
import zlib
from pathlib import Path
from uuid import uuid4

import duckdb

from . import sources
from .profiles import profile

STORAGE_ERRORS = (
    ValueError,
    TypeError,
    OSError,
    csv.Error,
    duckdb.Error,
    zipfile.BadZipFile,
    zlib.error,
    RuntimeError,
    EOFError,
)


def store_path(db: Path) -> Path:
    return Path(str(db.resolve()) + ".files")


def file_hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_artifacts(con: duckdb.DuckDBPyConnection, db: Path) -> None:
    """Conferir cada partição ativa, inclusive as ausentes do lote atual."""
    if profile(con) != "integral":
        return
    store = store_path(db)
    for source in sources(con):
        try:
            original = store / source["bronze"]
            if file_hash(original) != source["sha256"]:
                raise ValueError("SHA-256 do ZIP divergente")
            if file_hash(store / source["parquet"]) != source["sha256_parquet"]:
                raise ValueError("SHA-256 do Parquet divergente")
            # O ZIP conferido pelo hash é a referência para o dicionário extraído.
            with zipfile.ZipFile(original) as archive:
                dictionary = archive.read("LEIA-ME.txt")
            with (store / source["dicionario"]).open("rb") as stream:
                if stream.read(len(dictionary) + 1) != dictionary:
                    raise ValueError("Dicionário local alterado")
        except STORAGE_ERRORS as exc:
            raise ValueError(
                f"Integridade comprometida em {source['arquivo']} v{source['versao']}: {exc}"
            ) from exc


def quarantine_original(store, work, filename, error):
    if (work / "original.zip").is_file():
        quarantine = store / "quarentena" / uuid4().hex
        quarantine.mkdir(parents=True)
        (work / "original.zip").rename(quarantine / "original.zip")
        (quarantine / "motivo.txt").write_text(f"{filename}\n{error}", encoding="utf-8")


def publish_files(files):
    for src, dest in files.items():
        dest.parent.mkdir(parents=True, exist_ok=True)
        # Uma falha antes do commit pode ter deixado um artefato sem publicação.
        if dest.exists():
            if file_hash(dest) != file_hash(src):
                raise ValueError(f"Conflito de conteúdo em {dest.name}")
        else:
            src.rename(dest)
