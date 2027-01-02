"""Ingestão integral de edições oficiais. O catálogo DuckDB controla a publicação."""

import csv
import hashlib
import re
import shutil
import tempfile
import zipfile
from datetime import date, datetime
from pathlib import Path

import duckdb

from .network import network_totals
from .storage import COLUMNS, KINDS, TYPES, schema, sources
from .storage.artifacts import (
    STORAGE_ERRORS,
    file_hash,
    publish_files,
    quarantine_original,
    store_path,
    verify_artifacts,
)
from .storage.parquet import has_payment_data, publish_views, write_partition
from .storage.profiles import ensure_profile

_ORIGIN = "https://dados.openfinancebrasil.org.br/arquivos/"
MEMBER_LIMIT = 16 * 1024**3
EXPANSION_LIMIT = 24 * 1024**3


def _identity(filename: str) -> tuple[str, str]:
    match = re.fullmatch(r"([0-9]{4}-(?:0[1-9]|1[0-2]))_([a-z-]+)\.zip", filename)
    if not match or match[2] not in KINDS:
        raise ValueError(f"Arquivo inválido no manifesto: {filename}")
    return KINDS[match[2]], match[1]


def _dictionary(text, kind, month, csv_info):
    def field(label):
        matches = re.findall(rf"(?m)^[ \t]*{label}[ \t]+(\S+)", text)
        if len(matches) != 1:
            raise ValueError(f"Campo inválido no LEIA-ME: {label}")
        return matches[0]

    declared = re.findall(
        r"(?m)^[ \t]*([a-z_]+)[ \t]+(texto|data|inteiro|decimal|booleano)[ \t]+", text
    )
    types = {"DATE": "data", "INTEGER": "inteiro", "BIGINT": "inteiro"}
    expected = [(c, types.get(TYPES.get(c), "texto")) for c in COLUMNS[kind]]
    if declared != expected:
        raise ValueError("Colunas ou tipos divergentes no LEIA-ME")
    if field(re.escape(csv_info.filename)).replace(".", "") != str(csv_info.file_size):
        raise ValueError("Tamanho do CSV divergente no LEIA-ME")
    end = field("Dados até")
    measured = field("Apuração do mês")
    generated = field("Arquivo gerado em")
    version = field("Versão do arquivo")
    rows = field("Linhas")
    if (
        field("Mês de referência") != month
        or date.fromisoformat(end).isoformat() != end
        or not end.startswith(month + "-")
        or not re.fullmatch(r"[1-9][0-9]*", version)
        or not re.fullmatch(r"[1-9][0-9]*", rows)
        or not measured.endswith("Z")
        or not generated.endswith("Z")
        or datetime.fromisoformat(measured) > datetime.fromisoformat(generated)
    ):
        raise ValueError("Metadados divergentes no LEIA-ME")
    return dict(
        versao=int(version),
        linhas=int(rows),
        gerado_em=generated,
        apurado_em=measured,
        dados_ate=end,
    )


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


def _read_metadata(archive, filename):
    kind, month = _identity(filename)
    stem = Path(filename).stem
    csv_name = stem + ".csv"
    expected = {csv_name, stem + ".jsonl", "LEIA-ME.txt"}
    if len(archive.infolist()) != len(expected) or set(archive.namelist()) != expected:
        raise ValueError("Membros do ZIP inválidos ou duplicados")
    csv_info = archive.getinfo(csv_name)
    check_archive_limits(archive)
    dictionary = archive.read("LEIA-ME.txt")
    fields = _dictionary(dictionary.decode("utf-8-sig"), kind, month, csv_info)
    return fields, dictionary, csv_name


def inspect_original(path: Path, filename: str) -> dict:
    """Monta uma linha do manifesto sem descompactar o CSV ou o JSONL."""
    try:
        with zipfile.ZipFile(path) as archive:
            fields, _, _ = _read_metadata(archive, filename)
        return dict(
            arquivo=f"originais/{filename}",
            versao=fields["versao"],
            linhas=fields["linhas"],
            data_geracao_utc=fields["gerado_em"],
            sha256_do_zip=file_hash(path),
            origem=_ORIGIN + filename,
        )
    except STORAGE_ERRORS as exc:
        raise ValueError(f"Erro ao inspecionar {filename}: {exc}") from exc


def _extract(work: Path, meta: dict):
    with zipfile.ZipFile(work / "original.zip") as archive:
        fields, dictionary, csv_name = _read_metadata(archive, Path(meta["arquivo"]).name)
        if any(meta[key] != fields[key] for key in ("versao", "linhas", "gerado_em")):
            raise ValueError("Metadados divergentes no LEIA-ME")
        meta.update(fields)
        (work / "LEIA-ME.txt").write_bytes(dictionary)
        # Ler até o fim aciona o CRC de cada membro. Só o CSV alimenta o Silver.
        with archive.open(Path(csv_name).stem + ".jsonl") as src:
            while src.read(1024**2):
                pass
        digest = hashlib.sha256()
        with archive.open(csv_name) as src, (work / "dados.csv").open("wb") as dst:
            while chunk := src.read(1024**2):
                digest.update(chunk)
                dst.write(chunk)
        meta["sha256_csv"] = digest.hexdigest()


def _manifest(root):
    seen = set()
    with (root / "manifesto.csv").open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=";", strict=True)
        if reader.fieldnames != [
            "arquivo",
            "versao",
            "linhas",
            "data_geracao_utc",
            "sha256_do_zip",
            "origem",
        ]:
            raise ValueError("Cabeçalho inválido no manifesto")
        for row in reader:
            name = row["arquivo"]
            if not name.startswith("originais/") or None in row:
                raise ValueError(f"Arquivo inválido no manifesto: {name}")
            version, rows = int(row["versao"]), int(row["linhas"])
            key = (*_identity(name.removeprefix("originais/")), version)
            if key in seen or min(version, rows) < 1:
                raise ValueError(f"Revisão repetida ou inválida: {key}")
            seen.add(key)
            yield dict(
                kind=key[0],
                mes=key[1],
                versao=version,
                linhas=rows,
                arquivo=name,
                sha256=row["sha256_do_zip"],
                origem=row["origem"],
                gerado_em=row["data_geracao_utc"],
            )
    if not seen:
        raise ValueError("Manifesto vazio")


def _prepare(con, root, store, work, meta):
    original = work / "original.zip"
    source = root / meta["arquivo"]
    if not source.resolve().is_relative_to(root.resolve()):
        raise ValueError("Arquivo fora do kit")
    shutil.copyfile(source, original)
    if file_hash(original) != meta["sha256"]:
        raise ValueError("SHA-256 do ZIP divergente")
    if meta["origem"] != _ORIGIN + Path(meta["arquivo"]).name:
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
    _extract(work, meta)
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


def load_full(root: Path, db: Path, *, collected_at: str | None = None) -> list[dict]:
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
                for i, meta in enumerate(_manifest(root)):
                    work = Path(temp) / str(i)
                    work.mkdir()
                    meta["coletado_em"] = collected_at
                    try:
                        files.update(_prepare(con, root, store, work, meta))
                    except STORAGE_ERRORS as exc:
                        quarantine_original(store, work, meta["arquivo"], exc)
                        raise ValueError(f"{meta['arquivo']}: {exc}") from exc
                    (work / "dados.csv").unlink(missing_ok=True)
                publish_files(files)
                active = sources(con)
                # Os dicionários já foram conferidos contra os originais desta transação.
                for source in active:
                    if source["kind"] != "chamadas":
                        continue
                    text = (store / source["dicionario"]).read_text(encoding="utf-8-sig")
                    for base, values in network_totals(text).items():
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
                publish_views(con, store, active)
                con.commit()
                return active
    except STORAGE_ERRORS as exc:
        raise ValueError(f"Erro na carga integral de {root}: {exc}") from exc
