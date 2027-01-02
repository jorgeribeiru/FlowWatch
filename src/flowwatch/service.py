"""Casos de uso comuns à CLI e aos consumidores de leitura."""

from dataclasses import asdict
from datetime import date, timedelta
from itertools import batched
from pathlib import Path

import duckdb

from .analysis import analyze
from .catalog import calls_closed, query_catalog
from .contracts import Query, validate
from .evidence import evidence, narrative
from .storage import sources
from .storage.artifacts import verify_artifacts
from .storage.demo import DEMO_CALL_BASE
from .storage.profiles import profile


def connect(db: Path):
    if not db.is_file():
        raise FileNotFoundError("Base ausente. Execute flowwatch load antes da consulta.")
    return duckdb.connect(str(db), read_only=True)


def catalog(db: Path, resource: str, filters: dict) -> dict:
    """Anexa o escopo efetivo até para consultas sem observações."""
    params = {k: v for k, v in filters.items() if v is not None}
    with connect(db) as con:
        result = {
            "profile": profile(con),
            "resource": resource,
            "filters": params,
            "rows": query_catalog(con, resource, params),
        }
        if resource == "daily-failures":
            result["periods"] = _daily_periods(sources(con), params, result["rows"])
        return result


def _daily_periods(active, filters, rows):
    """Distinguir fonte ausente de recorte sem observações, mesmo sem linhas."""
    files = {s["mes"]: s for s in active if s["kind"] == "chamadas"}
    bounds = [*files, *(filters[k] for k in ("start", "end") if k in filters)]
    if not bounds:
        return []
    first = filters.get("start", min(bounds))
    last = filters.get("end", max(bounds))
    observed = {row["mes"] for row in rows}
    result = []
    year, month = map(int, first.split("-"))
    while (label := f"{year:04d}-{month:02d}") <= last:
        source = files.get(label)
        if not source:
            status = "missing_file"
        elif source["cobertura"] != "integral" and (
            filters.get("base", DEMO_CALL_BASE) != DEMO_CALL_BASE
            or filters.get("client", source["cliente_id"]) != source["cliente_id"]
            or filters.get("server", source["servidor_id"]) != source["servidor_id"]
        ):
            status = "out_of_scope"
        else:
            status = "observed" if label in observed else "no_records"
        result.append(
            dict(
                month=label,
                status=status,
                dados_ate=source.get("dados_ate") if source else None,
                closed=calls_closed(source) if source else None,
                scope=source["cobertura"] if source else None,
                sha256=source["sha256"] if source else None,
                version=source["versao"] if source else None,
            )
        )
        if label == last:
            break
        year, month = year + month // 12, month % 12 + 1
    return result


def health(db: Path) -> dict:
    """Sondagem do catálogo local, sem varrer os arquivos ou recalcular hashes."""
    with connect(db) as con:
        rows = con.execute("SELECT sum(linhas) FROM fontes_ativas").fetchone()[0]
        if not rows:
            raise ValueError("Catálogo sem partições ativas.")
        return {"status": "ok", "rows": rows}


def verify(db: Path) -> dict:
    """Confronta partições ativas com o catálogo, sem reler gabaritos."""
    with connect(db) as con:
        verify_artifacts(con, db)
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


def _call_coverage(result: dict, active: list[dict]) -> list[dict]:
    """Unir os dois intervalos de CALLS_SQL, sem preencher o espaço entre eles."""
    client, server, *bounds = result["queries"]["chamadas"]["params"]
    windows = {}
    for start, end in batched(bounds, 2):
        first, last = date.fromisoformat(start), date.fromisoformat(end)
        for offset in range((last - first).days + 1):
            day = (first + timedelta(days=offset)).isoformat()
            windows.setdefault(day[:7], set()).add(day)

    files = {s["mes"]: s for s in active if s["kind"] == "chamadas"}
    daily = result["technical"]["daily"]
    coverage = []
    for month, dates in sorted(windows.items()):
        source = files.get(month)
        observed = [d for d in daily if d["date"] in dates]
        if source is None:
            status = "missing_file"
        elif source["cobertura"] != "integral" and (
            source["cliente_id"],
            source["servidor_id"],
        ) != (client, server):
            status = "out_of_scope"
        else:
            status = "observed" if observed else "no_records"
        coverage.append(
            dict(
                start=min(dates),
                end=max(dates),
                status=status,
                dados_ate=source.get("dados_ate") if source else None,
                source=source["arquivo"] if status in ("observed", "no_records") else None,
                version=source["versao"] if source else None,
                sha256=source["sha256"] if source else None,
                observed_days=len(observed),
                zero_valid_dates=[d["date"] for d in observed if d["valid"] == 0],
            )
        )
    return coverage


def investigate(db: Path, q: Query) -> dict:
    validate(q)
    with connect(db) as con:
        scope = profile(con)
        active = sources(con)
        result = analyze(con, q, active=active)
        coverage = _call_coverage(result, active)
        result["technical"]["coverage"] = coverage
        consulted = {row["source"] for row in coverage if row["source"]}
        manifest = [
            s
            for s in active
            if (s["kind"] == "funil" and s["mes"] in (q.before, q.after))
            or (s["kind"] == "chamadas" and s["arquivo"] in consulted)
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
