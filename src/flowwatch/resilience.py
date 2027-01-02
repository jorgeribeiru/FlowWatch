"""Metodologia publicada. Não define o esquema físico das edições ainda indisponíveis."""

from datetime import timedelta

from .analysis import _calendar

_DAILY = {
    "disponibilidade-diaria": ("availability", "percent", "mean_endpoint_days"),
    "tempo-de-resposta-diario": ("p95", "ms", "volume_weighted_p95_sla_ratio"),
    "sobrecarga-diaria": ("http_529", "percent", "ratio_of_sums"),
}
_SCORE_SCOPE = {
    "disponibilidade-nota-do-mes": "server",
    "disponibilidade-nota-de-90-dias": "server",
    "sobrecarga-nota": "server",
    "tempo-de-resposta-nota": "entity_level",
    "nota-de-resiliencia": "institution",
}
RESILIENCE = _DAILY.keys() | _SCORE_SCOPE.keys()


def methodology(dataset, month, until):
    """Janela esperada e nível de comparação, sem atribuir uma nota a um par."""
    first, last, _, _ = _calendar(month)
    if dataset == "disponibilidade-nota-de-90-dias":
        first = last - timedelta(days=89)
    details = {}
    if dataset in _DAILY:
        measure, unit, aggregation = _DAILY[dataset]
        grain = ["day", "server", "endpoint", "method"]
        comparison = "no_method_mapping"
    else:
        measure, unit, aggregation = "score", "points_0_10", "official_score"
        scope = _SCORE_SCOPE[dataset]
        comparison = f"{scope}_only"
        if scope == "entity_level":
            grain = ["month", "level", "entity"]
            details["levels"] = ["institution", "conglomerate", "chair"]
        else:
            grain = ["month", scope]
    return dict(
        grain=grain,
        measure=measure,
        unit=unit,
        aggregation=aggregation,
        window_start=first.isoformat(),
        window_end=last.isoformat(),
        partial=until < last.isoformat() if until else None,
        pair_comparison=comparison,
        **details,
    )


def next_step(row, inconclusive):
    if inconclusive:
        return "Repetir a descoberta da competência."
    if row["status"] == "failed":
        return "Conferir o motivo e a integridade do original antes de repetir a coleta."
    if row["status"] == "missing_file":
        return "Rever a publicação do conjunto na competência."
    if not row.get("original"):
        return "Repetir a sincronização quando o portal publicar o arquivo."
    if not row["original"].get("dictionary_sha256"):
        return "Obter o LEIA-ME da edição e conferir o dicionário."
    return "Validar o dicionário e reconciliar a edição antes de habilitar indicadores."
