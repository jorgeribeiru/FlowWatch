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
    "apenas na coorte completa."
)


def evidence(r: dict) -> dict:
    """Os ponteiros JSON referenciam os operandos sem duplicar o relatório."""
    f = r["filters"]
    entries = {}

    def add(code, path, scope, formula, unit, inputs, technical=False):
        query = "chamadas" if technical else "funil"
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

    for i, (key, scope) in enumerate(SCOPES.items(), 1):
        path = "/comparisons/" + key
        add(f"F{i}", path, scope, FUNNEL, "requisições, frações e p.p.", [path + "/periods"])
    add(
        "R",
        "/ranking",
        "Iniciador, por detentor e residual",
        RANK,
        "requisições, frações e p.p.",
        ["/ranking/rows", "/comparisons/initiator/periods"],
    )
    add(
        "S",
        "/stages",
        "Detentores no corte nos dois meses",
        "Para 05, 06 e 07, 100 × (etapa1/n1 − etapa0/n0), n = 04a.",
        "p.p.",
        ["/stages"],
    )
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


def narrative(r: dict) -> dict:
    f = r["filters"]
    pair = r["comparisons"]["pair"]
    delta = pair["delta_pp"]
    change = (
        "indefinida"
        if delta is None
        else ("em alta" if delta > 0 else "em queda" if delta < 0 else "estável")
    )
    declines = [s for s in r["stages"] if s["05"] is not None and s["05"] < 0]
    improved = {
        x["id"] for x in r["ranking"]["rows"] if x["rate_pp"] is not None and x["rate_pp"] > 0
    }
    contrast = sum(s["id"] in improved for s in declines)
    contrary = [
        f"Entre os {len(r['stages'])} detentores no corte, o alcance de 05 caiu em {len(declines)}. "
        f"Em {contrast} desses casos a conversão final subiu [S, R]."
    ]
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
    check = "Verificar a emissão de 05 e 09a por versão no iniciador. "
    if delta is None:
        check += "Conferir a cobertura e a base 04a antes de interpretar a variação."
    elif delta < 0:
        check += "Comparar 06 e 07 por canal e versão com rastros internos."
    else:
        check += "Conferir a origem do volume semanal e comparar a composição de canais com a do período anterior."
    volume = "caiu" if pair["delta_y"] < 0 else "subiu" if pair["delta_y"] > 0 else "ficou estável"
    return {
        "question": f"Como variaram volume e conversão de {r['client_name']} para {r['server_name']} entre {f['before']} e {f['after']}?",
        "finding": f"Conversão do par {change} [F1]. O volume da etapa 10 {volume}. O cenário [V] separa os efeitos de duração, volume semanal e taxa.",
        "counterevidence": contrary,
        "hypotheses": [
            "A cobertura dos eventos de redirecionamento pode ter mudado [S].",
            "A composição de canais ou versões pode explicar diferenças nas etapas de autenticação [F1, F3, F4].",
        ],
        "next_check": check,
        "limitations": limits,
    }
