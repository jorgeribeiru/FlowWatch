"""Casos de uso comuns à CLI e aos consumidores de leitura."""

from dataclasses import asdict
from pathlib import Path

import duckdb

from .analysis import analyze
from .catalog import query_catalog
from .contracts import Query, validate
from .evidence import evidence, narrative
from .ingest import sources
from .profiles import profile


def connect(db: Path):
    if not db.is_file():
        raise FileNotFoundError("Base ausente. Execute flowwatch load antes da consulta.")
    return duckdb.connect(str(db), read_only=True)


def catalog(db: Path, resource: str, filters: dict) -> dict:
    """Anexa o escopo efetivo até para consultas sem observações."""
    params = {k: v for k, v in filters.items() if v is not None}
    with connect(db) as con:
        return {
            "profile": profile(con),
            "resource": resource,
            "filters": params,
            "rows": query_catalog(con, resource, params),
        }


def verify(db: Path) -> dict:
    """Confronta partições ativas com o catálogo, sem reler gabaritos."""
    with connect(db) as con:
        manifest = sources(con)
        counts = con.execute("""
            SELECT 'funil', mes, versao, count(*) FROM funil GROUP BY ALL
            UNION ALL
            SELECT 'chamadas', strftime(data, '%Y-%m'), versao, count(*)
            FROM chamadas GROUP BY ALL
        """).fetchall()
        expected = [(s["kind"], s["mes"], s["versao"], s["linhas"]) for s in manifest]
        partitions = {(kind, month) for kind, month, _, _ in counts}
        if not counts or len(partitions) != len(counts) or sorted(counts) != sorted(expected):
            raise ValueError("Partições ativas divergentes do catálogo.")
        invalid = con.execute("""
            SELECT count(*) FROM (
                SELECT mes, cliente_id, servidor_id,
                       sum(requisicoes) FILTER (etapa='10') AS y,
                       sum(requisicoes) FILTER (etapa='04a') AS n
                FROM funil WHERE fluxo='pagamento' GROUP BY ALL
            ) WHERE y IS NULL OR n IS NULL OR y > n OR y < 0
        """).fetchone()[0]
        if invalid:
            raise ValueError(f"{invalid} pares com contagens inconsistentes.")
        return {"rows": sum(row[-1] for row in counts), "sources": manifest}


def investigate(db: Path, q: Query) -> dict:
    validate(q)
    with connect(db) as con:
        result = analyze(con, q)
        scope = profile(con)
        observed_months = {d["date"][:7] for d in result["technical"]["daily"]}
        manifest = [
            s
            for s in sources(con)
            if (s["kind"] == "funil" and s["mes"] in (q.before, q.after))
            or (
                s["kind"] == "chamadas"
                and s["mes"] in observed_months
                and (
                    s["cobertura"] == "integral"
                    or (s["cliente_id"], s["servidor_id"]) == (q.client, q.server)
                )
            )
        ]
        names = con.execute(
            """
            SELECT max(cliente), max(servidor) FROM funil
            WHERE fluxo='pagamento' AND cliente_id=? AND servidor_id=? AND mes IN (?, ?)
        """,
            [q.client, q.server, q.before, q.after],
        ).fetchone()
    result.update(
        schema_version=1,
        profile=scope,
        filters={**asdict(q), "fluxo": "pagamento"},
        client_name=names[0] or q.client,
        server_name=names[1] or q.server,
        sources=manifest,
    )
    result["evidence"] = evidence(result)
    result["narrative"] = narrative(result)
    return result
