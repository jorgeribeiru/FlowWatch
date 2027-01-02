"""Validação do CSV, partições Parquet e views tipadas das edições ativas."""

import csv

from ..rules import PAYMENT_PAIRS_SQL
from . import COLUMNS, TYPES
from .artifacts import file_hash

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


def write_partition(con, work, meta):
    path = work / "dados.csv"
    target = work / "dados.parquet"
    kind = meta["kind"]
    columns = COLUMNS[kind]
    with path.open(encoding="utf-8-sig", newline="") as stream:
        # Limitar também a leitura do preâmbulo caso faltem quebras de linha.
        if not all(stream.readline(4096).startswith("#") for _ in range(4)):
            raise ValueError("Esperados quatro comentários no CSV")
        if next(csv.reader([stream.readline(4096)], strict=True), []) != columns:
            raise ValueError("Cabeçalho inválido no CSV")
    projection = ", ".join(f"{c}::{TYPES[c]} AS {c}" if c in TYPES else c for c in columns)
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
    meta["sha256_parquet"] = file_hash(target)


def has_payment_data(con, kind, parquet):
    """Medir a disponibilidade na partição sem inferir cobertura para todos os pares."""
    if kind == "funil":
        query = f"""WITH period AS (SELECT * FROM read_parquet(?))
                    SELECT 1 FROM ({PAYMENT_PAIRS_SQL}) WHERE n > 0"""
    else:
        query = """SELECT 1 FROM read_parquet(?)
                   WHERE base='pcm_reports_payments' AND endpoint='/payments/v5/consents'"""
    return con.execute(f"SELECT EXISTS ({query})", [str(parquet)]).fetchone()[0]


def publish_views(con, store, active):
    for kind, columns in COLUMNS.items():
        paths = [str(store / r["parquet"]).replace("'", "''") for r in active if r["kind"] == kind]
        if paths:
            literals = ",".join(f"'{path}'" for path in paths)
            query = f"SELECT * FROM read_parquet([{literals}], hive_partitioning=false)"
        else:
            empty = ", ".join(f"NULL::{TYPES.get(c, 'VARCHAR')} AS {c}" for c in columns)
            query = f"SELECT {empty}, NULL::INTEGER AS versao WHERE false"
        con.execute(f"CREATE OR REPLACE VIEW {kind} AS {query}")
