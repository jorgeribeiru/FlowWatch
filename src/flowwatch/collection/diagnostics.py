"""Filtros, indicadores de cobertura e lacunas por conjunto e competência."""

import re
from calendar import monthrange
from datetime import date
from pathlib import Path

from .. import reporting, resilience
from ..analysis import _calendar
from ..portal import MONTH, SLUG
from ..storage.artifacts import store_path
from .inventory import _load

INSTITUTIONAL = {"chamadas-de-apis", "consentimentos"}


def _methodology(dataset, month, until):
    """Calendário da metodologia pública, independente da existência de medições."""
    if dataset == "consentimentos":
        _, _, start, last = _calendar(month)
        return dict(
            grain=["day", "institution", "role"],
            aggregation="snapshot",
            window_start=start.isoformat(),
            window_end=last.isoformat(),
            partial=until < last.isoformat() if until else None,
        )
    _, last, _, _ = _calendar(month)
    return dict(
        grain=["day", "base", "institution", "role", "endpoint", "method", "http_status"],
        aggregation="sum_single_role",
        window_start=month + "-01",
        window_end=last.isoformat(),
        partial=until < last.isoformat() if until else None,
    )


def _inconclusive(state, month):
    return month in state.get("inconclusive_months", ()) or (
        state.get("catalog_unreadable", False) and month not in state.get("confirmed_months", ())
    )


def coverage(db: Path, *, dataset=None, start=None, end=None):
    """Fotografia da coleta e edição analítica efetivamente selecionada no DuckDB."""
    dataset = _validate(dataset, start, end)
    state = _load(db)
    result = []
    for _, row in sorted(state["rows"].items()):
        if not _selected(row, dataset, start, end):
            continue
        active = row.get("active") if db.is_file() else None
        edition = active or row.get("original") or {}
        until = edition.get("dados_ate")
        if row["dataset"] in INSTITUTIONAL:
            row["methodology"] = _methodology(row["dataset"], row["month"], until)
        metrics = []
        if active:
            if row["dataset"] == "funil-de-conversao":
                metrics = ["stages"]
                if active["payment"] and _closed(until):
                    metrics.append("payment_conversion")
            else:
                metrics = ["volumes"]
                if active["payment"]:
                    metrics.append("payment_calls")
        preserved = bool(edition) and (store_path(db) / edition["path"]).is_file()
        for original in row.get("editions", {}).values():
            original["preserved"] = (store_path(db) / original["path"]).is_file()
        if row["status"] == "preserved" and not preserved:
            row.update(status="failed", reason="Original local ausente")
        name = row["dataset"]
        if name in resilience.RESILIENCE or name in reporting.REPORTING:
            family = reporting if name in reporting.REPORTING else resilience
            row["methodology"] = family.methodology(name, row["month"], until)
            row["next_step"] = resilience.next_step(row, _inconclusive(state, row["month"]))
            if name in reporting.REPORTING:
                row["next_step"] += " " + reporting.REPORTING[name]
        result.append(
            {
                **row,
                "scope": "integral",
                "validated": bool(active),
                "preserved": preserved,
                "version": edition.get("version"),
                "dados_ate": until,
                "last_success": row.get("last_success") or edition.get("collected"),
                "last_attempt": row.get("last_attempt"),
                "indicators": metrics,
            }
        )
    return dict(
        profile="integral",
        checked_at=state.get("checked_at"),
        rows=result,
        **_diagnose(state, state["rows"].values(), dataset, start, end),
    )


def _ordinal(month):
    return int(month[:4]) * 12 + int(month[5:]) - 1


def _label(n):
    return f"{n // 12:04d}-{n % 12 + 1:02d}"


def _diagnose(state, inventory, dataset, start, end):
    """Comparar cada conjunto com a mesma janela sem fabricar linhas de dados."""
    unknown = set(state.get("inconclusive_months", []))
    result = dict(
        issues=list(state["issues"]),
        gaps=[],
        confirmed_months=state.get("confirmed_months", []),
        inconclusive_months=sorted(unknown),
        catalog_unreadable=state.get("catalog_unreadable", False),
    )
    if start or end:
        requested = dataset[0] if len(dataset) == 1 else list(dataset) or None
        result["requested"] = dict(dataset=requested, start=start, end=end)
    names = dataset or (state.get("catalog_datasets", []) if start or end else ())
    months = {name: set() for name in names}
    missing = {}
    bounds = set()
    for row in inventory:
        month = row["month"]
        if dataset and row["dataset"] not in dataset:
            continue
        bounds.add(month)
        available = months.setdefault(row["dataset"], set())
        if not row.get("missing") or row.get("active") or row.get("original"):
            available.add(month)
        elif month not in unknown:
            missing.setdefault(row["dataset"], set()).add(month)
    first = start or min(bounds, default=None)
    last = end or max(bounds, default=None)
    if result["catalog_unreadable"]:
        # Sem o próprio índice, só há evidência para o intervalo do acervo local.
        if not bounds:
            return result
        first, last = max(first, min(bounds)), min(last, max(bounds))
        if first > last:
            return result
    elif (not first or not last or first > last) and any(
        (not start or m >= start) and (not end or m <= end) for m in unknown
    ):
        return result
    if not months and (start or end):
        months[None] = set()
    for name, present in sorted(months.items()):
        if result["catalog_unreadable"] and result["confirmed_months"]:
            # Não estender o acervo até uma página histórica isolada. Ausências
            # identificadas nas páginas lidas continuam registradas por conjunto.
            ranges = []
            for month in sorted(missing.get(name, ())):
                if first <= month <= last:
                    if ranges and _ordinal(ranges[-1][1]) + 1 == _ordinal(month):
                        ranges[-1] = (ranges[-1][0], month)
                    else:
                        ranges.append((month, month))
        elif not first or not last or first > last:
            ranges = [(start, end)]
        else:
            ranges = []
            cursor = _ordinal(first)
            # Uma consulta inconclusiva interrompe a lacuna sem indicar observação.
            excluded = sorted(_ordinal(m) for m in present | unknown if first <= m <= last)
            for month in [*excluded, _ordinal(last) + 1]:
                if cursor < month:
                    ranges.append((_label(cursor), _label(month - 1)))
                cursor = month + 1
        for left, right in ranges:
            result["gaps"].append(dict(dataset=name, start=left, end=right, status="missing_file"))
            result["issues"].append(
                f"Sem registro no inventário para {name or 'todos os conjuntos'} "
                f"de {left or 'início'} a {right or 'fim'}."
            )
    return result


def _closed(until):
    if not until:
        return False
    day = date.fromisoformat(until)
    return day.day == monthrange(day.year, day.month)[1]


def _validate(dataset, start, end):
    names = (dataset,) if isinstance(dataset, str) else dataset or ()
    if any(not isinstance(name, str) or not re.fullmatch(SLUG, name) for name in names):
        raise ValueError("Identificador de conjunto inválido.")
    for month in (start, end):
        if month is not None and not re.fullmatch(MONTH, month):
            raise ValueError("Use competências AAAA-MM.")
    if start and end and start > end:
        raise ValueError("Período invertido.")
    return tuple(dict.fromkeys(names))


def _selected(row, dataset, start, end):
    return (
        (not dataset or row["dataset"] in dataset)
        and (not start or row["month"] >= start)
        and (not end or row["month"] <= end)
    )
