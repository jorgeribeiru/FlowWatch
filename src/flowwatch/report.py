"""Renderização de um resultado v1 sem acesso ao banco."""

from html import escape

from .evidence import SCOPES, partial_funnel


def number(value, digits=2):
    if value is None:
        return "—"
    return f"{value:,.{digits}f}".translate(str.maketrans(",.", ".,"))


def percent(value, digits=2):
    return "—" if value is None else number(value * 100, digits) + "%"


def table(header, rows):
    def line(cells):
        return "| " + " | ".join(str(x) if x is not None else "—" for x in cells) + " |"

    return [line(header), line(["---"] * len(header)), *map(line, rows), ""]


def label(text):
    return escape(text).replace("|", "&#124;").replace("\n", " ").replace("\r", " ")


def _comparisons(r):
    comp = r["comparisons"]
    rows, notes = [], []
    for i, (k, scope) in enumerate(SCOPES.items(), 1):
        c = comp[k]
        counts = [
            f"{number(p['y'], 0)} / {number(p['n'], 0)} ({percent(p['rate']) if p['n'] else 'taxa indefinida'})"
            if p["n"] is not None
            else "—"
            for p in c["periods"]
        ]
        rows.append(
            [
                f"F{i} · {scope}",
                *counts,
                number(c["delta_y"], 0),
                number(c["delta_pp"]),
                percent(c["relative_change"]),
            ]
        )
        if c["reason"]:
            notes.append(f"- F{i} · {c['reason']}")
    f = r["filters"]
    lines = [
        "## Conversão e volume",
        "",
        "Consentimentos autorizados ou utilizados (10) sobre pedidos válidos (04a).",
        "",
        *table(["Grupo", f["before"], f["after"], "Δ 10", "Δ p.p.", "Δ relativa da taxa"], rows),
        *notes,
        "",
        "### Etapas do par [F1]",
        "",
    ]
    a, b = comp["pair"]["periods"]
    lines += table(
        ["Etapa", f["before"], f["after"]],
        [
            [k, a["stages"].get(k), b["stages"].get(k)]
            for k in sorted(a["stages"].keys() | b["stages"].keys())
        ],
    )
    lines += ["### Variação do alcance sobre 04a em pontos percentuais [F1, F3, F4]", ""]
    return lines + table(
        ["Grupo", "05", "06", "07", "09a"],
        [
            [SCOPES[k], *[number(comp[k]["reach_delta_pp"][s]) for s in ("05", "06", "07", "09a")]]
            for k in ("pair", "without_server", "others_to_server")
        ],
    )


def _funnel(r):
    coverage = r.get("funnel_coverage", [])
    lines = []
    if any(p["dados_ate"] for p in coverage):
        states = {True: "Fechado", False: "Parcial", None: "Data não informada"}
        lines += ["## Cobertura do funil", ""]
        lines += table(
            ["Mês", "Dados até", "Situação"],
            [[p["month"], p["dados_ate"], states[p["closed"]]] for p in coverage],
        )
    if partial_funnel(r):
        lines += ["### Contagens disponíveis do par [F1]", ""]
        return lines + table(
            ["Mês", "Pedidos válidos (04a)", "Consentimentos (10)"],
            [
                [p["month"], counts["n"], counts["y"]]
                for p, counts in zip(coverage, r["comparisons"]["pair"]["periods"], strict=True)
            ],
        )
    return lines + _comparisons(r) + _ranking(r) + _volume(r["volume"])


def _ranking(r):
    rank = r["ranking"]
    c0, c1 = rank["coverage"]
    coverage = [percent(c) if c is not None else "indefinida por falta de base" for c in (c0, c1)]
    lines = [
        "## Contribuição por detentor [R]",
        "",
        f"Corte de {rank['cutoff']} pedidos válidos em ambos os meses. "
        f"Cobertura inicial {coverage[0]} e final {coverage[1]}.",
        "Sem base 04a positiva do iniciador nos dois meses, não é possível decompor a variação da taxa."
        if rank["rate_pp"] is None
        else f"Efeito de taxa de {number(rank['rate_pp'], 3)} p.p. e composição de {number(rank['mix_pp'], 3)} p.p.",
        "",
    ]
    lines += table(
        [
            "Detentor",
            "Taxa anterior",
            "Taxa atual",
            "Peso anterior",
            "Peso atual",
            "Taxa (p.p.)",
            "Composição (p.p.)",
        ],
        [
            [
                label(x["name"]),
                percent(x["rate0"]),
                percent(x["rate1"]),
                percent(x["weight0"]),
                percent(x["weight1"]),
                number(x["rate_pp"], 3),
                number(x["mix_pp"], 3),
            ]
            for x in rank["rows"]
        ],
    )
    lines += [f"- {label(x['name'])} · {x['reason']}" for x in rank["rows"] if x["reason"]]
    if "S" not in r["evidence"]:
        return lines
    lines += [
        "",
        "### Variação do alcance sobre 04a [S]",
        "",
        "05 mede o registro de direcionamento. 06 e 07 medem início e conclusão da autenticação. Cada etapa usa a mesma base.",
        "",
    ]
    return lines + table(
        ["Detentor", "05 (p.p.)", "06 (p.p.)", "07 (p.p.)"],
        [
            [label(s["name"]), number(s["05"]), number(s["06"]), number(s["07"])]
            for s in r["stages"]
        ],
    )


def _volume(v):
    lines = ["## Cenário do par [V]", ""]
    lines += table(
        ["Início", "Fim", "Semanas", "04a por semana", "10 por semana"],
        [
            [p["start"], p["end"], p["weeks"], number(p["n_week"]), number(p["y_week"])]
            for p in v["periods"]
        ],
    )
    if v["reason"]:
        lines += [v["reason"], ""]
    if v["expected"] is None:
        return lines + [
            f"O efeito da duração da janela ainda pode ser calculado e equivale a {number(v['duration'])} requisições.",
            "",
        ]
    last_step = "Resíduo aritmético" if v["reason"] else "Conversão"
    lines += [
        "Efeito sequencial na etapa 10, em requisições. A ordem altera a divisão dos efeitos.",
        "",
        f"1. Duração da janela · {number(v['duration'])}",
        f"2. Volume semanal da base · {number(v['intensity'])}",
        f"3. {last_step} · {number(v['conversion'])}",
        "",
        f"Com a taxa anterior aplicada à base atual, a estimativa é de {number(v['expected'])} consentimentos. "
        f"Observado menos esperado = {number(v['difference'])}.",
        "",
    ]
    return lines


def _coverage(rows):
    statuses = {
        "missing_file": "Arquivo ausente",
        "out_of_scope": "Par fora do recorte",
        "no_records": "Sem registros do par na rota",
        "observed": "Com registros do par na rota",
    }
    body = []
    for row in rows:
        source = f"v{row['version']}" if row["version"] is not None else "—"
        if row["status"] == "out_of_scope":
            source += " (recorte excluído)"
        period = row["start"] + " a " + row["end"]
        body.append(
            [period, statuses[row["status"]], source, row["observed_days"], row.get("dados_ate")]
        )
    lines = ["### Cobertura das chamadas", ""]
    lines += table(
        ["Período consultado", "Situação", "Edição", "Dias com registro", "Dados até"], body
    )
    zero = [day for row in rows for day in row["zero_valid_dates"]]
    if zero:
        lines += ["Zero chamadas válidas em " + ", ".join(zero) + ". Esses dias têm registro.", ""]
    return lines


def _technical(t):
    lines = [
        "## Chamadas do par" + (" [T]" if t["available"] else ""),
        "",
        "`pcm_reports_payments` · `/payments/v5/consents`. Contagens apenas em dias observados.",
        "",
    ]
    if "coverage" in t:
        lines += _coverage(t["coverage"])
    if not t["available"]:
        return lines + [t["reason"], ""]
    for key, title in (
        ("cohorts", "Coorte do funil"),
        ("comparable", "Últimos 28 dias da coorte"),
        ("civil", "Mês civil"),
    ):
        lines += [f"### {title}", ""]
        lines += table(
            ["Período", "Válidas", "Sucessos", "Falhas", "Taxa de falha", "Dias ausentes"],
            [
                [
                    w["start"] + " a " + w["end"],
                    w["valid"],
                    w["success"],
                    w["failures"],
                    percent(w["failure_rate"], 3),
                    ", ".join(w["missing"]) or "Nenhum",
                ]
                for w in t[key]
            ],
        )
        if key == "cohorts":
            statuses = {True: "confere", False: "diverge", None: "sem cobertura para concluir"}
            lines += [
                f"- Até {w['end']} · comparação com 01 e 02 {statuses[w['matches_funnel']]}"
                for w in t[key]
            ]
            lines.append("")
    return lines


def markdown(r: dict) -> str:
    f, n = r["filters"], r["narrative"]
    lines = [
        "# FlowWatch · Pagamentos com redirecionamento",
        "",
        label(n["question"]),
        "",
        f"Iniciador `{f['client']}` · Detentor `{f['server']}` · Fluxo `{f['fluxo']}`",
        "",
        n["finding"],
        "",
        *_funnel(r),
        *_technical(r["technical"]),
    ]
    for key, title in [
        ("counterevidence", "Evidências contrárias e ressalvas"),
        ("hypotheses", "Hipóteses a testar"),
        ("limitations", "Limites"),
    ]:
        items = ["- " + item for item in n[key]]
        if key == "hypotheses" and not items:
            if partial_funnel(r):
                items = ["A análise de hipóteses aguarda o fechamento do funil."]
            else:
                items = ["Não há evidência suficiente para formular uma hipótese sobre o par."]
        lines += [f"## {title}", "", *items, ""]
    lines += [
        "## Próxima verificação",
        "",
        n["next_check"],
        "",
        "## Evidências",
        "",
        "No JSON associado, consulte `evidence` pelo código da tabela. "
        "Os campos `inputs` e `result` são caminhos no JSON. Em `queries`, abra o SQL e os parâmetros pelo nome da consulta.",
        "",
    ]
    for code, item in r["evidence"].items():
        formula = (
            "Mesma fórmula de F1." if code in ("F2", "F3", "F4", "F5", "F6") else item["formula"]
        )
        lines += [f"- **{code}** · `{item['result']}` · consulta `{item['query']}` · {formula}"]
    lines += [
        "",
        "### Fontes ativas",
        "",
        "Open Finance Brasil · Estudo independente. "
        + (
            "Arquivos integrais das competências selecionadas."
            if r["profile"] == "integral"
            else "O recorte de chamadas é parcial."
        ),
        "",
    ]
    observed = r["evidence"].get("T", {}).get("sources", [])
    for s in r["sources"]:
        role = ""
        if s["kind"] == "chamadas":
            role = " · valores de [T]" if s["arquivo"] in observed else " · apenas cobertura"
        lines.append(f"- `{s['arquivo']}` · v{s['versao']} · SHA-256 `{s['sha256']}`{role}")
    return "\n".join(lines) + "\n"
