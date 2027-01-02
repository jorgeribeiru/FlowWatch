"""Confronto mensal dos pares identificados com a tabela de rede do LEIA-ME."""

from calendar import monthrange
from datetime import date

from .storage import sources
from .storage.archives import network_totals as network_totals


def _balance(row, ref, source):
    until = source.get("dados_ate")
    date_end = date.fromisoformat(until) if until else None
    expected, network, difference = ref or (None, None, None)
    if source["cobertura"] != "integral":
        status = "recorte_parcial"
    elif not date_end or date_end.day != monthrange(date_end.year, date_end.month)[1]:
        status = "mes_incompleto"
    elif not ref:
        status = "sem_referencia"
    elif row["validas"] is None:
        status = "sem_registro"
    elif row["validas"] != expected or network - expected != difference:
        status = "diverge"
    else:
        status = "confere"
    return dict(
        **row,
        versao=source["versao"],
        sha256=source["sha256"],
        dados_ate=until,
        arquivo=source["arquivo"],
        cobertura=source["cobertura"],
        validas_declaradas=expected,
        validas_rede=network,
        diferenca_declarada=difference,
        sem_par=difference if status == "confere" else None,
        status=status,
    )


def call_balance(con, rows, filters):
    """Nunca distribuir diferenças entre instituições nem preencher ausência com zero."""
    active = {s["mes"]: s for s in sources(con) if s["kind"] == "chamadas"}
    observed = {(r["mes"], r["base"]): r for r in rows}
    references = {}
    if ("referencias_rede",) in con.sql("SHOW TABLES").fetchall():
        for month, base, pairs, network, delta in con.sql("""
            SELECT mes, base, pares, rede, diferenca FROM referencias_rede
            JOIN fontes_ativas USING (mes, versao, sha256) WHERE kind='chamadas'
        """).fetchall():
            if (
                filters.get("start", month) <= month <= filters.get("end", month)
                and filters.get("base", base) == base
            ):
                references[month, base] = (pairs, network, delta)
    result = []
    for month, base in sorted(observed.keys() | references.keys()):
        row = observed.get((month, base), dict(mes=month, base=base, validas=None, linhas=0))
        result.append(_balance(row, references.get((month, base)), active[month]))
    return result
