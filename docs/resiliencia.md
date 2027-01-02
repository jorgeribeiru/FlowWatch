# F02.13 · Desempenho e resiliência das APIs

## O que ocorreu em 3 de novembro de 2026

A rota exata `/payments/v5/consents` em `pcm_reports_payments` teve seu maior volume diário de erros da classe servidor em 03/11. O recorte contém os pares identificados no mês civil. O arquivo de novembro registra 24.421.338 chamadas válidas e 82.952 erros de servidor nessa rota, distribuídos por 30 datas. A consulta retorna 1.976 combinações observadas de dia e servidor, com 76 servidores distintos.

| Dia | Válidas com Banco do Brasil como servidor | Falhas nesse recorte | Taxa | Falhas da rota em todos os servidores |
| --- | ---: | ---: | ---: | ---: |
| 02/11 | 32.559 | 150 | 0,46% | 508 |
| 03/11 | 62.960 | 16.060 | 25,51% | 16.796 |
| 04/11 | 51.346 | 445 | 0,87% | 1.342 |

Em 03/11, as 62.960 válidas com esse servidor incluem 46.900 sucessos. Os 1.803 erros de cliente ficam fora do denominador. Entre 26 instituições no papel de cliente, 21 apresentaram ao menos uma falha de servidor. A taxa de **25,51%** mede as falhas entre as válidas desse servidor. A fração **95,62%** mede a participação das 16.060 falhas no total de 16.796 falhas da rota no dia. O dia representa **20,25%** das 82.952 falhas da rota no mês.

**Hipótese a testar.** O pico pode coincidir com alteração em uma medida diária de serviço. Para testar, é preciso obter a edição de novembro, confirmar a identidade do servidor, a rota com método e a população medida, e examinar a série ao redor do dia 3. Uma coincidência temporal ainda exigiria investigação da causa.

**Limites.** Os agregados dos pares não identificam o método HTTP, o código exato da resposta, o p95, a duração de uma indisponibilidade ou a causa. O rótulo de erro de servidor não demonstra sobrecarga nem atribui responsabilidade. Uma nota da instituição abrange operações além desse par. Os IDs de clientes aqui identificam instituições.

**Procedência.** Open Finance Brasil, `2026-11_chamadas-entre-instituicoes.zip`, v7, SHA-256 `b756c88805c6816ccb919b2563e2ac5b9a9a0dacc6b486183c36a0819813db13`. O [exemplo do README](../README.md#localizar-um-pico-de-erros-de-servidor) ordena dias e servidores sem informar a data nem a instituição do pico. O teste `test_daily_failures_against_original_csv` lê o CSV diretamente do ZIP, confere o hash e compara os grupos com o resultado do DuckDB. Consulte os [denominadores e filtros](contrato.md#f0213--falhas-diárias-e-resiliência).

## Fontes de serviço e lacunas

Em 02/01/2027, às 00h11min57s de Brasília, a sincronização do [catálogo oficial](https://dados.openfinancebrasil.org.br/portal-de-dados/arquivos) encontrou janeiro em curso. A tabela registra a última tentativa em UTC para cada conjunto. Os oito têm estado `unavailable` em janeiro, sem ZIP publicado. Nenhum deles tem edição local de novembro. O formulário consultado em 01/01 para novembro devolveu janeiro, portanto não há confirmação de que as edições históricas tenham sido retiradas.

| Conjunto | Última tentativa UTC | Próxima conferência após a publicação do ZIP |
| --- | --- | --- |
| `disponibilidade-diaria` | 02/01/2027 03:11:57 | Servidor, método, rota, janela e unidade percentual |
| `disponibilidade-nota-do-mes` | 02/01/2027 03:11:57 | Identidade do servidor e competência civil |
| `disponibilidade-nota-de-90-dias` | 02/01/2027 03:11:57 | Servidor e extremos dos 90 dias corridos |
| `tempo-de-resposta-diario` | 02/01/2027 03:11:57 | Unidades do p95 e SLA, peso por volume e método |
| `tempo-de-resposta-nota` | 02/01/2027 03:11:57 | Nível de apuração, entidade correspondente e período |
| `sobrecarga-diaria` | 02/01/2027 03:11:57 | Contagens de 529 e válidas na mesma população |
| `sobrecarga-nota` | 02/01/2027 03:11:57 | Servidor e regra de conformidade diária |
| `nota-de-resiliencia` | 02/01/2027 03:11:57 | Instituição, nota oficial e critérios efetivamente publicados |

Os dois conjuntos institucionais da [primeira família](chamadas-consentimentos.md) também ficaram sem ZIP na mesma tentativa. A descoberta continua dinâmica. A lista desta página delimita a investigação.

## Contratos conceituais

As dimensões abaixo descrevem o nível analítico esperado. A seção 4 do LEIA-ME de cada edição precisa confirmar campos, tipos, chaves físicas, unidades e regras de ausência. A identidade de revisão combina conjunto, competência, versão quando declarada e SHA-256. Conservar origem, data de coleta, apuração e geração quando informadas e os bytes do dicionário no ZIP. Ausência de observação ou critério deixa a medida desconhecida. Zero exige medição. Uma janela encerrada não comprova que houve reporte em cada dia.

### [Disponibilidade](https://dados.openfinancebrasil.org.br/portal-de-dados/resiliencia-de-apis/disponibilidade-das-apis)

Na série diária, conferir data, ID do servidor, rota e método. A medida em percentual considera os minutos do dia que atingiram ao menos 95% de sucesso. A visão agrega as disponibilidades de endpoint e dia por média. Os totais diários por par não contêm essa distribuição por minuto.

As duas notas oficiais variam de 0 a 10, por servidor e competência. A nota do mês usa o mês civil. A nota longa cobre 90 dias corridos, incluindo o último dia do mês. Em novembro de 2026, a janela esperada vai de 02/09 a 30/11. Preservar a precisão original de cada nota. Nunca somar notas ou atribuí-las às rotas.

### [Tempo de resposta](https://dados.openfinancebrasil.org.br/portal-de-dados/resiliencia-de-apis/tempo-de-resposta-das-apis)

Preservar o p95 diário e o SLA em milissegundos por servidor, rota e método, além do peso de chamadas da mesma observação. O portal indica 4.000 ms para endpoints sem SLA próprio. A falta do campo em uma edição desconhecida não autoriza aplicar esse padrão. A medida mensal relativa é a média de p95/SLA ponderada pelo volume de cada endpoint e dia. Exige SLA positivo, pesos conhecidos e soma de pesos positiva. Não há cálculo de p95 mensal pela média dos percentis. A nota oficial de desempenho varia de 0 a 10. Cada mês distingue o nível de apuração e a entidade correspondente. Uma nota de conglomerado ou cadeira pode abranger várias instituições. Não a propagar a cada integrante.

### [Sobrecarga](https://dados.openfinancebrasil.org.br/portal-de-dados/resiliencia-de-apis/sobrecarga-de-apis)

Conferir dia, servidor e abertura por rota e método na edição. A medida percentual usa respostas HTTP 529 sobre chamadas válidas. A população do portal inclui 2xx, 5xx, 408 e 422, com uma contagem por chamada conforme a regra de reporte. Para o mês civil, dividir as somas de contagens compatíveis, sem misturar a população de pares com a institucional. Base zero ou desconhecida deixa a taxa indefinida. A nota oficial varia de 0 a 10 por servidor e mês. A avaliação de conformidade usa limites diários de 0,5% em pelo menos 90% dos dias do calendário e de 5% em qualquer dia. Lacunas impedem concluir a conformidade apenas pelos dias observados.

### [Nota geral de resiliência](https://dados.openfinancebrasil.org.br/portal-de-dados/resiliencia-de-apis/nota-geral-de-resiliencia)

Preservar o valor oficial de 0 a 10 por instituição e mês, inclusive quando parcial. A metodologia considera as notas disponíveis de desempenho, das duas disponibilidades, de sobrecarga e de reporte. Registrar critérios ausentes separadamente. Não reconstruir o índice com dados incompletos nem substituir o componente de reporte por um valor de outra visão.

## Comparação e retomada

As séries diárias permanecem separadas das chamadas por par enquanto faltar uma regra de correspondência validada (`no_method_mapping`). Uma rota textual pode ter vários métodos. Desdobrar o total do par para cada método multiplicaria o volume. O [catálogo de arquivos](https://dados.openfinancebrasil.org.br/portal-de-dados/arquivos) distingue os níveis das notas mensais. Os termos a seguir pertencem à resposta de cobertura do FlowWatch.

| Notas | `grain` | `pair_comparison` |
| --- | --- | --- |
| Disponibilidade mensal, disponibilidade de 90 dias e sobrecarga | `month`, `server` | `server_only` |
| Tempo de resposta | `month`, `level`, `entity` | `entity_level_only` |
| Resiliência geral | `month`, `institution` | `institution_only` |

Para tempo de resposta, `levels` enumera instituição (`institution`), conglomerado (`conglomerate`) e cadeira (`chair`). Nenhum desses estados habilita indicadores de serviço ou autoriza atribuir a nota a um par.

Na raiz do clone, use a mesma coleção na prévia, sincronização e consulta. Para reproduzir o acompanhamento local desta rodada sem alterar o banco analítico padrão, use o caminho abaixo.

```powershell
$acervo = '.local/s02c/familia1.duckdb'
$fontes = @('disponibilidade-diaria', 'disponibilidade-nota-do-mes', 'disponibilidade-nota-de-90-dias', 'tempo-de-resposta-diario', 'tempo-de-resposta-nota', 'sobrecarga-diaria', 'sobrecarga-nota', 'nota-de-resiliencia')
$selecionadas = foreach ($fonte in $fontes) { '--dataset'; $fonte }
uv run --locked flowwatch discover
uv run --locked flowwatch sync --db $acervo --preview
uv run --locked flowwatch sync --db $acervo
uv run --locked flowwatch coverage --db $acervo @selecionadas
uv run --locked flowwatch coverage --db $acervo @selecionadas --start 2026-11 --end 2026-11
```

Confira espaço e escopo antes da transferência. Veja `issues`, `inconclusive_months`, `gaps`, `reason`, `last_attempt` e `next_step`. A prévia não grava estado. O [guia de coleta](coleta.md) descreve a recuperação e a quarentena. Só habilitar uma nova fonte analítica após conferir o dicionário, validar totais independentes e testar revisões. O ensaio de reprocessamento sem nova transferência usa um interpretador existente de chamadas por par, desabilitado na primeira passagem. Os oito conjuntos de serviço continuam apenas sob preservação e monitoramento.
