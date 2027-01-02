"""Contratos conceituais de reporte. As edições ainda exigem validação do dicionário."""

from .analysis import _calendar

_PORTAL = "https://dados.openfinancebrasil.org.br/portal-de-dados/resiliencia-de-apis/"
REPORTING = {
    "reporte-diario": "Conferir papéis, método e contadores cumulativos de cada prazo.",
    "reporte-nota": "Conferir instituição, nota PCM e origem do status mensal.",
    "mqd": "Conferir entidade e obrigações aplicáveis por família e dia.",
}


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
            minimum=0.95,
            no_obligations="undefined",
            entity_check="institution_or_conglomerate",
        )
    deadlines = dict(next_day_08=0.95, seven_days=0.99)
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
