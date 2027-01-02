"""Entrada da carga integral e limites de expansão compartilhados com a coleta."""

from pathlib import Path

from .storage import archives, publication
from .storage.artifacts import verify_artifacts as verify_artifacts
from .storage.parquet import has_payment_data as has_payment_data

MEMBER_LIMIT = 16 * 1024**3
EXPANSION_LIMIT = 24 * 1024**3


def check_archive_limits(archive):
    members = archive.infolist()
    if not members or sum(info.file_size for info in members) > EXPANSION_LIMIT:
        raise ValueError("ZIP vazio ou acima do limite de expansão")
    for info in members:
        limit = MEMBER_LIMIT
        if info.filename == "LEIA-ME.txt":
            limit = 1024**2
        elif info.filename.lower().endswith(".csv"):
            limit = 8 * 1024**3
        if info.file_size > limit:
            raise ValueError(f"Membro do ZIP acima do limite: {info.filename}")


def inspect_original(path: Path, filename: str) -> dict:
    """Monta uma linha do manifesto sem descompactar o CSV ou o JSONL."""
    return archives.inspect_original(path, filename, check_archive_limits)


def load_full(root: Path, db: Path, *, collected_at: str | None = None) -> list[dict]:
    """Valida o lote completo antes da troca transacional das partições visíveis."""
    return publication.publish(
        root, db, collected_at=collected_at, check_limits=check_archive_limits
    )
