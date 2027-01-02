"""Fontes ativas e esquemas dos dois perfis de armazenamento."""

from importlib.resources import files

import duckdb

KINDS = {"funil-de-conversao": "funil", "chamadas-entre-instituicoes": "chamadas"}


COLUMNS = {
    "funil": (
        "mes fluxo cliente_id cliente servidor_id servidor ordem_da_etapa etapa "
        "nome_da_etapa papel base requisicoes"
    ).split(),
    "chamadas": (
        "data base cliente_id cliente servidor_id servidor endpoint desfecho classe_de_erro chamadas"
    ).split(),
}
TYPES = {
    "data": "DATE",
    "ordem_da_etapa": "INTEGER",
    "requisicoes": "BIGINT",
    "chamadas": "BIGINT",
}


def sources(con: duckdb.DuckDBPyConnection) -> list[dict]:
    rows = con.execute("SELECT * FROM fontes_ativas ORDER BY mes, kind")
    fields = [column[0] for column in rows.description]
    return [dict(zip(fields, row, strict=True)) for row in rows.fetchall()]


def schema(name: str) -> str:
    return files(__package__).joinpath(name).read_text(encoding="utf-8")
