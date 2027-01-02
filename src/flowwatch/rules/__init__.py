"""Elegibilidade compartilhada pela análise e pela publicação de indicadores."""

# A cobertura exige ao menos uma base positiva. A análise também precisa dos
# pares elegíveis com 04a zero para explicar a taxa indefinida e a composição.
PAYMENT_PAIRS_SQL = """
SELECT mes, fluxo, cliente_id, servidor_id, max(requisicoes) FILTER (etapa='04a') AS n
FROM period
WHERE fluxo='pagamento' AND etapa IN ('04a','10') AND base IN ('PAYMENTS','PAYMENTS/SECURITY')
GROUP BY mes, fluxo, cliente_id, servidor_id
HAVING count(DISTINCT etapa) = 2
"""
