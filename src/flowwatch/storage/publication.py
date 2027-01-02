"""Ingestão integral de edições oficiais. O catálogo DuckDB controla a publicação."""

import shutil
import tempfile
from datetime import date
from pathlib import Path

import duckdb

from . import archives, schema, sources
from .artifacts import (
    STORAGE_ERRORS,
    file_hash,
    publish_files,
    quarantine_original,
    store_path,
    verify_artifacts,
)
from .parquet import has_payment_data, publish_views, write_partition
from .profiles import ensure_profile


def _prepare(con, root, store, work, meta, check_limits):
    original = work / "original.zip"
    source = root / meta["arquivo"]
    if not source.resolve().is_relative_to(root.resolve()):
        raise ValueError("Arquivo fora do kit")
    shutil.copyfile(source, original)
    if file_hash(original) != meta["sha256"]:
        raise ValueError("SHA-256 do ZIP divergente")
    if meta["origem"] != archives.ORIGIN + Path(meta["arquivo"]).name:
        raise ValueError("Origem inválida")
    previous = con.execute(
        """SELECT sha256, linhas, gerado_em
           FROM revisoes_integrais WHERE kind=? AND mes=? AND versao=?""",
        [meta["kind"], meta["mes"], meta["versao"]],
    ).fetchone()
    if previous:
        if previous != (meta["sha256"], meta["linhas"], meta["gerado_em"]):
            raise ValueError("Conteúdo alterado sem mudança de versão")
        return {}
    archives.extract(work, meta, check_limits)
    write_partition(con, work, meta)
    revision = f"{meta['kind']}/{meta['mes']}/v{meta['versao']}-{meta['sha256'][:16]}"
    meta.update(
        bytes=original.stat().st_size,
        bronze=f"bronze/{revision}/original.zip",
        dicionario=f"bronze/{revision}/LEIA-ME.txt",
        parquet=f"silver/{revision}.parquet",
    )
    con.execute(
        f"INSERT INTO revisoes_integrais ({','.join(meta)}) VALUES ({','.join('?' for _ in meta)})",
        list(meta.values()),
    )
    return {
        original: store / meta["bronze"],
        work / "LEIA-ME.txt": store / meta["dicionario"],
        work / "dados.parquet": store / meta["parquet"],
    }


def _publish_metadata(con, store, active):
    # Os dicionários já foram conferidos contra os originais desta transação.
    for source in active:
        if source["kind"] != "chamadas":
            continue
        text = (store / source["dicionario"]).read_text(encoding="utf-8-sig")
        for base, values in archives.network_totals(text).items():
            con.execute(
                "INSERT OR IGNORE INTO referencias_rede VALUES (?, ?, ?, ?, ?, ?, ?)",
                [source["mes"], source["versao"], source["sha256"], base, *values],
            )
    # Incluir partições legadas na primeira carga após a atualização.
    for kind, month, version, digest, parquet in con.sql("""
                    SELECT kind, mes, versao, sha256, parquet FROM fontes_ativas
                    ANTI JOIN indicadores_revisao USING (kind, mes, versao, sha256)
                """).fetchall():
        payment = has_payment_data(con, kind, store / parquet)
        con.execute(
            "INSERT INTO indicadores_revisao VALUES (?, ?, ?, ?, ?)",
            [kind, month, version, digest, payment],
        )


def publish(root: Path, db: Path, *, collected_at: str | None, check_limits) -> list[dict]:
    """Valida o lote completo antes da troca transacional das partições visíveis."""
    store = store_path(db)
    try:
        if (
            collected_at is not None
            and date.fromisoformat(collected_at).isoformat() != collected_at
        ):
            raise ValueError("Data de coleta inválida")
        db.parent.mkdir(parents=True, exist_ok=True)
        with duckdb.connect(db) as con:
            con.begin()
            ensure_profile(con, "integral")
            con.execute("SET memory_limit='256MB'")
            con.execute("SET threads=1")
            con.execute(schema("full.sql"))
            # Conferir as fontes herdadas uma vez. _prepare valida as novas edições.
            verify_artifacts(con, db)
            store.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(dir=store) as temp:
                files = {}
                for i, meta in enumerate(archives.manifest(root)):
                    work = Path(temp) / str(i)
                    work.mkdir()
                    meta["coletado_em"] = collected_at
                    try:
                        files.update(_prepare(con, root, store, work, meta, check_limits))
                    except STORAGE_ERRORS as exc:
                        quarantine_original(store, work, meta["arquivo"], exc)
                        raise ValueError(f"{meta['arquivo']}: {exc}") from exc
                    (work / "dados.csv").unlink(missing_ok=True)
                publish_files(files)
                active = sources(con)
                _publish_metadata(con, store, active)
                publish_views(con, store, active)
                con.commit()
                return active
    except STORAGE_ERRORS as exc:
        raise ValueError(f"Erro na carga integral de {root}: {exc}") from exc
