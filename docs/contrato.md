# Contrato local v1

Python 3.12 e DuckDB. Os resultados usam JSON estrito, datas ISO, meses AAAA-MM, taxas como frações e efeitos em pontos percentuais. Não há relógio de execução no resultado comparável. Os índices 0 e 1 correspondem a antes e depois. Taxas indefinidas são nulas e têm motivo. Os filtros inválidos geram `ValueError` e a ausência de funil gera sua subclasse `MissingCoverage`.

## Perfis da Sprint 02

Um arquivo DuckDB pertence a um único perfil. `demo` é a carga original da Sprint 01. `integral` usa `flowwatch.full.load_full(root: Path, db: Path)`, com a pasta de manifesto e ZIPs e o caminho do banco. Retorna a mesma lista de fontes ativas de `ingest.sources(con)`. Metadados em JSON estrito, datas em texto ISO. As views `funil`, `chamadas` e `fontes_ativas` preservam as colunas existentes. No integral, cobertura integral e IDs de escopo nulos. A origem é o ZIP oficial, com dicionário preservado. A revisão combina conjunto, mês, versão e hash do ZIP. Uma mesma versão com hash divergente exige investigação. Uma falha não substitui uma edição válida.

`flowwatch.catalog.query_catalog(con, resource: str, filters: dict)` retorna uma lista de dicionários em ordem estável. Recursos `months`, `flows`, `institutions`, `routes`, `coverage`, `stages`, `volumes`, `reconciliation`. Filtros opcionais `client`, `server` (UUID), `start`, `end` (meses civis inclusivos), `base`, `flow`, `endpoint`. Rejeitar combinações incompatíveis com ValueError. Reconciliação exige start=end e usa a coorte do funil de pagamento. Campos das linhas em português. Sem observações, lista vazia. A CLI e a API usam o mesmo serviço.

## Ingestão e versões

`flowwatch.ingest.load(data_dir, db)` recebe dois caminhos, o diretório de entrada e o arquivo DuckDB. Retorna a lista ordenada de metadados ativos, também acessível com `flowwatch.ingest.sources(con)`. As chaves são `kind`, `mes`, `versao`, `arquivo`, `sha256`, `bytes`, `linhas`, `cobertura`, `cliente_id` e `servidor_id`. Os dois IDs delimitam o recorte de chamadas. O funil integral deixa esses campos nulos no catálogo.

O SHA256SUMS e a pasta fontes ficam ao lado de entrada. O hash do CSV é distinto do hash do ZIP original. A confiança inicial depende do kit preservado. Alterar conteúdo e manifesto não transforma a edição em uma fonte autenticada.

- A transação valida todo o lote antes do commit. A chave de revisão é conjunto, mês e versão. Conteúdo diferente sob a mesma chave já carregada causa erro. A maior versão aprovada é a ativa.
- As views `funil` e `chamadas` mostram as colunas originais mais `versao`. Contagens usam BIGINT, datas usam DATE, ordem e versão usam INTEGER. Os demais campos são textuais. A classe é nula nos sucessos.
- O funil exige unicidade por versão, mês, fluxo, iniciador, detentor e etapa. Nas chamadas, preservar a multiplicidade evita apagar chamadas válidas com chaves aparentes repetidas. O contrato atual admite um recorte por mês, com um par de instituições.

## Análise

`flowwatch.analysis.analyze(con, q)` recebe uma conexão aberta pelo chamador e um objeto `Query(client, server, before, after, cutoff=500)`. O fluxo é pagamento. A aplicação valida UUIDs canônicos, ordem dos meses e corte inteiro positivo.

| Bloco | Conteúdo |
| --- | --- |
| `comparisons` | Seis grupos com `periods`, `delta_pp`, `delta_y`, `relative_change` da taxa e `reach_delta_pp` por etapa. Em cada período, n corresponde a 04a e y a 10. |
| `ranking` | Linhas por ID com contagens, taxas, pesos e efeitos de taxa e composição. Inclui corte, cobertura e totais. O residual usa o ID `other` quando existente. |
| `stages` | Contagens por período e variação do alcance de 05, 06 e 07 em p.p. para os detentores no corte. |
| `volume` | Janelas, semanas e médias semanais. Duração, intensidade e conversão em contagens da etapa 10. A diferença é observado menos esperado. |
| `technical` | Disponibilidade, motivo, série diária, meses civis, coortes e janelas de 28 dias. Datas faltantes constam em `missing`. Somente coortes completas permitem comparar com 01 e 02. |
| `queries` | SQL e parâmetros executados sobre as views ativas. As consultas de funil e chamadas agregam separadamente para evitar multiplicação de contagens. |

## Critérios do parecer

Na revisão R01, a chave `evidence.S` passou a ser condicional, como `T`. Ela exige ao menos um valor comparável de 05, 06 ou 07 na lista `stages`. A ausência de detentores no corte retorna `stages=[]`. Um dado de etapa ausente gera variação nula no JSON (`null`). Duas proporções iguais com bases válidas geram variação numérica zero.

As duas hipóteses atuais seguem critérios exploratórios conservadores. Não são testes de significância nem atribuições causais.

- Para sugerir investigação da cobertura dos registros, o alcance de 05 precisa cair no par e em pelo menos outro detentor elegível. A conversão final precisa subir em ao menos um dos casos de queda de alcance.
- Para sugerir investigação de canais ou versões, o par precisa estar no corte e a variação de 06 ou 07 precisa ter sinal oposto ao das duas referências na mesma etapa. As referências são o iniciador sem o detentor e os demais iniciadores para o detentor.
- Na ausência de suporte, `narrative.hypotheses` é uma lista vazia. O parâmetro `cutoff` permanece inalterado. Os números do par e dos grupos continuam disponíveis independentemente do corte.

### Cenário de volume com base zero

R02 preserva as fórmulas e usa `volume.reason` para identificar a restrição. As taxas e variações indefinidas permanecem `null`. A contagem semanal e o ajuste por duração continuam definidos em todas as linhas abaixo.

| 04a inicial | 04a final | Estimativa e diferença | Intensidade e conversão |
| --- | --- | --- | --- |
| Zero | Positiva | Indefinidas por falta de taxa inicial | Ambas indefinidas |
| Positiva | Zero | Ambas zero | Intensidade calculável. `conversion=0` é um resíduo aritmético, sem taxa final observável |
| Zero | Zero | Indefinidas, mesmo com duas contagens zero | Ambas indefinidas |

Quando a etapa 10 inicial vale zero com 04a positiva, a taxa inicial vale 0% e a estimativa é zero. A variação relativa dessa taxa permanece indefinida.

## Aplicação

`flowwatch.service.investigate(db, q)` reúne esses blocos, `filters`, nomes, `sources`, `evidence`, `narrative` e `schema_version`. O Markdown é uma renderização desse resultado. A API abre o banco em modo de leitura e usa o mesmo serviço.

Para auditar um número, siga `evidence.F1.result` até `/comparisons/pair`. Em `periods[1]`, leia y e n. Aplique a fórmula de F1. Resolva os nomes de arquivos de F1 no catálogo `sources` para localizar versões e hashes. A consulta correspondente está em `queries.funil`, campos `sql` e `params`. Para refazer o cálculo depois de uma revisão do portal, reconstrua a base em outro caminho com o kit da edição original.

Veja os [comandos da CLI, da API e dos testes](../README.md).
