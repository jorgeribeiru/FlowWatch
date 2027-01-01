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

from .ingest import KINDS, sources
from .profiles import ensure_profile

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


def _dictionary(text, meta, csv_info):
    def field(label):
        matches = re.findall(rf"(?m)^[ \t]*{label}[ \t]+(\S+)", text)
        if len(matches) != 1:
            raise ValueError(f"Campo inválido no LEIA-ME: {label}")
        return matches[0]

    declared = re.findall(
        r"(?m)^[ \t]*([a-z_]+)[ \t]+(texto|data|inteiro|decimal|booleano)[ \t]+", text
    )
    types = {"DATE": "data", "INTEGER": "inteiro", "BIGINT": "inteiro"}
    expected = [(c, types.get(_TYPES.get(c), "texto")) for c in _COLUMNS[meta["kind"]]]
    if declared != expected:
        raise ValueError("Colunas ou tipos divergentes no LEIA-ME")
    if field(re.escape(csv_info.filename)).replace(".", "") != str(csv_info.file_size):
        raise ValueError("Tamanho do CSV divergente no LEIA-ME")
    end = field("Dados até")
    measured = field("Apuração do mês")
    generated = field("Arquivo gerado em")
    if (
        field("Mês de referência") != meta["mes"]
        or date.fromisoformat(end).isoformat() != end
        or not end.startswith(meta["mes"] + "-")
        or field("Versão do arquivo") != str(meta["versao"])
        or field("Linhas") != str(meta["linhas"])
        or generated != meta["gerado_em"]
        or not measured.endswith("Z")
        or not generated.endswith("Z")
        or datetime.fromisoformat(measured) > datetime.fromisoformat(generated)
    ):
        raise ValueError("Metadados divergentes no LEIA-ME")
    meta.update(apurado_em=measured, dados_ate=end)


def _extract(work: Path, meta: dict):
    stem = Path(meta["arquivo"]).stem
    csv_name = stem + ".csv"
    with zipfile.ZipFile(work / "original.zip") as archive:
        expected = {csv_name, stem + ".jsonl", "LEIA-ME.txt"}
        if len(archive.infolist()) != len(expected) or set(archive.namelist()) != expected:
            raise ValueError("Membros do ZIP inválidos ou duplicados")
        if (
            archive.getinfo("LEIA-ME.txt").file_size > 1024**2
            or archive.getinfo(csv_name).file_size > 8 * 1024**3
        ):
            raise ValueError("Membro do ZIP acima do limite")
        dictionary = archive.read("LEIA-ME.txt")
        _dictionary(dictionary.decode("utf-8-sig"), meta, archive.getinfo(csv_name))
        (work / "LEIA-ME.txt").write_bytes(dictionary)
        # Somente nomes locais fixos. O JSONL é a outra representação dos mesmos dados.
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
            match = re.fullmatch(r"originais/([0-9]{4}-(?:0[1-9]|1[0-2]))_([a-z-]+)\.zip", name)
            if not match or match[2] not in KINDS or None in row:
                raise ValueError(f"Arquivo inválido no manifesto: {name}")
            version, rows = int(row["versao"]), int(row["linhas"])
            key = KINDS[match[2]], match[1], version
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
    if _hash(original) != meta["sha256"]:
        raise ValueError("SHA-256 do ZIP divergente")
    if (
        meta["origem"]
        != "https://dados.openfinancebrasil.org.br/arquivos/" + Path(meta["arquivo"]).name
    ):
        raise ValueError("Origem inválida")
    previous = con.execute(
        """SELECT sha256, linhas, gerado_em, bronze, parquet, sha256_parquet, dicionario
           FROM revisoes_integrais WHERE kind=? AND mes=? AND versao=?""",
        [meta["kind"], meta["mes"], meta["versao"]],
    ).fetchone()
    if previous:
        if previous[:3] != (meta["sha256"], meta["linhas"], meta["gerado_em"]):
            raise ValueError("Conteúdo alterado sem mudança de versão")
        if (
            _hash(store / previous[3]) != meta["sha256"]
            or _hash(store / previous[4]) != previous[5]
        ):
            raise ValueError("Integridade local comprometida")
        with zipfile.ZipFile(original) as archive:
            if (store / previous[6]).read_bytes() != archive.read("LEIA-ME.txt"):
                raise ValueError("Dicionário local alterado")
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
                _publish(con, store, active)
                con.commit()
                return active
    except _ERRORS as exc:
        raise ValueError(f"Erro na carga integral de {root}: {exc}") from exc
