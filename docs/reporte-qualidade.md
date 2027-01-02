# F02.13 · Reporte e qualidade

## O que se sabe sobre 03/11/2026

**Não há cobertura de reporte compatível para avaliar o dia.** O kit integral traz o funil e as chamadas com par. No arquivo de chamadas de novembro v7, a rota `/payments/v5/consents` da base `pcm_reports_payments` teve 16.060 falhas em 62.960 chamadas válidas com Banco do Brasil como servidor, ou 25,51%. O [controle diário](resiliencia.md) compara o resultado com o CSV original.

Na mesma competência, as quatro bases somam 58.496.519.287 válidas na rede e 58.427.130.501 com par. As 69.388.786 sem par são o saldo mensal da rede. A diferença não indica quem enviou um reporte, em qual dia ou com qual atraso. Não distribuir o saldo por instituição nem incluí-lo numa taxa de reporte.

Para verificar se houve lacunas de envio em 03/11, faltam a edição diária, a identificação da entidade e dos papéis, a correspondência da rota com os métodos e as contagens por prazo. O MQD permitiria conferir obrigações na família aplicável. Uma nota mensal sozinha não localiza um evento diário. Nem o pico nem uma coincidência temporal estabelecem a causa da falha.

## Matriz das fontes

Consulta ao [catálogo oficial](https://dados.openfinancebrasil.org.br/portal-de-dados/arquivos) em 02/01/2027. A última sincronização terminou a consulta do catálogo às 00h29min59s de Brasília (03h29min59s UTC). Janeiro foi a única competência oferecida. Os 15 conjuntos apareceram em 64 associações com temas. As consultas explícitas de outubro a dezembro devolveram janeiro. As duas páginas de metodologia consultadas também não ofereceram ZIPs.

- **v** indica edição integral validada a partir do kit 02, coletada em 26/12/2026. Os registros do kit 01 pertencem ao perfil parcial e não entram na soma.
- **I** indica consulta histórica inconclusiva sem edição local. A resposta trocada também ocorreu nos meses com edições do kit. O resultado não atesta retirada definitiva ou ausência de atividade.
- **P** indica mês em curso, conjunto anunciado sem link, última tentativa em 02/01/2027 às 03h29min59s UTC. Repetir a prévia após a publicação.
- A última coluna mostra os usos disponíveis para v e o que ainda falta conferir para as fontes pendentes. Não há indicadores habilitados para I ou P.

| Conjunto | Out/26 | Nov/26 | Dez/26 | Jan/27 | Uso disponível ou conferência pendente |
| --- | --- | --- | --- | --- | --- |
| `funil-de-conversao` | v3 | v15 | I | P | Etapas dos quatro fluxos e conversão de pagamentos |
| `chamadas-entre-instituicoes` | v3 | v7 | I | P | Volumes, desfechos, reconciliação, subtotais e falhas diárias |
| `chamadas-de-apis` | I | I | I | P | Papel, método e códigos HTTP |
| `consentimentos` | I | I | I | P | Estoque na data e clientes distintos por instituição |
| `disponibilidade-diaria` | I | I | I | P | Servidor, rota, método e minutos |
| `disponibilidade-nota-do-mes` | I | I | I | P | Servidor e nota do mês |
| `disponibilidade-nota-de-90-dias` | I | I | I | P | Servidor e janela móvel |
| `tempo-de-resposta-diario` | I | I | I | P | p95, SLA e volumes |
| `tempo-de-resposta-nota` | I | I | I | P | Entidade e nível |
| `sobrecarga-diaria` | I | I | I | P | HTTP 529 e válidas |
| `sobrecarga-nota` | I | I | I | P | Servidor e calendário |
| `nota-de-resiliencia` | I | I | I | P | Índice oficial e componentes |
| `reporte-diario` | I | I | I | P | Participações, método e prazos |
| `reporte-nota` | I | I | I | P | Nota PCM, status e origem |
| `mqd` | I | I | I | P | Entidade e obrigações por dia e família |

A matriz é uma fotografia. O coletor continua descobrindo novos identificadores. Veja a [primeira família](chamadas-consentimentos.md) e a [segunda família](resiliencia.md) para as janelas e limites de cada fonte.

## Critérios para validar uma publicação

A [metodologia de reporte](https://dados.openfinancebrasil.org.br/portal-de-dados/resiliencia-de-apis/reporte-de-informacoes) descreve as medidas. O [índice geral](https://dados.openfinancebrasil.org.br/portal-de-dados/resiliencia-de-apis/nota-geral-de-resiliencia) identifica outra entrega. As duas páginas foram consultadas em 02/01/2027, entre 00h26min27s e 00h26min28s de Brasília. O mês civil delimita a janela esperada. A data declarada pode indicar período parcial. Mesmo uma janela encerrada não garante observações completas.

**Reporte diário.** Agrupar por dia, instituição, endpoint e método. Preservar as participações de quem chama e de quem responde. Uma chamada pode gerar duas participações. Contar em separado os reportes até as 8h do dia seguinte (mínimo de 95%) e até sete dias após a chamada (99%). A primeira janela termina em horário fixo. Conferir fuso, datas de corte e contadores cumulativos antes de combinar grupos. Para cada prazo, somar os pareados e os sem par tempestivos. Dividir pela soma de todas as participações compatíveis, incluindo inconsistentes e faltantes. Não combinar janelas nem calcular média simples das taxas. Total zero ou desconhecido deixa a taxa indefinida.

**Nota mensal.** A nota da Plataforma de Coleta de Métricas (PCM) vem calculada pela taxa de sete dias. Manter sua precisão e o status publicado por instituição e competência. Filtrar por rota ou família altera as taxas do recorte. O status institucional permanece ligado ao mês inteiro. Uma conferência local de conformidade exige ambas as taxas mensais. Se faltar a das 8h, sinalizar a lacuna e manter o status recebido. A contribuição de reporte no índice geral vem da publicação do índice, que considera a menor das notas PCM e MQD quando ambas existem. Pode haver entidade apenas no índice, com MQD e sem nota PCM. Não inferir uma nota ausente a partir da outra entrega.

**Motor de Qualidade de Dados.** A chave conceitual é dia, instituição e família de API. O denominador conta obrigações aplicáveis, uma por família e dia de cada entidade. O numerador conta as cumpridas, com referência de 95%. Várias rotas da mesma família selecionam a mesma obrigação. Uma ausência de obrigação comprovada deixa a taxa indefinida. Um arquivo ausente deixa o total desconhecido. Zero cumpridas em 20 aplicáveis dá 0%. Conferir se a entidade de referência é instituição ou conglomerado antes de qualquer cruzamento.

**Pendências por edição.** Ler a seção 4 do LEIA-ME e conferir colunas físicas, tipos, domínio, nulabilidade, identificadores, datas, unicidade, papéis, método, base de comparação e equivalência entre revisões. Exigir contagem independente e cobertura aplicável antes de habilitar cada indicador. Os controles em `tests/test_reporting.py` usam apenas entradas sintéticas normalizadas. As duas rotas dão 95/100 e 99/100. O filtro da segunda dá 85/90 e 89/90. Duas rotas de uma família mantêm 19/20 obrigações cumpridas. Não existe interpretação de CSV desses conjuntos enquanto faltarem os dicionários.

## Reprodução local

Na raiz do clone, use uma coleção separada. Confira `files`, `known_bytes`, `unknown_sizes`, `free_bytes` e as origens na prévia antes de sincronizar.

```powershell
uv sync --locked
$db = '.local/s02c/qualidade/integral.duckdb'
uv run --locked flowwatch load --profile integral --data-dir ../FlowWatch_Kit_Sprint_02 --collected-at 2026-12-26 --db $db
uv run --locked flowwatch discover
$historico = @('--db', $db, '--check-month', '2026-10', '--check-month', '2026-11', '--check-month', '2026-12')
uv run --locked flowwatch sync @historico --preview
uv run --locked flowwatch sync @historico
uv run --locked flowwatch verify --profile integral --db $db
uv run --locked flowwatch coverage --db $db
$fontes = @('--dataset', 'reporte-diario', '--dataset', 'reporte-nota', '--dataset', 'mqd')
$nov = @('--db', $db, '--start', '2026-11', '--end', '2026-11')
uv run --locked flowwatch coverage @nov @fontes
uv run --locked flowwatch catalog call-balance @nov
uv run --locked flowwatch catalog daily-failures @nov --base pcm_reports_payments --endpoint /payments/v5/consents --server 9415f224-9f58-56b5-af4c-085b4438e4eb
```

Com a [API local](../README.md) no mesmo banco, use `GET /coverage?dataset=reporte-diario&dataset=reporte-nota&dataset=mqd&start=2026-11&end=2026-11`. No ensaio, a prévia e a sincronização retornaram código 2 pelas três respostas de mês trocado. Confira `issues` e `inconclusive_months` mesmo com `failed=0`. A consulta histórica de novembro das três fontes retornou zero linhas e nenhuma lacuna confirmada. No kit isolado, antes de consultar o portal, `missing_file` indica apenas falta local. Consulte o [guia de recuperação](coleta.md) e o [registro de validação](progresso.md).
