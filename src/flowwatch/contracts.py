"""Parâmetros compartilhados da investigação."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Query:
    client: str
    server: str
    before: str
    after: str
    cutoff: int = 500
