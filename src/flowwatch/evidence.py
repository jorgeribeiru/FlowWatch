"""Vínculos entre resultados, consultas e fórmulas. Contagens ficam no próprio resultado."""

SCOPES = {
    "pair": "Par selecionado",
    "initiator": "Iniciador completo",
    "without_server": "Iniciador sem o detentor",
    "others_to_server": "Demais iniciadores para o detentor",
    "ecosystem": "Ecossistema",
    "without_pair": "Ecossistema sem o par",
}

FUNNEL = "Σ10 / Σ04a. Alcance = Σetapa / Σ04a. Δ p.p. = 100 × (r1 − r0). Relativa = Δr / r0. Δ10 = y1 − y0."
RANK = (
    "Somar 04a (n) e 10 (y) por detentor. Agregar abaixo do corte em qualquer mês "
    "antes de dividir. r = y/n, w = n/Σn do iniciador. Cobertura = Σw destacados. "
    "Taxa = 100 × média(w) × Δr. Composição = 100 × média(r) × Δw. Totais por soma."
)
VOLUME = (
    "Semanas de sábado a sexta do mês de fechamento. Médias semanais = contagem / semanas. "
    "Na ordem, A = y0 × semanas1 / semanas0, B = n1 × y0 / n0. "
    "Duração = A − y0, intensidade = B − A, conversão = observado − esperado = y1 − B."
)
CALLS = (
    "Somar por dia e depois por intervalo inclusivo. Válidas = sucessos + erros server. "
    "Falha técnica = erros server / válidas. Comparar válidas e sucessos a 01 e 02 "
    "apenas na coorte completa de um funil fechado."
)


def partial_funnel(r: dict) -> bool:
    """Pareceres v1 anteriores à coleta não trazem a data de fechamento."""
    return any(p["closed"] is False for p in r.get("funnel_coverage", []))


def evidence(r: dict) -> dict:
    """Os ponteiros JSON referenciam os operandos sem duplicar o relatório."""
    f = r["filters"]
    entries = {}

    def add(code, path, scope, formula, unit, inputs, technical=False):
        query = "chamadas" if technical else "funil"
        if technical:
            src = [
                row["source"] for row in r["technical"]["coverage"] if row["status"] == "observed"
            ]
        else:
            src = [s["arquivo"] for s in r["sources"] if s["kind"] == query]
        entries[code] = {
            "result": path,
            "inputs": inputs,
            "scope": scope,
            "months": [f["before"], f["after"]],
            "filters": "/filters",
            "sources": src,
            "query": query,
            "formula": formula,
            "unit": unit,
        }

    partial = partial_funnel(r)
    formula = (
        "Contagens por etapa até a data informada. Taxa 10 / 04a só para mês fechado."
        if partial
        else FUNNEL
    )
    unit = "requisições e frações" if partial else "requisições, frações e p.p."
    for i, (key, scope) in enumerate(SCOPES.items(), 1):
        path = "/comparisons/" + key
        add(f"F{i}", path, scope, formula, unit, [path + "/periods"])
    if not partial:
        add(
            "R",
            "/ranking",
            "Iniciador, por detentor e residual",
            RANK,
            "requisições, frações e p.p.",
            ["/ranking/rows", "/comparisons/initiator/periods"],
        )
    if any(row[k] is not None for row in r["stages"] for k in ("05", "06", "07")):
        add(
            "S",
            "/stages",
            "Detentores no corte nos dois meses",
            "Para 05, 06 e 07, 100 × (etapa1/n1 − etapa0/n0), n = 04a.",
            "p.p.",
            ["/stages"],
        )
    if not partial:
        add(
            "V",
            "/volume",
            SCOPES["pair"],
            VOLUME,
            "semanas e requisições",
            ["/comparisons/pair/periods", "/volume/periods"],
        )
    if r["technical"]["available"]:
        add(
            "T",
            "/technical",
            "Par, pcm_reports_payments, /payments/v5/consents",
            CALLS,
            "chamadas e frações",
            ["/technical/daily", "/comparisons/pair/periods"],
            True,
        )
        entries["T"]["funnel_evidence"] = "F1"
    return entries


def _stage_findings(r: dict) -> tuple[list[str], list[str], list[str]]:
    """Separe o padrão entre detentores da evidência aplicável ao par selecionado."""
    rows = r["stages"]
    if not rows:
        note = "Nenhum detentor atingiu o corte nos dois meses. O ranking agrega todos no residual [R]."
        checks = ["Conferir os volumes de 04a por detentor antes de comparar etapas."]
        if r["filters"]["cutoff"] > 1 and r["comparisons"]["pair"]["delta_pp"] is not None:
            checks.append(
                "Para explorar bases menores, considere reduzir o corte em outra consulta."
            )
        return [note], [], checks

    server = r["filters"]["server"]
    comparable = {row["id"]: row["05"] for row in rows if row["05"] is not None}
    declines = {key for key, value in comparable.items() if value < 0}
    observed = []
    hypotheses = []
    checks = []
    if len(comparable) < len(rows):
        observed.append("Há detentores sem dados comparáveis da etapa 05 nos dois meses.")
    if comparable:
        if not any(comparable.values()):
            observed.append("O alcance de 05 permaneceu estável em todos os casos comparáveis [S].")
        elif not declines:
            observed.append(
                "Houve aumento de alcance em 05 e nenhuma queda nos casos comparáveis [S]."
            )
        else:
            improved = {
                row["id"]
                for row in r["ranking"]["rows"]
                if row["rate_pp"] is not None and row["rate_pp"] > 0
            }
            contrast = len(declines & improved)
            observed.append(
                f"O alcance de 05 caiu em {len(declines)} de {len(comparable)} casos comparáveis. "
                f"Em {contrast} desses casos, a conversão final subiu [S, R]."
            )
            if server in declines and len(declines) >= 2 and contrast:
                hypotheses.append(
                    "A cobertura dos registros de redirecionamento pode ter mudado [S, R]."
                )
                checks.append("Verificar a emissão de 05 e 09a por versão no iniciador.")

    if not any(row["id"] == server for row in rows):
        observed.append("O par selecionado ficou fora do corte para a comparação de etapas [R].")
    else:
        groups = ("pair", "without_server", "others_to_server")
        for stage in ("06", "07"):
            pair, other, peers = (r["comparisons"][k]["reach_delta_pp"][stage] for k in groups)
            if None not in (pair, other, peers) and pair * other < 0 and pair * peers < 0:
                hypotheses.append(
                    f"Na etapa {stage} de autenticação, o alcance do par variou em sentido oposto "
                    "ao dos dois grupos de referência. Diferenças de canal ou versão podem contribuir [F1, F3, F4]."
                )
                checks.append("Comparar 06 e 07 por canal e versão com rastros internos.")
                break
    return observed, hypotheses, checks


def narrative(r: dict) -> dict:
    f = r["filters"]
    pair = r["comparisons"]["pair"]
    if partial_funnel(r):
        return {
            "question": f"Quais dados estão disponíveis de {r['client_name']} para {r['server_name']} entre {f['before']} e {f['after']}?",
            "finding": f"{pair['reason']} A comparação mensal, o ranking e as projeções dependem do fechamento do funil.",
            "counterevidence": [
                "As chamadas têm cobertura própria. Datas ausentes não representam volume zero."
            ],
            "hypotheses": [],
            "next_check": "Repetir a consulta após a publicação do funil até o último dia do mês.",
            "limitations": ["As contagens parciais podem mudar em edições posteriores."],
        }
    delta = pair["delta_pp"]
    contrary, hypotheses, checks = _stage_findings(r)
    if r["technical"]["available"]:
        contrary.append("A série diária de chamadas não permite datar a variação da conversão [T].")
        a, b = r["technical"]["comparable"]
        if (
            not a["missing"]
            and not b["missing"]
            and None not in (a["failure_rate"], b["failure_rate"])
        ):
            direction = "aumentou" if b["failure_rate"] > a["failure_rate"] else "não aumentou"
            contrary.append(
                f"A taxa de falha técnica {direction} nas janelas comparáveis de 28 dias [T]."
            )
    else:
        contrary.append(
            "Sem série técnica do par, não é possível testar a hipótese de falha da API."
        )
    limits = [
        "A taxa mede requisições de consentimento autorizadas ou utilizadas. Não identifica pessoas, Pix liquidados ou prejuízo.",
        "Os registros das etapas são independentes. Os agregados não demonstram abandono, falha de autenticação ou causa.",
        "Não há chave individual entre funil e chamadas. Datas ausentes não representam volume zero.",
    ]
    if f["before"] <= "2026-10" <= f["after"]:
        limits.append(
            "A mudança de elegibilidade da PCM em 10/10/2026 pode afetar a comparação. Seu efeito não é mensurável aqui."
        )
    volume = "caiu" if pair["delta_y"] < 0 else "subiu" if pair["delta_y"] > 0 else "ficou estável"
    if delta is None:
        zero_months = [
            month
            for month, p in zip((f["before"], f["after"]), pair["periods"], strict=True)
            if p["n"] == 0
        ]
        finding = (
            f"Sem pedidos válidos em {' e '.join(zero_months)}, não é possível comparar "
            "as taxas nem o alcance das etapas do par [F1, V]."
        )
        if len(zero_months) == 2:
            volume = "foi zero nos dois meses"
        checks = ["Conferir a cobertura e a base 04a antes de interpretar a variação."]
    else:
        change = "em alta" if delta > 0 else "em queda" if delta < 0 else "estável"
        finding = f"Conversão do par {change} [F1]. O cenário [V] separa os efeitos de duração, volume semanal e taxa."
        if not checks:
            checks.append("Conferir o volume semanal e a cobertura das etapas nas duas janelas.")
    return {
        "question": f"Como variaram volume e conversão de {r['client_name']} para {r['server_name']} entre {f['before']} e {f['after']}?",
        "finding": f"{finding} O volume da etapa 10 {volume} [F1].",
        "counterevidence": contrary,
        "hypotheses": hypotheses,
        "next_check": " ".join(checks),
        "limitations": limits,
    }
