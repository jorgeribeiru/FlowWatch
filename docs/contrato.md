# Contrato local v1
Python 3.12, DuckDB. Erros de entrada e de cobertura do funil levantam ValueError com motivo. Sem efeito lateral na importação de módulos. Usar parâmetros SQL. Resultados são dicts serializáveis em JSON estrito, sem relógio. Datas ISO, meses AAAA-MM, taxas como frações e efeitos em pontos percentuais.

## Ingestão
flowwatch.ingest.load(data_dir: Path, db: Path) -> list[dict] recebe entrada/ e retorna metadados ativos. flowwatch.ingest.sources(con) -> list[dict] retorna os mesmos metadados ordenados, com chaves kind ("funil" ou "chamadas"), mes, versao (inteiro), arquivo (caminho relativo), sha256, bytes, linhas, cobertura. O manifesto de fontes e SHA256SUMS estão ao lado de entrada/. Revisões atômicas e idempotentes.
Views funil e chamadas mostram apenas partições ativas. Colunas originais do CSV mais versao (inteiro). Texto salvo data (DATE), requisicoes e chamadas (BIGINT), ordem_da_etapa (inteiro). Manter todas as linhas de chamadas. Classe vazia nos sucessos.

## Análise
flowwatch.analysis.analyze(con, q: flowwatch.contracts.Query) -> dict. A conexão DuckDB é aberta pelo chamador. Retornar os blocos abaixo. Índices 0 e 1 sempre antes e depois. Usar null e motivo para indefinições. A camada de serviço adiciona filtros, fontes e parecer.
- comparisons mapeia pair, initiator, without_server, others_to_server, ecosystem, without_pair para {periods: [{n,y,rate,stages}, ...], delta_pp, delta_y, relative_change}. n é 04a, y é 10, stages mapeia código para contagem. relative_change é variação relativa da taxa.
- ranking contém rows (lista de {id,name,n0,n1,y0,y1,rate0,rate1,weight0,weight1,rate_pp,mix_pp}, residual com id "other"), coverage [frações], rate_pp e mix_pp totais, cutoff.
- stages lista {id,name,05,06,07} para detentores no corte, valores em variação de alcance em p.p.
- volume contém periods [{start,end,weeks,n_week,y_week},...], expected, difference (observado menos esperado), duration, intensity e conversion em contagens da etapa 10.
- technical contém available (bool), reason, daily [{date,valid,success,failures}], civil, cohorts e comparable (três listas de duas janelas {start,end,valid,success,failures,missing}, missing lista de datas ausentes). Se ausente, listas vazias. comparable usa os últimos 28 dias de cada coorte. 
- queries mapeia identificadores de consultas para SQL e parâmetros efetivamente usados, para referência no parecer.
## Aplicação
flowwatch.service.investigate(db: Path, q: Query) retorna os blocos acima com filters, sources, evidence, narrative e schema_version. CLI uv run flowwatch load --data-dir DIR, investigate --client UUID --server UUID --before AAAA-MM --after AAAA-MM, verify --db PATH e demo --data-dir DIR. Todas aceitam --db, investigações aceitam --cutoff e --output-dir. verify confere a base local. Testes reais via FLOWWATCH_KIT apontando à raiz do kit.
