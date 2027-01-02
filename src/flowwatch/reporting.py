"""Contratos conceituais de reporte. As edições ainda exigem validação do dicionário."""

from .analysis import _calendar

_PORTAL = "https://dados.openfinancebrasil.org.br/portal-de-dados/resiliencia-de-apis/"
REPORTING = {
    "reporte-diario": "Conferir papéis, método e contadores cumulativos de cada prazo.",
    "reporte-nota": "Conferir instituição, nota PCM e origem do status mensal.",
    "mqd": "Conferir entidade e obrigações aplicáveis por família e dia.",
}
_MINIMUMS = {"next_day_08": 95, "seven_days": 99}
_MQD_MINIMUM = 95


def methodology(dataset, month, until):
    first, last, _, _ = _calendar(month)
    common = dict(
        source=_PORTAL + "reporte-de-informacoes",
        window_start=first.isoformat(),
        window_end=last.isoformat(),
        partial=until < last.isoformat() if until else None,
        pair_comparison="institution_only",
    )
    if dataset == "mqd":
        return dict(
            **common,
            grain=["day", "institution", "api_family"],
            measure="fulfilled_obligations",
            unit="percent",
            aggregation="fulfilled_over_applicable",
            minimum=_MQD_MINIMUM / 100,
            no_obligations="undefined",
            entity_check="institution_or_conglomerate",
        )
    deadlines = {key: value / 100 for key, value in _MINIMUMS.items()}
    if dataset == "reporte-diario":
        return dict(
            **common,
            grain=["day", "institution", "endpoint", "method"],
            measure="timely_participations",
            roles=["client", "server"],
            unit="percent",
            aggregation="ratio_of_sums",
            numerator=["matched_on_time", "unmatched_on_time"],
            denominator=["matched", "unmatched", "inconsistent", "missing"],
            minimums=deadlines,
        )
    return dict(
        **common,
        grain=["month", "institution"],
        measure="pcm_score_and_status",
        unit="points_0_10",
        aggregation="official_score",
        score_basis="seven_days",
        status_source="published",
        status_minimums=deadlines,
        missing_next_day_08="keep_published_status",
        index_source=_PORTAL + "nota-geral-de-resiliencia",
        index_component="official_pcm_mqd_minimum_when_both_present",
    )


def _ratio(n, total, minimum):
    defined = n is not None and total is not None and total > 0
    return dict(
        numerator=n,
        denominator=total,
        rate=n / total if defined else None,
        meets_minimum=100 * n >= minimum * total if defined else None,
    )


def _sum_known(counts):
    if not counts or None in counts:
        return None
    return sum(counts)


def participation_rate(groups, deadline):
    """Um prazo, grupos disjuntos de uma instituição já conferidos no dicionário.

    Cada tripla traz pareados no prazo, sem par no prazo e total de participações
    (inclusive inconsistentes e faltantes). Nunca somar janelas cumulativas.
    """
    timely, totals = [], []
    for matched, unmatched, total in groups:
        counts = [v for v in (matched, unmatched, total) if v is not None]
        if any(type(v) is not int or v < 0 for v in counts):
            raise ValueError("Contagem inválida de participações")
        if total is not None and (matched or 0) + (unmatched or 0) > total:
            raise ValueError("Reportes no prazo excedem o total")
        timely.append(_sum_known([matched, unmatched]))
        totals.append(total)
    return _ratio(_sum_known(timely), _sum_known(totals), _MINIMUMS[deadline])


def pcm_context(*, score, status, monthly_rates):
    """Preservar a entrega mensal e identificar uma conferência local independente."""
    missing = [key for key in _MINIMUMS if monthly_rates.get(key) is None]
    for key in _MINIMUMS:
        value = monthly_rates.get(key)
        if value is not None and not 0 <= value <= 1:
            raise ValueError("Taxa mensal fora do intervalo")
    return dict(
        published_score=score,
        published_status=status,
        missing_rates=missing,
        calculated_compliance=None
        if missing
        else all(monthly_rates[key] >= minimum / 100 for key, minimum in _MINIMUMS.items()),
    )


def obligation_rate(obligations, *, families=None):
    """Mapa conferido de (dia, família) para cumprimento de uma entidade.

    None indica dados ausentes. Somente um mapa completo pode atestar ausência
    de obrigações. As rotas selecionam famílias e não entram na contagem.
    """
    if obligations is None:
        return dict(state="missing_data", **_ratio(None, None, _MQD_MINIMUM))
    values = [
        value
        for (_, family), value in obligations.items()
        if families is None or family in families
    ]
    if any(v is not None and type(v) is not bool for v in values):
        raise ValueError("Cumprimento de obrigação inválido")
    count = _sum_known(values) if values else 0
    state = "observed" if values else "no_obligations"
    return dict(
        state="missing_data" if count is None else state,
        **_ratio(count, len(values), _MQD_MINIMUM),
    )
