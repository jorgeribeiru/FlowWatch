"""Ingestão integral de edições oficiais. O catálogo DuckDB controla a publicação."""

import csv
import hashlib
import re
import shutil
import tempfile
import zipfile
import zlib
from datetime import date, datetime
from pathlib import Path
from uuid import uuid4

import duckdb

from .analysis import PAYMENT_PAIRS_SQL
from .ingest import KINDS, sources
from .network import network_totals
from .profiles import ensure_profile, profile

_ORIGIN = "https://dados.openfinancebrasil.org.br/arquivos/"
MEMBER_LIMIT = 16 * 1024**3
EXPANSION_LIMIT = 24 * 1024**3

_COLUMNS = {
    "funil": (
        "mes fluxo cliente_id cliente servidor_id servidor ordem_da_etapa etapa "
        "nome_da_etapa papel base requisicoes"
    ).split(),
    "chamadas": (
        "data base cliente_id cliente servidor_id servidor endpoint desfecho classe_de_erro chamadas"
    ).split(),
}
_TYPES = {
    "data": "DATE",
    "ordem_da_etapa": "INTEGER",
    "requisicoes": "BIGINT",
    "chamadas": "BIGINT",
}
_VALID = {
    "funil": """
        mes = $month
        AND fluxo IN ('pagamento','pagamentos-automaticos','compartilhamento-de-dados','vinculo-de-conta')
        AND papel IN ('CLIENT','SERVER','BOTH')
        AND base IN ('CLIENTS','PAYMENTS','SECURITY','HYBRID','PAYMENTS/SECURITY','CLIENTS/SECURITY')
        AND regexp_full_match(requisicoes, '[0-9]+')
        AND regexp_full_match(ordem_da_etapa, '[0-9]+')
        AND etapa = list_extract(
            CASE WHEN fluxo = 'vinculo-de-conta'
                 THEN ['01','02','03','04a','04b','05','06','07','08','09','10a','10b','11','12','13']
                 ELSE ['01','02','03','04a','04b','05','06','07','08','09a','09b','10'] END,
            ordem_da_etapa::INTEGER)
        AND trim(nome_da_etapa) <> ''
    """,
    "chamadas": """
        regexp_full_match(data, '[0-9]{4}-[0-9]{2}-[0-9]{2}') AND left(data,7) = $month
        AND regexp_full_match(chamadas, '[0-9]+')
        AND base IN ('pcm_reports_clients','pcm_reports_payments','pcm_reports_credit_portability',
                     'pcm_reports_security')
        AND starts_with(endpoint, '/')
        AND ((desfecho='success' AND classe_de_erro IS NULL)
             OR (desfecho='error' AND classe_de_erro IN ('client','server')))
    """,
}


def _hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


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
    expected = [(c, types.get(_TYPES.get(c), "texto")) for c in _COLUMNS[kind]]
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
            sha256_do_zip=_hash(path),
            origem=_ORIGIN + filename,
        )
    except _ERRORS as exc:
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


def _silver(con, work, meta):
    path = work / "dados.csv"
    target = work / "dados.parquet"
    kind = meta["kind"]
    columns = _COLUMNS[kind]
    with path.open(encoding="utf-8-sig", newline="") as stream:
        # Limitar também a leitura do preâmbulo caso faltem quebras de linha.
        if not all(stream.readline(4096).startswith("#") for _ in range(4)):
            raise ValueError("Esperados quatro comentários no CSV")
        if next(csv.reader([stream.readline(4096)], strict=True), []) != columns:
            raise ValueError("Cabeçalho inválido no CSV")
    projection = ", ".join(f"{c}::{_TYPES[c]} AS {c}" if c in _TYPES else c for c in columns)
    # O predicado falha também em NULL. Não filtrar registros inválidos silenciosamente.
    rows = con.execute(
        f"""COPY (
            SELECT {projection}, $version::INTEGER AS versao
            FROM read_csv($path, columns=$cols, skip=4, header=true, auto_detect=false,
                          delim=',', strict_mode=true)
            WHERE CASE WHEN trim(cliente_id) <> '' AND trim(servidor_id) <> '' AND {_VALID[kind]}
                       THEN true ELSE error('Valor inválido em {kind}') END
        ) TO $target (FORMAT PARQUET, COMPRESSION ZSTD)""",
        {
            "path": str(path),
            "cols": dict.fromkeys(columns, "VARCHAR"),
            "target": str(target),
            "month": meta["mes"],
            "version": meta["versao"],
        },
    ).fetchone()[0]
    if rows != meta["linhas"]:
        raise ValueError(f"Contagem divergente: {rows} linhas, esperadas {meta['linhas']}")
    if kind == "chamadas":
        last = con.execute("SELECT max(data) FROM read_parquet(?)", [str(target)]).fetchone()[0]
        if last.isoformat() != meta["dados_ate"]:
            raise ValueError("Último dia das chamadas diverge do LEIA-ME")
    elif con.execute(
        """SELECT fluxo, cliente_id, servidor_id,
                  max(requisicoes) FILTER (etapa='04a') AS n,
                  max(requisicoes) FILTER (etapa='10') AS y
           FROM read_parquet(?) GROUP BY fluxo, cliente_id, servidor_id
           HAVING count(*) <> count(DISTINCT etapa)
             OR (fluxo='pagamento' AND (n IS NULL OR y IS NULL OR y > n)) LIMIT 1""",
        [str(target)],
    ).fetchone():
        raise ValueError("Etapa repetida no funil ou pagamento com 04a/10 inválidos")
    meta["sha256_parquet"] = _hash(target)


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


def has_payment_data(con, kind, parquet):
    """Medir a disponibilidade na partição sem inferir cobertura para todos os pares."""
    if kind == "funil":
        query = f"""WITH period AS (SELECT * FROM read_parquet(?))
                    SELECT 1 FROM ({PAYMENT_PAIRS_SQL}) WHERE n > 0"""
    else:
        query = """SELECT 1 FROM read_parquet(?)
                   WHERE base='pcm_reports_payments' AND endpoint='/payments/v5/consents'"""
    return con.execute(f"SELECT EXISTS ({query})", [str(parquet)]).fetchone()[0]


def _prepare(con, root, store, work, meta):
    original = work / "original.zip"
    source = root / meta["arquivo"]
    if not source.resolve().is_relative_to(root.resolve()):
        raise ValueError("Arquivo fora do kit")
    shutil.copyfile(source, original)
    if _hash(original) != meta["sha256"]:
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
    _silver(con, work, meta)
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


def _publish(con, store, active):
    for kind, columns in _COLUMNS.items():
        paths = [str(store / r["parquet"]).replace("'", "''") for r in active if r["kind"] == kind]
        if paths:
            literals = ",".join(f"'{path}'" for path in paths)
            query = f"SELECT * FROM read_parquet([{literals}], hive_partitioning=false)"
        else:
            empty = ", ".join(f"NULL::{_TYPES.get(c, 'VARCHAR')} AS {c}" for c in columns)
            query = f"SELECT {empty}, NULL::INTEGER AS versao WHERE false"
        con.execute(f"CREATE OR REPLACE VIEW {kind} AS {query}")


_ERRORS = (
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


def verify_artifacts(con: duckdb.DuckDBPyConnection, db: Path) -> None:
    """Conferir cada partição ativa, inclusive as ausentes do lote atual."""
    if profile(con) != "integral":
        return
    store = Path(str(db.resolve()) + ".files")
    for source in sources(con):
        try:
            original = store / source["bronze"]
            if _hash(original) != source["sha256"]:
                raise ValueError("SHA-256 do ZIP divergente")
            if _hash(store / source["parquet"]) != source["sha256_parquet"]:
                raise ValueError("SHA-256 do Parquet divergente")
            # O ZIP conferido pelo hash é a referência para o dicionário extraído.
            with zipfile.ZipFile(original) as archive:
                dictionary = archive.read("LEIA-ME.txt")
            with (store / source["dicionario"]).open("rb") as stream:
                if stream.read(len(dictionary) + 1) != dictionary:
                    raise ValueError("Dicionário local alterado")
        except _ERRORS as exc:
            raise ValueError(
                f"Integridade comprometida em {source['arquivo']} v{source['versao']}: {exc}"
            ) from exc


def load_full(root: Path, db: Path, *, collected_at: str | None = None) -> list[dict]:
    """Valida o lote completo antes da troca transacional das partições visíveis."""
    store = Path(str(db.resolve()) + ".files")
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
            con.execute(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))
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
                    except _ERRORS as exc:
                        if (work / "original.zip").is_file():
                            quarantine = store / "quarentena" / uuid4().hex
                            quarantine.mkdir(parents=True)
                            (work / "original.zip").rename(quarantine / "original.zip")
                            (quarantine / "motivo.txt").write_text(
                                f"{meta['arquivo']}\n{exc}", encoding="utf-8"
                            )
                        raise ValueError(f"{meta['arquivo']}: {exc}") from exc
                    (work / "dados.csv").unlink(missing_ok=True)
                for src, dest in files.items():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    # Uma falha antes do commit pode ter deixado um artefato sem publicação.
                    if dest.exists():
                        if _hash(dest) != _hash(src):
                            raise ValueError(f"Conflito de conteúdo em {dest.name}")
                    else:
                        src.rename(dest)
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
                _publish(con, store, active)
                con.commit()
                return active
    except _ERRORS as exc:
        raise ValueError(f"Erro na carga integral de {root}: {exc}") from exc
