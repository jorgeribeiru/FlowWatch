"""Consultas sobre partições ativas, sem depender do perfil de armazenamento."""

from datetime import date
from uuid import UUID

from duckdb import DuckDBPyConnection

from .analysis import _calendar, funnel_coverage
from .network import call_balance
from .storage import sources

_ROLES = {"pair-clients": ("cliente", "servidor"), "pair-servers": ("servidor", "cliente")}

RESOURCES = (
    "months",
    "flows",
    "institutions",
    "routes",
    "coverage",
    "stages",
    "volumes",
    "daily-failures",
    *_ROLES,
    "call-balance",
    "reconciliation",
)
_FLOWS = {"pagamento", "vinculo-de-conta", "pagamentos-automaticos", "compartilhamento-de-dados"}
_BASES = {
    "pcm_reports_clients",
    "pcm_reports_payments",
    "pcm_reports_security",
    "pcm_reports_credit_portability",
}
_PAIR = {"client": "cliente_id", "server": "servidor_id"}
_PAYMENT = {
    "flow": "pagamento",
    "base": "pcm_reports_payments",
    "endpoint": "/payments/v5/consents",
}


def _validate(resource: str, filters: dict) -> None:
    if resource not in RESOURCES:
        raise ValueError("Recurso de catálogo desconhecido.")
    if filters.keys() - {"client", "server", "start", "end", "flow", "base", "endpoint"}:
        raise ValueError("Filtro de catálogo desconhecido.")
    if any(not isinstance(v, str) or not v.strip() for v in filters.values()):
        raise ValueError("Os filtros precisam de texto não vazio.")
    for key in _PAIR.keys() & filters.keys():
        try:
            if str(UUID(filters[key])) != filters[key]:
                raise ValueError
        except ValueError as exc:
            raise ValueError(f"UUID inválido para {key}.") from exc
    for key in ("start", "end"):
        if key in filters:
            try:
                month = filters[key]
                if date.fromisoformat(month + "-01").isoformat()[:7] != month:
                    raise ValueError
            except ValueError as exc:
                raise ValueError("Mês inválido. Use AAAA-MM.") from exc
    if "start" in filters and "end" in filters and filters["start"] > filters["end"]:
        raise ValueError("Período invertido.")
    if resource == "call-balance" and filters.keys() - {"start", "end", "base"}:
        raise ValueError(
            "O total da rede só admite período e base, sem atribuição a pares ou rotas."
        )
    if resource == "reconciliation":
        if "start" not in filters or filters["start"] != filters.get("end"):
            raise ValueError("A reconciliação exige start e end no mesmo mês.")
        if any(filters.get(key, value) != value for key, value in _PAYMENT.items()):
            raise ValueError("Filtros incompatíveis com a reconciliação de pagamento.")
        return
    if "flow" in filters and filters["flow"] not in _FLOWS:
        raise ValueError("Fluxo desconhecido.")
    if "base" in filters and filters["base"] not in _BASES:
        raise ValueError("Base desconhecida.")
    if "endpoint" in filters and not filters["endpoint"].startswith("/"):
        raise ValueError("A rota deve começar com uma barra.")
    if _funnel_only(resource, filters) and _calls_only(resource, filters):
        raise ValueError("Filtros incompatíveis entre funil e chamadas.")


def _funnel_only(resource, filters):
    return resource in ("flows", "stages") or "flow" in filters


def _calls_only(resource, filters):
    return (
        resource in (*_ROLES, "call-balance", "daily-failures", "routes", "volumes")
        or "base" in filters
        or "endpoint" in filters
    )


# Os mesmos desfechos alimentam a consulta mensal e a coorte. Um erro de classe
# cliente mantém o registro do dia, mesmo se o volume de válidas for zero.
_COUNTS = """
    sum(CASE WHEN desfecho='success' THEN chamadas ELSE 0 END) AS sucessos,
    sum(CASE WHEN desfecho='error' AND classe_de_erro='server'
             THEN chamadas ELSE 0 END) AS falhas
"""


def _pair_conditions(filters):
    return [f"{column} = ${key}" for key, column in _PAIR.items() if key in filters]


def _reconcile(filters, coverage):
    _, _, first, last = _calendar(filters["start"])
    params = {k: filters[k] for k in _PAIR if k in filters}
    params.update(
        _PAYMENT,
        month=filters["start"],
        partial=coverage["closed"] is False,
        until=coverage["dados_ate"],
        first_day=first,
        last_day=last,
        days=(last - first).days + 1,
    )
    pair = "".join(f" AND {condition}" for condition in _pair_conditions(filters))
    # Preservar inclusive pares do funil que não têm registro da rota no perfil.
    sql = f"""
        WITH funnel AS (
            SELECT cliente_id, servidor_id, min(cliente) AS iniciador, min(servidor) AS detentor,
                   sum(requisicoes) FILTER (etapa='01') AS etapa01,
                   sum(requisicoes) FILTER (etapa='02') AS etapa02,
                   sum(requisicoes) FILTER (etapa='04a') AS etapa04a,
                   sum(requisicoes) FILTER (etapa='10') AS etapa10
            FROM funil WHERE mes=$month AND fluxo=$flow {pair}
            GROUP BY cliente_id, servidor_id
        ), daily AS (
            SELECT cliente_id, servidor_id, data, {_COUNTS}
            FROM chamadas WHERE data BETWEEN $first_day AND $last_day
              AND base=$base AND endpoint=$endpoint {pair}
            GROUP BY cliente_id, servidor_id, data
        ), cohort AS (
            SELECT cliente_id, servidor_id, count(*) AS dates,
                   sum(sucessos) AS sucessos, sum(falhas) AS falhas,
                   sum(sucessos + falhas) AS validas
            FROM daily GROUP BY cliente_id, servidor_id
        )
        SELECT funnel.*, coalesce(dates, 0) AS dias_com_registro, sucessos, falhas, validas,
               $until::VARCHAR AS dados_ate,
               CASE WHEN $partial THEN 'funil_parcial'
                    WHEN dates IS NULL THEN 'sem_registro'
                    WHEN dates < $days THEN 'parcial'
                    WHEN etapa01 IS NULL OR etapa02 IS NULL THEN 'sem_etapas'
                    WHEN validas=etapa01 AND sucessos=etapa02 THEN 'confere'
                    ELSE 'diverge' END AS reconciliacao,
               $first_day::VARCHAR AS inicio, $last_day::VARCHAR AS fim, $days AS dias_esperados
        FROM funnel LEFT JOIN cohort USING (cliente_id, servidor_id)
        ORDER BY cliente_id, servidor_id
    """
    return sql, params


def _aggregate(resource, kind, filters):
    funnel = kind == "funil"
    # O servidor restringe apenas a saída. O denominador diário inclui os
    # demais servidores da rota, respeitando o cliente quando selecionado.
    daily = resource == "daily-failures"
    where = _pair_conditions(filters.keys() - {"server"} if daily else filters)
    month = "mes" if funnel else "strftime(data, '%Y-%m')"
    for key, op in (("start", ">="), ("end", "<=")):
        if key in filters:
            where.append(f"{month} {op} ${key}")
    for key, column in (("flow", "fluxo"), ("base", "base"), ("endpoint", "endpoint")):
        if key in filters:
            where.append(f"{column} = ${key}")
    source = f"FROM {kind}" + (" WHERE " + " AND ".join(where) if where else "")
    if resource == "months":
        return f"SELECT DISTINCT {month} AS mes, '{kind}' AS conjunto {source}"
    if resource == "flows":
        return f"SELECT DISTINCT fluxo {source}"
    if resource == "routes":
        return f"SELECT DISTINCT base, endpoint {source}"
    if resource == "institutions":
        return " UNION ALL ".join(
            f"""SELECT {role}_id AS instituicao_id, min({role}) AS nome,
                       '{role}' AS papel, '{kind}' AS conjunto {source} GROUP BY {role}_id"""
            for role in ("cliente", "servidor")
        )
    if resource == "stages":
        return f"""SELECT mes, fluxo, etapa, sum(requisicoes) AS requisicoes, count(*) AS linhas
                   {source} GROUP BY ALL"""
    if resource == "call-balance":
        return f"""SELECT {month} AS mes, base, count(*) AS linhas,
                          sum(CASE WHEN desfecho='success' OR (desfecho='error' AND classe_de_erro='server')
                              THEN chamadas ELSE 0 END) AS validas
                   {source} GROUP BY ALL"""
    if daily:
        server = "WHERE servidor_id = $server" if "server" in filters else ""
        return f"""
            WITH diarios AS (
                SELECT {month} AS mes, data::VARCHAR AS data, base, endpoint, servidor_id,
                       min(servidor) AS servidor, versao, {_COUNTS},
                       sucessos + falhas AS validas,
                       sum(chamadas) - validas AS erros_cliente,
                       count(DISTINCT cliente_id) AS clientes_observados,
                       count(DISTINCT cliente_id) FILTER (
                           desfecho='error' AND classe_de_erro='server' AND chamadas > 0
                       ) AS clientes_com_falhas
                {source}
                GROUP BY ALL
            ), totais AS (
                SELECT *, sum(falhas) OVER (PARTITION BY data, base, endpoint) AS falhas_dia,
                       sum(falhas) OVER (PARTITION BY mes, base, endpoint) AS falhas_mes
                FROM diarios
            )
            SELECT *, falhas / nullif(validas, 0) AS taxa_falhas,
                   falhas / nullif(falhas_dia, 0) AS participacao_dia,
                   falhas_dia / nullif(falhas_mes, 0) AS peso_dia_no_mes
            FROM totais {server}
        """
    if resource == "volumes" or resource in _ROLES:
        dimensions = "endpoint"
        if resource in _ROLES:
            role, other = _ROLES[resource]
            dimensions = f"""'{role}' AS papel, {role}_id AS instituicao_id,
                min({role}) AS nome, count(DISTINCT {other}_id) AS contrapartes,
                count(DISTINCT data) AS dias_observados, versao"""
        return f"""SELECT {month} AS mes, base, {dimensions}, sum(chamadas) AS chamadas, {_COUNTS},
                   sum(CASE WHEN desfecho='error' AND classe_de_erro='client'
                       THEN chamadas ELSE 0 END) AS erros_cliente,
                   sucessos + falhas AS validas, count(*) AS linhas
                   {source} GROUP BY ALL"""
    group = "fluxo" if funnel else "base"
    valid = (
        "NULL"
        if funnel
        else """sum(CASE WHEN desfecho='success'
              OR (desfecho='error' AND classe_de_erro='server') THEN chamadas ELSE 0 END)"""
    )
    return f"""
        SELECT totals.*, f.cobertura FROM (
            SELECT {month} AS mes, '{kind}' AS conjunto, versao, {group} AS grupo,
                count(*) AS linhas, count(DISTINCT (cliente_id, servidor_id)) AS pares_distintos,
                {valid} AS chamadas_validas
            {source} GROUP BY ALL
        ) totals JOIN fontes_ativas f ON totals.conjunto=f.kind
              AND totals.mes=f.mes AND totals.versao=f.versao
    """


def calls_closed(source):
    """A edição de chamadas cobre o último dia civil da competência?"""
    until = source.get("dados_ate")
    return until == _calendar(source["mes"])[1].isoformat() if until else None


def query_catalog(con: DuckDBPyConnection, resource: str, filters: dict) -> list[dict]:
    """Agrupar fatos separadamente. Somente a reconciliação combina as duas fontes."""
    params = {k: v for k, v in filters.items() if v is not None}
    _validate(resource, params)
    if resource == "reconciliation":
        [coverage] = funnel_coverage(sources(con), [params["start"]])
        sql, params = _reconcile(params, coverage)
    else:
        queries = []
        if not _calls_only(resource, params):
            queries.append(_aggregate(resource, "funil", params))
        if not _funnel_only(resource, params):
            queries.append(_aggregate(resource, "chamadas", params))
        sql = " UNION ALL ".join(queries) + " ORDER BY ALL"
    result = con.execute(sql, params)
    fields = [column[0] for column in result.description]
    rows = [dict(zip(fields, row, strict=True)) for row in result.fetchall()]
    if resource == "call-balance":
        return call_balance(con, rows, params)
    if resource in _ROLES or resource == "daily-failures":
        editions = {s["mes"]: s for s in sources(con) if s["kind"] == "chamadas"}
        closed = (
            {month: calls_closed(s) for month, s in editions.items()}
            if resource == "daily-failures"
            else {}
        )
        for row in rows:
            source = editions[row["mes"]]
            row.update(
                arquivo=source["arquivo"],
                sha256=source["sha256"],
                dados_ate=source.get("dados_ate"),
                cobertura=source["cobertura"],
            )
            if resource == "daily-failures":
                row["mes_fechado"] = closed[row["mes"]]
                row["origem"] = source.get("origem")
                if row["cobertura"] != "integral":
                    row.update(falhas_dia=None, participacao_dia=None)
                if not row["mes_fechado"] or row["cobertura"] != "integral":
                    row.update(falhas_mes=None, peso_dia_no_mes=None)
    return rows
