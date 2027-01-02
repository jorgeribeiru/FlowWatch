"""Cada banco contém um único escopo, inclusive bancos legados da Sprint 01."""

from pathlib import Path

import duckdb

from ..contracts import DEFAULT_DB

DATABASES = {"demo": DEFAULT_DB, "integral": Path(".local/integral.duckdb")}


def profile(con: duckdb.DuckDBPyConnection) -> str | None:
    tables = {row[0] for row in con.execute("SHOW TABLES").fetchall()}
    if not tables:
        return None
    if "flowwatch_profile" in tables:
        rows = con.execute("SELECT profile FROM flowwatch_profile").fetchall()
        if len(rows) == 1 and rows[0][0] in DATABASES:
            return rows[0][0]
    elif {"revisoes", "historico_funil", "historico_chamadas"} <= tables:
        return "demo"
    raise ValueError("Banco sem perfil FlowWatch reconhecido. Selecione outro arquivo.")


def ensure_profile(con: duckdb.DuckDBPyConnection, requested: str) -> None:
    """Executar dentro da transação, antes de alterar tabelas ou views."""
    current = profile(con)
    if requested not in DATABASES or current not in (None, requested):
        raise ValueError(
            f"Perfil incompatível. Banco {current}, carga {requested}. Use outro --db."
        )
    con.execute("CREATE TABLE IF NOT EXISTS flowwatch_profile (profile VARCHAR PRIMARY KEY)")
    con.execute("INSERT OR IGNORE INTO flowwatch_profile VALUES (?)", [requested])
