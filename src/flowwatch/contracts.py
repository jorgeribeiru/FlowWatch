"""Parâmetros compartilhados da investigação."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from uuid import UUID

DEFAULT_DB = Path(".local/flowwatch.duckdb")


class MissingCoverage(ValueError):
    """Não há observação do par para ao menos um período solicitado."""


@dataclass(frozen=True)
class Query:
    client: str
    server: str
    before: str
    after: str
    cutoff: int = 500


def validate(q: Query) -> None:
    for role, value in (("iniciador", q.client), ("detentor", q.server)):
        try:
            if str(UUID(value)) != value:
                raise ValueError
        except ValueError as exc:
            raise ValueError(f"UUID inválido para {role}. Use o formato canônico.") from exc
    for month in (q.before, q.after):
        try:
            if len(month) != 7 or date.fromisoformat(month + "-01").isoformat()[:7] != month:
                raise ValueError
        except ValueError as exc:
            raise ValueError("Mês inválido. Use AAAA-MM.") from exc
    if q.before >= q.after:
        raise ValueError("O mês inicial deve anteceder o final.")
    if type(q.cutoff) is not int or q.cutoff < 1:
        raise ValueError("O corte deve ser um inteiro positivo.")
