"""Cálculos determinísticos sobre as views ativas do FlowWatch."""

from calendar import FRIDAY, monthrange
from collections import Counter, defaultdict
from datetime import date, timedelta
from math import fsum, isclose

from duckdb import DuckDBPyConnection

from .contracts import MissingCoverage, Query
from .ingest import sources

GROUPS = ("pair", "initiator", "without_server", "others_to_server", "ecosystem", "without_pair")
REACH = ("05", "06", "07")

# A cobertura exige ao menos uma base positiva. A análise também precisa dos
# pares elegíveis com 04a zero para explicar a taxa indefinida e a composição.
PAYMENT_PAIRS_SQL = """
SELECT mes, fluxo, cliente_id, servidor_id, max(requisicoes) FILTER (etapa='04a') AS n
FROM period
WHERE fluxo='pagamento' AND etapa IN ('04a','10') AND base IN ('PAYMENTS','PAYMENTS/SECURITY')
GROUP BY mes, fluxo, cliente_id, servidor_id
HAVING count(DISTINCT etapa) = 2
"""

# Cada observação contribui uma vez para cada população aplicável. A linha
# partner é uma projeção separada, nunca somada de novo à do iniciador.
FUNNEL_SQL = f"""
WITH period AS (
    SELECT * FROM funil WHERE mes IN ($3, $4)
), selected AS (
    SELECT mes, servidor_id, servidor, etapa, requisicoes,
           cliente_id = $1 AS initiator, servidor_id = $2 AS holder
    FROM period
    SEMI JOIN ({PAYMENT_PAIRS_SQL}) USING (mes, fluxo, cliente_id, servidor_id)
)
SELECT mes, population, CASE WHEN population = 'partner' THEN servidor_id END AS partner,
       min(servidor), etapa, sum(requisicoes)
FROM selected
CROSS JOIN LATERAL (VALUES
    ('pair', initiator AND holder),
    ('initiator', initiator),
    ('without_server', initiator AND NOT holder),
    ('others_to_server', NOT initiator AND holder),
    ('ecosystem', true),
    ('without_pair', NOT (initiator AND holder)),
    ('partner', initiator)
) groups_(population, included)
WHERE included
GROUP BY mes, population, partner, etapa
ORDER BY mes, population, partner, etapa
"""

CALLS_SQL = """
SELECT data,
       sum(CASE WHEN desfecho = 'success' THEN chamadas ELSE 0 END),
       sum(CASE WHEN desfecho = 'error' AND classe_de_erro = 'server'
                THEN chamadas ELSE 0 END)
FROM chamadas
WHERE cliente_id = ? AND servidor_id = ?
  AND base = 'pcm_reports_payments' AND endpoint = '/payments/v5/consents'
  AND (data BETWEEN ?::DATE AND ?::DATE OR data BETWEEN ?::DATE AND ?::DATE)
GROUP BY data
ORDER BY data
"""


def _period(stages: dict) -> dict:
    if not stages:
        return dict(n=None, y=None, rate=None, stages={}, reason="Sem observações no grupo.")
    n, y = stages["04a"], stages["10"]
    return dict(
        n=n,
        y=y,
        rate=y / n if n else None,
        stages=stages,
        reason=None if n else "Denominador 04a igual a zero.",
    )


def _comparison(before: dict, after: dict, coverage: list, reason: str | None) -> dict:
    a, b = _period(before), _period(after)
    if reason:
        for period, source in zip((a, b), coverage, strict=True):
            if source["closed"] is False:
                period.update(rate=None, reason=reason)
        return dict(
            periods=[a, b],
            reach_delta_pp=dict.fromkeys((*REACH, "09a")),
            delta_pp=None,
            delta_y=None,
            relative_change=None,
            reason=reason,
        )
    r0, r1 = a["rate"], b["rate"]
    delta = r1 - r0 if None not in (r0, r1) else None
    return dict(
        periods=[a, b],
        reach_delta_pp={
            k: 100 * (after[k] / b["n"] - before[k] / a["n"])
            if a["n"] and b["n"] and k in before and k in after
            else None
            for k in (*REACH, "09a")
        },
        delta_pp=100 * delta if delta is not None else None,
        delta_y=b["y"] - a["y"] if before and after else None,
        relative_change=delta / r0 if r0 and delta is not None else None,
        reason=a["reason"]
        or b["reason"]
        or ("Taxa inicial zero impede variação relativa." if not r0 else None),
    )


def _populations(con, query: dict, q: Query, coverage: list, reason: str | None):
    populations = defaultdict(dict)
    names = {}
    months = (q.before, q.after)
    for month, group, partner, name, step, count in con.execute(
        query["sql"], query["params"]
    ).fetchall():
        if group == "partner":
            names[partner] = name or partner
        populations[group, partner, month][step] = count
    for month in months:
        if not populations["pair", None, month]:
            raise MissingCoverage(
                f"Sem cobertura do funil de pagamento para o par em {month}. "
                "São necessárias as etapas 04a e 10 com bases compatíveis."
            )
    if any(not {"04a", "10"} <= steps.keys() for steps in populations.values()):
        raise ValueError("Cobertura incompleta das etapas 04a e 10.")
    comparisons = {
        group: _comparison(
            populations[group, None, q.before], populations[group, None, q.after], coverage, reason
        )
        for group in GROUPS
    }
    partners = {key: [populations["partner", key, m] for m in months] for key in names}
    return comparisons, partners, names


def _effects(key: str, name: str, counts: list, totals: list) -> dict:
    row = dict(id=key, name=name, reason=None)
    for i, (stages, total) in enumerate(zip(counts, totals, strict=True)):
        n, y = stages["04a"], stages["10"]
        row[f"n{i}"], row[f"y{i}"] = n, y
        row[f"weight{i}"] = n / total if total else None
        row[f"rate{i}"] = y / n if n else None
    w0, w1 = row["weight0"], row["weight1"]
    r0, r1 = row["rate0"], row["rate1"]
    if None in (w0, w1):
        row.update(rate_pp=None, mix_pp=None, reason="Iniciador com 04a zero.")
    elif None in (r0, r1):
        # Sem exposição, a taxa não é observável. Só a contribuição líquida
        # é identificável. Atribuí-la à composição é uma convenção explícita.
        row.update(
            rate_pp=0.0,
            mix_pp=100 * (row["y1"] / totals[1] - row["y0"] / totals[0]),
            reason="04a zero em ao menos um mês. Efeito alocado à composição por convenção.",
        )
    else:
        row.update(rate_pp=50 * (w0 + w1) * (r1 - r0), mix_pp=50 * (w1 - w0) * (r1 + r0))
    return row


def _reach(key: str, name: str, periods: list) -> dict:
    fields = ("04a", *REACH)
    result = dict(
        id=key,
        name=name,
        periods=[{("n" if k == "04a" else k): month.get(k) for k in fields} for month in periods],
    )
    a, b = periods
    for stage in REACH:
        result[stage] = (
            100 * (b[stage] / b["04a"] - a[stage] / a["04a"]) if stage in a and stage in b else None
        )
    return result


def _rank(initiator: dict, partners: dict, names: dict, cutoff: int) -> tuple[dict, list]:
    totals = [period["n"] for period in initiator["periods"]]
    residual = [Counter(), Counter()]
    rows, stages = [], []
    has_residual = False
    for key, counts in partners.items():
        if all(month.get("04a", 0) >= cutoff for month in counts):
            rows.append(_effects(key, names[key], counts, totals))
            stages.append(_reach(key, names[key], counts))
        else:
            has_residual = True
            for i, month in enumerate(counts):
                residual[i].update(month)
    if has_residual:
        rows.append(_effects("other", "Demais agrupados", residual, totals))
    rows.sort(key=lambda row: (row["rate_pp"], row["id"]))
    coverage = [
        (total - residual[i]["04a"]) / total if total else None for i, total in enumerate(totals)
    ]
    rate_pp = mix_pp = None
    if all(totals):
        rate_pp = fsum(row["rate_pp"] for row in rows)
        mix_pp = fsum(row["mix_pp"] for row in rows)
        if not isclose(rate_pp + mix_pp, initiator["delta_pp"], abs_tol=1e-10, rel_tol=0):
            raise ValueError("Os efeitos de taxa e composição não reconciliam com o iniciador.")
    ranking = dict(rows=rows, coverage=coverage, rate_pp=rate_pp, mix_pp=mix_pp, cutoff=cutoff)
    return ranking, stages


def _calendar(month: str) -> tuple[date, date, date, date]:
    """Primeiro e último dia civil e limites da coorte fechada às sextas."""
    first = date.fromisoformat(month + "-01")
    if first == date.min:
        raise ValueError("Não há calendário para a semana anterior a 0001-01.")
    last = first.replace(day=monthrange(first.year, first.month)[1])
    start = first - timedelta(days=(first.weekday() - FRIDAY - 1) % 7)
    end = last - timedelta(days=(last.weekday() - FRIDAY) % 7)
    return first, last, start, end


def funnel_coverage(active: list[dict], months: list[str]) -> list[dict]:
    """A edição só fecha no último dia civil. O recorte legado não declara a data."""
    limits = {s["mes"]: s.get("dados_ate") for s in active if s["kind"] == "funil"}
    rows = []
    for month in months:
        until = limits.get(month)
        closed = until == _calendar(month)[1].isoformat() if until else None
        rows.append(dict(month=month, dados_ate=until, closed=closed))
    return rows


def _volume(pair: dict, windows: list) -> dict:
    periods = []
    for (_, _, start, end), period in zip(windows, pair["periods"], strict=True):
        weeks = ((end - start).days + 1) // 7
        periods.append(
            dict(
                start=start.isoformat(),
                end=end.isoformat(),
                weeks=weeks,
                n_week=period["n"] / weeks,
                y_week=period["y"] / weeks,
            )
        )
    a, b = pair["periods"]
    adjusted = periods[0]["y_week"] * periods[1]["weeks"]
    expected = a["rate"] * b["n"] if a["rate"] is not None else None
    difference = b["y"] - expected if expected is not None else None
    reason = None
    if a["n"] == 0:
        period = "nos dois meses" if b["n"] == 0 else "no mês inicial"
        reason = (
            f"A base 04a foi zero {period}. Sem taxa inicial, não é possível estimar "
            "a etapa 10 na nova base nem separar os efeitos de intensidade e conversão."
        )
    elif b["n"] == 0:
        reason = (
            "A base 04a foi zero no mês final. Tanto a estimativa quanto a contagem observada "
            "são zero. A diferença nula decorre da base vazia e não mede variação de taxa."
        )
    return dict(
        periods=periods,
        expected=expected,
        difference=difference,
        duration=adjusted - a["y"],
        intensity=expected - adjusted if expected is not None else None,
        conversion=difference,
        reason=reason,
        order=["duration", "intensity", "conversion"],
    )


def _window(days: dict, start: date, end: date) -> dict:
    missing = []
    observed = []
    for i in range((end - start).days + 1):
        day = start + timedelta(days=i)
        if day in days:
            observed.append(days[day])
        else:
            missing.append(day.isoformat())
    counts = {
        k: sum(d[k] for d in observed) if observed else None
        for k in ("valid", "success", "failures")
    }
    return dict(
        start=start.isoformat(),
        end=end.isoformat(),
        missing=missing,
        **counts,
        failure_rate=counts["failures"] / counts["valid"] if counts["valid"] else None,
        reason="Cobertura incompleta."
        if missing
        else ("Sem chamadas válidas." if not counts["valid"] else None),
    )


def _technical(con, query: dict, windows: list, pair: dict, coverage: list) -> dict:
    days = {
        day: dict(date=day.isoformat(), valid=s + f, success=s, failures=f)
        for day, s, f in con.execute(query["sql"], query["params"]).fetchall()
    }
    report = dict(
        available=bool(days),
        reason=None,
        daily=list(days.values()),
        civil=[],
        cohorts=[],
        comparable=[],
    )
    if not days:
        report["reason"] = "Sem dados técnicos para este par, rota e períodos."
        return report
    for (first, last, start, end), period, source in zip(
        windows, pair["periods"], coverage, strict=True
    ):
        report["civil"].append(_window(days, first, last))
        report["comparable"].append(_window(days, end - timedelta(days=27), end))
        cohort = _window(days, start, end)
        stages = period["stages"]
        cohort["matches_funnel"] = None
        if (
            source["closed"] is not False
            and not cohort["missing"]
            and {"01", "02"} <= stages.keys()
        ):
            cohort["matches_funnel"] = (cohort["valid"], cohort["success"]) == (
                stages["01"],
                stages["02"],
            )
        report["cohorts"].append(cohort)
    return report


def analyze(con: DuckDBPyConnection, q: Query, *, active: list[dict] | None = None) -> dict:
    """Investigue dois meses. A conexão e sua transação pertencem ao chamador."""
    if q.before >= q.after or q.cutoff < 1:
        raise ValueError("Informe meses em ordem crescente e corte positivo.")
    ids = [q.client, q.server]
    months = [q.before, q.after]
    windows = [_calendar(m) for m in months]
    dates = [day.isoformat() for _, last, start, _ in windows for day in (start, last)]
    queries = {
        "funil": dict(sql=FUNNEL_SQL, params=ids + months),
        "chamadas": dict(sql=CALLS_SQL, params=ids + dates),
    }
    if active is None:
        active = sources(con) if ("fontes_ativas",) in con.execute("SHOW TABLES").fetchall() else []
    coverage = funnel_coverage(active, months)
    partial = [
        f"{row['month']} com dados até {row['dados_ate']}"
        for row in coverage
        if row["closed"] is False
    ]
    reason = "Funil parcial em " + " e ".join(partial) + "." if partial else None
    comparisons, partners, names = _populations(con, queries["funil"], q, coverage, reason)
    pair = comparisons["pair"]
    if reason:
        ranking = dict(
            rows=[],
            coverage=[None, None],
            rate_pp=None,
            mix_pp=None,
            cutoff=q.cutoff,
            reason=reason,
        )
        stages = []
        volume = dict(
            periods=[],
            expected=None,
            difference=None,
            duration=None,
            intensity=None,
            conversion=None,
            reason=reason,
            order=[],
        )
    else:
        ranking, stages = _rank(comparisons["initiator"], partners, names, q.cutoff)
        volume = _volume(pair, windows)
    return dict(
        funnel_coverage=coverage,
        comparisons=comparisons,
        ranking=ranking,
        stages=stages,
        volume=volume,
        technical=_technical(con, queries["chamadas"], windows, pair, coverage),
        queries=queries,
    )
