# Sprint 02

Base `origin/main` em `0078dd1`, PR #1 integrado. Branch `feat/s02-dados-integrais`. Plano atualizado em `../FlowWatch_Kit_Sprint_02/FlowWatch_Sprint_02.md`.

- Bloco A em andamento. F02.6 separa os perfis, F02.7 preserva originais, F02.8 tipa os dados e F02.9 expõe consultas e reconciliação.
- Bloco B pendente de revisão de A. F02.10 a F02.12 abrangem descoberta, sincronização incremental e cobertura operacional.
- Bloco C pendente. F02.13 deve ampliar o histórico e a cobertura de todo o catálogo por família, com validação da granularidade de cada fonte.
- **F02.14 pendente, última etapa obrigatória da Sprint 02.** Somente após a revisão conjunta dos blocos A, B e C, com entregas reunidas e lacunas documentadas. D1 fará inventário em leitura. D2 aplicará apenas a limpeza aprovada em conjunto, em branch separada, com testes dos dois perfis e possibilidade de reversão. Encerrar antes da F03.2.

# Sprint 01

Branch `feat/s01-investigacao-local` a partir de `e995f17`. Plano local em `../FlowWatch_Kit_Sprint_01/FlowWatch_Sprint_01.md`. Use os comandos do [README](../README.md) e leia o [contrato](contrato.md).

## Fontes e execução

Em `../FlowWatch_Kit_Sprint_01`, o SHA256SUMS identifica os CSVs e o manifesto. O manifesto identifica os ZIPs integrais. Em outubro e novembro de 2026, as versões de funil são 3 e 15, com 61.161 e 66.303 linhas. As versões de chamadas são 3 e 7, recortadas em 321 e 312 linhas. A execução local de `demo` confirmou 128.097 linhas.

| Passo | Commit | Evidência de execução local |
| --- | --- | --- |
| F01.1 | a08aa3a | Python 3.12, uv.lock, README UTF-8, regras e exclusões |
| F01.2 | a08aa3a e c40291f | Contratos compartilhados e nove testes de filtros |
| F01.3 | f8bc674 | Carga transacional, histórico e reprocessamento |
| F01.4 | c40291f e f8bc674 | 17 testes de carga, CI rápida configurada |
| F02.1 | 00e82ff | Seis populações, taxas por somas e caso real de base zero |
| F02.2 | 00e82ff | Cortes 500 e 100, residual e soma dos efeitos verificados |
| F02.3 | 00e82ff | Calendário e substituição sequencial testados |
| F02.4 | 00e82ff | Reconciliação de 61 dias, ausência na primeira janela e Itaú sem chamadas |
| F02.5 | 86ad1ab e 62ba5df | CLI e relatório com consulta auditável. Reimportação e reconstrução sem gabaritos |
| F03.1 | cbd1dd4 | API de leitura com quatro rotas GET e resultado idêntico ao da CLI |

## Verificação em 01/01/2027

- Clone local limpo em 6625cd9 com Python 3.12.16. Passaram 39 testes rápidos e 10 reais antes da API. Ruff e demonstração aprovados.
- Novo clone local em cbd1dd4 com `uv sync --locked`. Ruff passou em 21 arquivos. Passaram 42 testes rápidos, 11 com o kit e 53 na suíte conjunta, sem pulos. O núcleo sem grupos opcionais reconstruiu a base e gerou JSON e Markdown idênticos byte a byte para os dois pares.
- Servidor Uvicorn em loopback, encerrado após o ensaio. Saúde e consultas dos dois pares retornaram 200. Comparações, ranking e investigação conferiram com a CLI. Testes incluem filtros inválidos, funil ausente, banco ausente e método de escrita rejeitado.
- Revisão independente sem bloqueios. Conferência adicional por SQL de 34 pares, um por iniciador com dados nos dois meses, com corte 1.
- Nenhuma execução remota de CI confirmada. A branch remota foi observada em a08aa3a após um envio de autoria não determinada. Conferir divergência antes de publicar.

## Revisão conjunta da Sprint 01

Base da revisão local e remota em `9f9c266`. Os testes novos reproduziram a referência indevida a S e a estimativa sem taxa inicial antes da correção.

| Correção | Commit | Verificação |
| --- | --- | --- |
| R01 | 83b01a0 | Sem hipótese automática quando faltam detentores ou evidências. BTG para Nu com corte de 10.000 preserva o residual sem citar S. |
| R02 | cfb2d1e | Bases inicial, final e ambas zero. Conferência de CLI, JSON, Markdown e API com quatro casos reais de revisão. |

Passaram 49 testes rápidos e 14 reais. A suíte conjunta passou nos 63 testes, sem pulos. Ruff e formatação aprovados. Para repetir, use o README e mantenha a variável `FLOWWATCH_KIT` definida.

O teste `test_one_pair_per_initiator_at_default_cutoff` seleciona um par por iniciador com o maior mínimo mensal de 04a, depois o maior total e por fim o ID do detentor. Entre os 34 iniciadores, 13 não tinham detentor elegível no corte 500. As referências indevidas a S nesses casos passaram de 13 para zero. Na amostra completa, 7 pareceres mantiveram hipóteses. Os resultados numéricos dos 34 pares permaneceram iguais. Para BTG com Nu e Itaú no corte 500, somente o bloco narrativo mudou nos JSONs.

## Retomada

Confira `git status -sb`, `git log --oneline main..HEAD` e `git diff --check main`. Reproduza a demonstração e a suíte do README com o kit externo. O núcleo está pronto para revisão de PR. As chamadas cobrem só BTG para Nu e faltam cinco dias para fechar outubro. Atribuição causal continua fora do alcance.

Ponto de parada para revisão conjunta de R01 e R02. As correções foram testadas localmente. A confirmação anterior da CI em 9f9c266 não abrange estes commits. F03.2 ainda não começou.
