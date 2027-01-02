"""Confronto mensal dos pares identificados com a tabela de rede do LEIA-ME."""

import re
from calendar import monthrange
from datetime import date

from .storage import sources

_LABELS = {
    "Dados do cliente": "pcm_reports_clients",
    "Portabilidade de crédito": "pcm_reports_credit_portability",
    "Iniciação de pagamentos": "pcm_reports_payments",
    "Segurança": "pcm_reports_security",
}
_COUNT = r"(?:[0-9]+|[0-9]{1,3}(?:\.[0-9]{3})+)"


def network_totals(text):
    """Aceitar só a tabela identificada da edição. Não adivinhar um leiaute novo."""
    marker = "A CONTA COM AS TELAS, NESTE MÊS"
    if text.count(marker) != 1:
        return {}
    section = text.split(marker)[1].split("2. PERÍODO E VERSÃO")[0]
    lines = [" ".join(line.split()) for line in section.splitlines()]
    header = "grupo de APIs este arquivo telas diferença"
    if lines.count(header) != 1:
        return {}
    result = {}
    for line in lines[lines.index(header) + 1 :]:
        if not line:
            break
        fields = line.rsplit(" ", 3)
        if len(fields) != 4 or fields[0] not in _LABELS:
            return {}
        base = _LABELS[fields[0]]
        if base in result or not all(len(n) <= 25 and re.fullmatch(_COUNT, n) for n in fields[1:]):
            return {}
        values = tuple(int(n.replace(".", "")) for n in fields[1:])
        if any(n >= 2**63 for n in values):
            return {}
        result[base] = values
    return result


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
