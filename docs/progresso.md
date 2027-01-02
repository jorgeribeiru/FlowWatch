# Sprint 03 · Fase 0B

O [PR #8](https://github.com/jorgeribeiru/FlowWatch/pull/8) integrou os oito commits da 0A em `e5bcfff` sobre `14ce28c`. A árvore `98a7a165` é a mesma de `d13b084`. A [CI pós-merge](https://github.com/jorgeribeiru/FlowWatch/actions/runs/53320854556) aprovou 231 testes rápidos. A branch `refactor/s03-armazenamento` parte desse merge.

## Armazenamento e aceite integral · 02/01/2027

- **Referência.** Em uma instalação não editável da 0A passaram 261 testes permanentes e 48 externos. Os bancos e os oito arquivos de comparação foram gerados em diretório temporário. Os kits e os controles permanecem fora do Git.
- **Testes.** `3836ea7` confere limites de expansão durante a carga e a preservação, quarentena e recomposição das tabelas de indicadores e referências em um banco legado. Os três casos passaram com a implementação anterior. `79bc882` separou os 14 casos de aceite integral em três arquivos com uma carga compartilhada por sessão e reconstrução independente.
- **Estrutura.** `47bc937` extraiu a elegibilidade sem alterar o SQL. `ab3891d`, `c11fc51`, `3f83b4c`, `a9d50b3` e `72d080b` organizaram a [camada de armazenamento](contrato.md#mapa-do-armazenamento). A carga deixou de importar o motor de análise. Considerando produção e testes, os arquivos Python com mais de 350 linhas passaram de três para um e os com mais de 500 de um para zero.
- **Compatibilidade.** A 0B leu os dois bancos gerados pela 0A. Com transporte simulado e os quatro ZIPs reais, a restauração de outubro recuperou as duas partições de novembro. A repetição manteve quatro edições sem duplicação. Os 12 artefatos, as quatro investigações e os oito saldos da rede coincidiram.
- **Resultados.** 128.097 registros no perfil demonstrativo e 5.101.906 no integral. A comparação por posição das colunas originais com os quatro Parquets de controle encontrou zero diferenças. Foram confirmados 898 pares e 32.586 observações diárias. As 12 consultas pela CLI e API e os oito arquivos JSON e Markdown coincidiram com a 0A. BTG → Nu manteve −6,55 p.p. e BTG → Itaú +8,83 p.p. Em 03/11/2026, o Banco do Brasil como servidor registrou 16.060 falhas em 62.960 válidas na rota de consentimentos de pagamentos (25,51%).
- **Validação.** Python 3.12.16, instalações pelo lockfile fora do clone, dois esquemas SQL idênticos no pacote e verificações de Ruff e formatação aprovadas. Passaram 234 testes rápidos, 15 do kit 01, 15 do kit 02 e 48 externos. Total de 312 sem pulos.

Aguardar revisão conjunta do PR da 0B antes de integrar. A fase 0C permanece fora desta entrega.

## Fase 0A · histórico integrado

Base da branch `refactor/s03-coleta` em `14ce28c`. O [PR #7](https://github.com/jorgeribeiru/FlowWatch/pull/7) encerrou a Sprint 02 com os dois commits originais, árvore `13dd4399` idêntica à aprovada e [CI verde](https://github.com/jorgeribeiru/FlowWatch/actions/runs/53248483538).

## Coleta e testes · 02/01/2027

- **Referência.** Antes das mudanças, passaram 229 testes rápidos, 15 de cada kit e 48 externos. Foram guardados oito arquivos de referência em diretório temporário. Os dois kits conferiram com as 33 entradas de SHA-256 e os cinco controles externos com os blocos de teste das revisões.
- **Testes.** `2c0e30f` e `b13b707` eliminaram as oito importações entre testes e separaram sincronização, recuperação, arquivos preservados e cobertura. `e684bac` reforçou a verificação das esperas de escrita e acrescentou dois casos rápidos para reserva após download sem tamanho conhecido e leitura de metadados novos e legados.
- **Pacote.** `6791efc`, `819b4ec` e `840a488` separaram o inventário, o diagnóstico, o planejamento e as edições da coordenação. Veja o [mapa da coleta](coleta.md#mapa-do-código). Os arquivos Python acima de 350 linhas passaram de cinco para três e os acima de 500 de três para um. O maior arquivo da coleta tem 296 linhas e o maior dos seus testes tem 307.
- **Validação.** Python 3.12.16, duas instalações não editáveis com lock, ambos os SQL presentes, Ruff e formatação aprovados. Os 259 casos anteriores conservaram parâmetros e marcadores. Passaram 231 rápidos, 15 do kit 01, 15 do kit 02 e os 48 externos, total de 309 sem pulos. Com HTTP simulado, a R13 preservou as quatro edições reais e registrou só uma pendência de MQD. Um inventário sintético criado pela versão anterior recuperou a v2 sobre banco restaurado na v1 com resposta 304 e zero bytes baixados.
- **Resultados.** Reconstrução fora do clone com 128.097 e 5.101.906 registros. As 12 consultas do README coincidiram entre CLI e API e com a base anterior. Os oito arquivos de BTG → Nu (−6,55 p.p.) e BTG → Itaú (+8,83 p.p.) mantiveram nomes e bytes. Em 03/11/2026, Banco do Brasil como servidor na rota de consentimentos de pagamentos manteve 16.060 falhas em 62.960 chamadas válidas (25,51%).

# Sprint 02 · histórico integrado

[PR #6 integrado](https://github.com/jorgeribeiru/FlowWatch/pull/6) em `b1a7dfe` com os oito commits sobre `d0427e7`. A árvore `69c743a5` é idêntica à de `90c1fa6`. [CI pós-merge aprovada](https://github.com/jorgeribeiru/FlowWatch/actions/runs/53246043616) com 229 testes rápidos.

- Bloco A aprovado e integrado no [PR #2](https://github.com/jorgeribeiru/FlowWatch/pull/2) em `cc420c2`. [CI pós-merge aprovada](https://github.com/jorgeribeiru/FlowWatch/actions/runs/53212584639).
- Bloco B aprovado e integrado no [PR #3](https://github.com/jorgeribeiru/FlowWatch/pull/3) em `4930253` com os 19 commits e a mesma árvore de `d58bf3f`. [CI pós-merge aprovada](https://github.com/jorgeribeiru/FlowWatch/actions/runs/53220441695).
- Bloco C integrado. Primeira família e R08/R09 no [PR #4](https://github.com/jorgeribeiru/FlowWatch/pull/4) em `6b48940`, com [CI aprovada](https://github.com/jorgeribeiru/FlowWatch/actions/runs/53237501307). Segunda família e R10–R12 no [PR #5](https://github.com/jorgeribeiru/FlowWatch/pull/5) em `d0427e7`, com [CI aprovada](https://github.com/jorgeribeiru/FlowWatch/actions/runs/53241821328). Terceira família e R13 no PR #6. A [matriz de cobertura](reporte-qualidade.md) registra as 13 fontes que ainda aguardam edições e dicionários.
- **F02.14 concluída e integrada pelo PR #7.** As seções abaixo registram a situação na data de cada marco.

## F02.14 · Organização e validação final · 02/01/2027

**D1.** Inventário somente para leitura na árvore integrada. Os 57 arquivos rastreados foram mantidos. Os dois perfis, os dois esquemas SQL, os controles conceituais, a CLI, a API e o script do Windows têm usos distintos. A inspeção das importações, dependências, testes e automações não identificou uma remoção segura de código ou dependência. O [README](../README.md#organização-local) identifica a disposição das pastas e o [contrato](contrato.md) enumera os 12 recursos atuais do catálogo.

**D2.** Os documentos e as evidências foram consolidados fora do Git após conferência de tamanho e SHA-256. Os dois kits externos e os três ZIPs completos, incluindo a edição anterior do kit 02, foram verificados. A edição anterior tem plano e lista de hashes próprios. Para recuperar um item, consulte o mapa privado de origem, destino e SHA-256 em `../FlowWatch_Apoio/mapa-D2-final.csv`. Restaure em um caminho livre e confira o hash antes de usar. Os bancos, os históricos e o ambiente local conservaram seus conteúdos.

**Comparação local.** A raiz passou de 33 para 14 entradas, excluindo `.git`. O total de arquivos ignorados caiu de 3.497 para 3.448. Foram consolidadas 39 duplicatas com 203.131.639 bytes de conteúdo e arquivados cinco arquivos com 215.965.311 bytes. Os cinco arquivos do cache do pytest foram transferidos para recuperação externa. O cache do Ruff permaneceu no clone por uso ativo. Arquivos transferidos não entram na economia de espaço. Nenhum dado local faz parte do PR.

**Validação antes e depois.** Duas instalações independentes com `uv sync --locked --no-editable` incluíram os dois arquivos SQL. Ruff, formatação, 229 testes rápidos, 15 do kit 01, 15 do kit 02 e 48 externos passaram em cada rodada, sem pulos na suíte completa. Os 259 testes permanentes levaram 118,97 s antes da organização e 120,80 s depois. O ensaio offline de sincronização usou os quatro ZIPs reais. Com o índice simulado em falha, a R13 preservou as quatro edições e registrou apenas uma pendência.

**Resultados.** Os perfis mantiveram 128.097 e 5.101.906 registros. Os quatro pareceres em JSON e Markdown permaneceram idênticos byte a byte. BTG → Nu manteve −6,55 p.p. e BTG → Itaú, +8,83 p.p., com série técnica do Itaú apenas no integral. O pico de 03/11 manteve 16.060 falhas entre 62.960 válidas. As 12 consultas do catálogo do README coincidiram entre CLI e API.

## R13 · Revisão do [PR #6](https://github.com/jorgeribeiru/FlowWatch/pull/6) · 02/01/2027

**Reprodução.** No SHA `370aa18`, três dos sete testes externos falharam. Uma página histórica válida mascarava a falha do índice principal. Com HTTP 503 simulado e só dezembro confirmado, a sincronização registrava cinco pendências. As quatro edições reais de outubro e novembro passavam de `validated` para `unavailable` e recebiam uma tentativa fictícia. Também se reproduziu a alteração de um original de MQD preservado, tanto com 503 quanto com página vazia.

**Correção.** Em `0063396`, a descoberta separa a leitura do índice das competências confirmadas. Os controles offline verificam as lacunas legítimas, o ZIP histórico, a recuperação sem duplicação e a reconsulta efetiva de URLs conhecidas. Em `44a25a3`, o teste com o kit integral confirma a prévia sem escrita, o código 2 e a paridade entre serviço, CLI e API. Resta uma pendência de MQD em dezembro. As quatro linhas de cobertura anteriores permanecem idênticas, com os mesmos hashes e datas. Nenhuma transferência e 5.101.906 registros verificados.

**Portal real.** Às 00h52min13s de Brasília, o índice respondeu e janeiro de 2027 foi confirmado em banco temporário. Houve 15 pendências, 64 associações com temas, zero ZIPs e zero falhas de arquivo. Outubro a dezembro devolveram janeiro e permaneceram inconclusivos. As quatro edições locais ficaram intactas. A falha do índice foi simulada.

**Validação.** Sete de sete testes externos da R13 e 41 regressões externas anteriores aprovados. A suíte passou nos 259 testes em 120,07 s, sendo 229 rápidos, 15 com o kit 01 e 15 com o kit 02, sem pulos. Ambiente sincronizado com lock, Ruff e formatação aprovados. Aguardar revisão conjunta do PR em rascunho antes da integração e da F02.14.

## F02.13 · Terceira família · 02/01/2027

| Marco | Evidência |
| --- | --- |
| `561f383` | Consulta explícita de competências históricas pelo formulário. Troca de mês fica inconclusiva e a recuperação tem teste próprio. |
| `e71824c` | Metodologia, próxima ação e controle de versões de reporte diário, nota PCM e MQD. Ensaios de corrupção, conflito, acervo legado, repetição e paridade de cobertura. |
| `0613f2c` | Controles sintéticos de prazos, nota publicada e obrigações por entidade. Atingiram 95/100, 99/100 e 19/20 nos três exemplos de limite. |
| `12a5597` | Controle com o kit integral. Nenhum dos três conjuntos de reporte é suprido pelas chamadas com par ou pelo saldo da rede. |

**Portal.** Duas sincronizações após prévia com 122.689.228.800 bytes livres. Às 00h29min56s e 00h29min59s de Brasília, 15 conjuntos de janeiro em curso, 64 vínculos com temas, 15 pendências e zero bytes de ZIP. Tempos de 3,519 s e 3,463 s. Código 2 pelas três consultas históricas inconclusivas de outubro a dezembro, sem falha de transferência. Em prévia separada, as quatro origens conhecidas dos kits responderam HTTP 404 à sondagem. Serviço, CLI e API coincidiram nas 19 linhas de cobertura, nas três de reporte e no diagnóstico de novembro. Consulte a [matriz, os critérios e os comandos](reporte-qualidade.md).

**Kits.** Perfil parcial com 128.097 registros e integral com 5.101.906. Zero diferenças na comparação por posição das colunas originais com as quatro referências Parquet. Os hashes de Markdown e JSON normalizado dos quatro pareceres permaneceram iguais aos da base integrada. BTG → Nu manteve −6,55 p.p. e BTG → Itaú, +8,83 p.p. Os oito saldos de rede conferem. Em novembro, 69.388.786 válidas sem par. Em 03/11, 16.060 falhas entre 62.960 válidas com Banco do Brasil como servidor na rota de consentimentos de pagamentos. Faltam observações de reporte para avaliar atrasos.

**Validação.** Ambiente sincronizado com lock, Ruff e formatação aprovados. Passaram 225 rápidos, 15 testes do kit 01 e 14 do kit 02, totalizando 254 sem pulos. Passaram também os 41 controles externos das duas revisões do Bloco B e dos PRs #4 e #5. A suíte permanente inclui R01 a R12. A CI remota executa apenas os rápidos.

**Retomada.** Aguardar revisão conjunta da última família. Repetir a prévia quando houver publicação. Continua pendente de avaliação a conferência de alterações manuais em `referencias_rede`. Após aprovação e integração, o próximo passo será F02.14 D1, somente leitura.

## Revisão do [PR #5](https://github.com/jorgeribeiru/FlowWatch/pull/5) · 02/01/2027

Em `4bdce0c`, os 17 testes externos executados fora do clone deram dez falhas e sete controles aprovados. Depois das correções passaram os 17 e os 24 das três revisões anteriores. Os ZIPs da revisão de histórico e os cenários de falha são sintéticos.

| Correção | Commit | Evidência |
| --- | --- | --- |
| R11 | `2b2c90d` | Três falhas. Em ensaio adicional, o coletor de `28f86b0` gerou o inventário legado. Na troca direta, após 304 ou após 200 idêntico, `4bdce0c` aceitava duas v1. A correção preserva a v1 até 31/10, isola a divergente até 30/10 e aceita a v2 sem duplicação. Edições inativas, conflitos preexistentes, ausências reais e danos locais têm regressões próprias. |
| R10 | `8de7746` | Três falhas. No kit 01, setembro permanece `missing_file`. Em outubro e novembro, segurança, clientes e portabilidade passaram de `no_records` para `out_of_scope`. Pagamentos mantém `observed`. Rota ausente no escopo e base vazia no integral mantêm `no_records`. |
| R12 | `4423acc` | Quatro falhas. As notas de disponibilidade e sobrecarga identificam servidor. Tempo de resposta distingue nível e entidade. A nota geral continua por instituição. Verificadas as janelas e a paridade com a cobertura, inclusive sem ZIP. |

**Dados reais.** Os dois perfis mantiveram 128.097 e 5.101.906 linhas. A comparação por posição de todas as colunas originais das quatro partições integrais com os Parquets externos do kit encontrou zero diferenças. Os quatro Markdown e respectivos JSONs normalizados de BTG → Nu e BTG → Itaú conservaram os hashes em relação a `4bdce0c`. As variações continuam em −6,55 e +8,83 p.p.

**Consulta diária.** Na rota de consentimentos de novembro, serviço, CLI e API coincidiram nas 1.976 linhas gerais, 30 do servidor Banco do Brasil, 736 do cliente BTG e 30 do par. O controle independente do CSV reconfirmou as taxas de 25,51%, 95,62% e 20,25% de 03/11, com seus [denominadores distintos](resiliencia.md).

**Portal ao vivo.** Em acervo temporário, descoberta e prévia mostraram janeiro de 2027, 15 conjuntos, 64 associações e nenhum ZIP. Duas sincronizações às 00h11min56s e 00h11min57s de Brasília produziram 15 pendências cada, zero falhas e zero bytes transferidos. A cobertura reproduziu as linhas de ambas. A granularidade do catálogo orienta a metodologia. Ainda faltam as edições e seus dicionários para publicar os indicadores.

**Validação e retomada.** `uv sync --locked`, Ruff, formatação e suíte completa aprovados. Foram 236 testes em 106,62 s, com 208 rápidos, 15 do kit 01 e 13 do kit 02, sem pulos. Veja o [procedimento para inventários legados](coleta.md#histórico-anterior-à-r11). Aguardar revisão conjunta do PR em rascunho antes de prosseguir.

## F02.13 · Segunda família · 01/01/2027

| Marco | Evidência |
| --- | --- |
| `92e39ba` | Os cinco documentos externos da Sprint 02 presentes na raiz ficam fora do Git. |
| `d6e7bd2` | Consulta `daily-failures`, filtros, fechamento, diagnóstico dos períodos, paridade CLI/API e controle do CSV independente do SQL. |
| `e169b0d` | Cobertura das oito fontes, janelas, metadados e orientação de retomada. ZIPs sintéticos verificam versão, mês divergente, repetição, conflito e separação dos métodos. |

**Portal ao vivo.** Em 01/01/2027 às 23h45min11s de Brasília, o inventário da primeira família foi atualizado pelo coletor. Janeiro era a única competência anunciada. Foram 15 conjuntos em 64 associações, zero links ZIP e 126.538.432.512 bytes livres na prévia. A sincronização registrou 15 pendências de mês em curso, sem falhas, downloads ou novas observações. A consulta direta para novembro devolveu janeiro e as quatro páginas de metodologia não exibiram ZIPs. As duas fontes institucionais anteriores e as oito desta família aguardam publicação. Confira o [estado individual e a retomada](resiliencia.md).

**Dados reais.** Reconstrução isolada com os quatro originais em 15,578 s, 5.101.906 linhas verificadas e 111.775.671 bytes locais no ensaio. A consulta de novembro levou 0,109 s no serviço e retornou 1.976 grupos de 76 servidores na rota de consentimentos de pagamentos. Leitura direta do CSV, SQL de controle e CLI confirmaram o pico em 03/11. O Banco do Brasil aparece como servidor em 16.060 falhas entre 62.960 válidas, 25,51%. O dia concentrou 16.796 das 82.952 falhas da rota no mês. Nenhuma evidência de código 529, duração de indisponibilidade ou latência pode ser extraída desse agregado.

**Validação.** `uv sync --locked`, Ruff e formatação aprovados. 198 rápidos em execução separada. A suíte completa passou nos 225 testes em 140,97 s, com 14 do kit 01 e 13 do kit 02, sem pulos. Os 24 casos externos das revisões anteriores passaram fora da suíte. A recuperação offline com os quatro originais levou 22,57 s. O novo controle independente do CSV levou 4,70 s.

**Simulações e limites.** Dois métodos para a mesma rota preservaram dez válidas e três falhas. A reativação do interpretador de chamadas por par recuperou uma edição preservada sem novo download. Não há interpretador habilitado para os oito conjuntos sem dicionário conferido. Aguardar revisão conjunta, repetir descoberta e prévia antes de nova coleta. A conferência de alterações manuais em `referencias_rede` continua registrada para avaliação futura.

## Revisão do [PR #4](https://github.com/jorgeribeiru/FlowWatch/pull/4) · R08 e R09

Base local e remota em `9dc3102`. Os nove testes externos executados fora do clone reproduziram seis falhas e três controles aprovados. Os mesmos nove passaram após as correções. Os 15 testes externos das revisões do Bloco B também passaram. Os ensaios de falhas do portal e de edições institucionais usam respostas e ZIPs simulados.

| Marco | Evidência |
| --- | --- |
| `0e38397` | Os quatro documentos de revisão locais estão protegidos pela regra da sprint. |
| R08 · `f6dd01c` | Quatro falhas antes. A edição de novembro anunciada como outubro vai para quarentena com hash e motivo, com ou sem data. Testes conferem os bytes em disco, a data anterior, a entrada da edição correta e a repetição sem duplicação. Em 30/10, consentimentos fecham e chamadas continuam parciais. |
| R09 · `a021431` | Duas falhas antes. HTTP 503, competência trocada e página ilegível preservam a última situação. Prévia, inventário, CLI e API distinguem uma consulta inconclusiva de uma lacuna real. A normalização restaura as quatro pendências sem alerta. |

**Validação local.** Ruff e formatação aprovados. Suíte completa com 209 aprovados em 103,03 s, nove casos permanentes adicionais, 183 rápidos, 14 do kit 01 e 12 do kit 02. Nenhum pulo. A recuperação offline dos quatro originais levou 20,15 s. A regressão dos três arquivos com 2.673.617 linhas levou 6,34 s.

**Controle independente.** A reconstrução temporária preservou 5.101.906 linhas. As oito conferências de rede fecharam. A leitura separada dos CSVs dos ZIPs por par com o módulo `csv` confirmou os 381 subtotais de cliente e 608 de servidor em volume bruto, sucessos, falhas de servidor, erros de cliente, válidas, linhas, dias e contrapartes. Nenhuma divergência. Os resultados de outubro e novembro seguem na tabela abaixo.

**Retomada.** Aguardar revisão conjunta. Veja a [recuperação de inventário anterior à R08](coleta.md#competência-incompatível-em-acervo-anterior-à-r08). Continuam pendentes os originais institucionais e a validação dos dicionários. Para avaliação futura, considerar conferir ou reconstruir `referencias_rede` a partir do LEIA-ME na recarga e no `verify`. Alterações manuais coerentes entre colunas dessa tabela derivada podem passar pela verificação atual. A revisão não identificou esse desvio na carga normal.

## F02.13 · Primeira família em 01/01/2027

| Commit | Evidência |
| --- | --- |
| `12cd446` | A primeira execução no Windows encontrou WinError 5 ao substituir o inventário. A repetição funcionou. O teste confirma repetição limitada e preservação do estado anterior diante de falha permanente. |
| `23ed02d` | A carga dos dois funis e das chamadas de outubro reproduziu 2.673.617 linhas. Antes, a consulta geral omitia novembro de chamadas. Agora ela e a filtrada apontam a mesma lacuna, inclusive na API e na CLI. |
| `bf6d1e3` | As oito comparações de mês e base conferem com os LEIA-ME. Os subtotais de cada papel reconciliam separadamente com os controles externos dos pares. A diferença permanece na rede. |
| `0a83340` | Calendário e regras de agregação expostos na cobertura. ZIPs sintéticos verificam preservação, hash do dicionário, conflito de versão e recarga. Nenhuma métrica institucional foi habilitada sem o dicionário da edição. |

**Consulta direta.** O catálogo anunciou apenas janeiro de 2027, com 15 conjuntos e 64 associações. A descoberta levou 1,185 s. A prévia levou 0,875 s e indicou 67.742.101.504 bytes livres. O formulário de outubro a dezembro de 2026 devolveu janeiro. A sincronização isolada em `.local/s02c/familia1.duckdb` foi repetida em 1,233 s com 15 pendências, zero falhas e zero bytes de ZIP. O link histórico de chamadas de APIs de novembro indicava 14,2 MB na página indexada. HEAD e GET retornaram 404. O índice legado e as cinco páginas legadas consultadas também responderam 404. Confira as [fontes, limites e critérios de retomada](chamadas-consentimentos.md).

**Originais reais preservados.** A carga local mantém 5.101.906 linhas de fatos e acrescenta oito referências de rede extraídas dos dicionários. Nenhuma linha nova de `chamadas-de-apis` ou `consentimentos`. Contagens de chamadas válidas nas quatro bases, por mês civil, em unidades de chamadas.

| Mês | Com par | Rede | Sem par | Sem par em pagamentos |
| --- | ---: | ---: | ---: | ---: |
| 2026-10 | 59.458.999.501 | 59.537.744.256 | 78.744.755 | 5.846.912 |
| 2026-11 | 58.427.130.501 | 58.496.519.287 | 69.388.786 | 6.329.980 |

**Validação local.** Ruff aprovado. A verificação final de formatação incluiu 43 arquivos, entre código e documentação. A suíte passou nos 200 testes em 195,02 s, sem pulos. Foram 174 rápidos, 14 com o kit 01 e 12 com o kit 02. As duas suítes externas anteriores também passaram, com oito e sete casos respectivamente. A regressão real da cobertura levou 12,30 s e a recuperação offline com os quatro originais levou 36,06 s. BTG → Nu manteve −6,55 p.p. e BTG → Itaú, +8,83 p.p.

**Retomada.** Repetir a prévia com os dois identificadores, conferir espaço e sincronizar. Validar os dicionários antes de modelar os campos físicos, comparar as chamadas por papel e reconciliar estoques na data de referência. Depois da revisão, a próxima família prevista trata disponibilidade e tempo de resposta por rota, sobrecarga e notas de resiliência. Não combinar percentis diários por média.

## Bloco B · evidências de 01/01/2027

| Etapa | Commits | Entrega |
| --- | --- | --- |
| F02.10 | `9173734` | Descoberta dinâmica das opções mensais, temas, conjuntos e links do portal. |
| F02.11 | `92b9119`, `109ec86`, `4013596`, `0f08b18` | Integridade herdada, histórico dos pareceres, cliente HTTPS, prévia, sincronização por arquivo e recuperação. |
| F02.12 | `46112fe`, `0f08b18`, `ab8bc4d` | Fechamento mensal, cobertura via CLI e API, saúde rápida e execução independente no Windows. |

### Verificação direta no portal

O [catálogo oficial](https://dados.openfinancebrasil.org.br/portal-de-dados/arquivos) respondeu HTTP 200. O formulário mensal ofereceu apenas janeiro de 2027, em curso. A consulta direta com o parâmetro de setembro, outubro, novembro e dezembro de 2026 devolveu o mesmo seletor de janeiro. Nenhuma dessas tentativas expôs ZIPs. A página inicial e as visões de pagamentos consultadas remetiam à página de arquivos. Não foi localizada API pública documentada para baixar esses agregados.

O portal apresentou 15 identificadores em 64 associações com temas. A tabela agrupa o inventário pela situação de análise local.

| Situação | Conjuntos anunciados |
| --- | --- |
| Contrato do Bloco A | `funil-de-conversao`, `chamadas-entre-instituicoes` |
| Chamadas e consentimentos pendentes | `chamadas-de-apis`, `consentimentos` |
| Disponibilidade e resiliência pendentes | `disponibilidade-diaria`, `disponibilidade-nota-do-mes`, `disponibilidade-nota-de-90-dias`, `nota-de-resiliencia` |
| Tempo e sobrecarga pendentes | `tempo-de-resposta-diario`, `tempo-de-resposta-nota`, `sobrecarga-diaria`, `sobrecarga-nota` |
| Reporte e qualidade pendentes | `reporte-diario`, `reporte-nota`, `mqd` |

A descoberta levou 1,001 s. A prévia levou 0,858 s e encontrou 0 links, com 73.014.468.608 bytes livres. A sincronização registrou 15 pendências em 0,849 s. Em banco separado, após a recuperação local abaixo, a prévia com `--recheck-known` encontrou quatro endereços registrados e quatro tamanhos desconhecidos. A tentativa efetiva levou 4,938 s e registrou HTTP 404 nos quatro endereços de outubro e novembro. Foram obtidos 0 ZIPs e 0 bytes de novos arquivos. Nenhum mês ausente foi registrado como volume zero.

### Recuperação local e testes offline

- Os quatro ZIPs de 26/12/2026 do kit 02 somam 92.774.338 bytes. A demonstração local com manifesto em banco separado levou 9,534 s. Após os quatro 404, a verificação levou 0,165 s, com fontes intactas e 5.101.906 linhas. O SQL conferiu 898 pares e 32.586 observações diárias. BTG → Nu manteve −6,55 p.p. e BTG → Itaú, +8,83 p.p.
- A API local temporária respondeu HTTP 200 em saúde e cobertura. As 19 linhas de cobertura incluem as 15 pendências de janeiro e quatro partições históricas validadas com tentativa remota malsucedida. A consulta filtrada para funil de outubro e novembro retornou duas linhas. Servidor encerrado após o ensaio.
- Com transporte simulado e bytes reais preservados, a prévia, primeira carga, repetição e verificações levaram 9,90 s na execução final. Quatro edições foram reconhecidas na repetição sem duplicação. Falha de rede, retomada, 304, mudança de edição, resposta parcial, esquema alterado, 404 e catálogo vazio foram exercitados offline.
- O teste de rejeição do primeiro CSV revelou que um DuckDB sem tabelas após rollback impedia nova tentativa. O commit `8b0002d` permite retomar nesse estado e mantém a proteção contra gravar no perfil parcial.
- Windows PowerShell 5.1 executou o script fora da raiz, registrou saída e terminou com código 0. A ação, o horário e a política IgnoreNew foram construídos em memória. Nenhuma tarefa foi registrada. Veja o [guia operacional](coleta.md).
- Ruff e formatação aprovados. Suíte local com 158 aprovados em 57,91 s, 134 rápidos, 14 do kit 01 e 10 do kit 02. Nenhuma falha ou pulo. A CI usa apenas testes sem kits.

Para retomar, verifique `git status -sb`, `git fetch origin` e a CI do SHA publicado. Consulte o [contrato](contrato.md), rode a prévia e confira a disponibilidade real antes de novo download. Aguardar revisão do Bloco B. Permanecem pendentes a validação de uma transferência ao vivo, o Bloco C e a F02.14.

## Revisão independente do Bloco B · R04 a R07

[PR #3 em rascunho](https://github.com/jorgeribeiru/FlowWatch/pull/3). Oito testes externos executados antes das mudanças sobre `a197770` deram sete falhas e um controle aprovado. Os mesmos oito passaram após as correções, incluindo o controle v1, v2 e repetição. Os cenários integram os testes permanentes do repositório.

| Correção | Commits | Problema reproduzido e garantia verificada |
| --- | --- | --- |
| R04 | `10b7c8b`, `450a157` | A restauração mantinha a v1 com resposta 304 ou nova transferência. A v2 íntegra volta a ser publicada mesmo com servidor oferecendo a v1 ou sem link. A origem e a data conhecida sobrevivem à restauração. Conflitos e danos ficam explícitos. |
| R05 | `8aae947` | A faixa ausente ou divergente provocava repetição de `bytes=3-`. O controle inválido é descartado e o próximo GET pode ser integral. Três bytes recebidos na retomada de um arquivo de seis contam como três. |
| R06 | `99e9460` | A alteração de um byte do JSONL passava com CSV válido. O CRC e os limites de expansão protegem a carga automática e por manifesto. A v1 continua ativa e a v2 danificada fica isolada com motivo. |
| R07 | `46c676a` | Um mês só de clientes habilitava indicadores de pagamento. Agora ficam apenas etapas e volumes. Intervalos ausentes têm diagnóstico, histórico local continua visível e `strat` resulta em 422. CLI, JSON e API conferidos. |

**Portal em 01/01/2027.** Descoberta em 0,980 s e prévia isolada em 0,822 s, com 72.760.885.248 bytes livres. Apenas janeiro de 2027, 15 conjuntos e 64 associações. Nenhum link ZIP anunciado. A aquisição de uma edição diretamente do portal continua pendente.

**Ensaio offline.** Transporte simulado com os quatro originais do kit integral. Carga de outubro, cópia do DuckDB temporário, inclusão de novembro, repetição e restauração da cópia de outubro. A sincronização recuperou as duas partições de novembro. A repetição seguinte manteve quatro revisões, as mesmas fontes e 5.101.906 linhas.

O ensaio de recuperação levou 18,34 s. A suíte completa passou nos 176 testes em 78,13 s, com 152 rápidos, 14 do kit 01 e 10 do kit 02, sem pulos. Ruff e formatação aprovados. A CI remota executa os rápidos. Consulte as verificações do PR para o SHA atual. Aguardar revisão conjunta antes de prosseguir.

## Segunda revisão do Bloco B

No commit `88dfc7d`, a reprodução dos sete testes externos deu cinco falhas e dois controles aprovados. Após as correções passaram os sete testes novos e os oito da primeira revisão. Os ensaios de restauração usaram exclusivamente bancos temporários.

| Correção | Commit | Antes e depois |
| --- | --- | --- |
| R04 | `f89f229` | Restaurar v1 após v2 e v3 permitia gravar uma v2 divergente e bloquear v4. A v3 foi recuperada, o recebido conflitante foi isolado e a v4 legítima entrou sem intervenção. A v2 idêntica conservou 02/11 em vez de registrar 04/11. Uma data desconhecida continuou nula. |
| R05 | `6329652` | Três bytes em resposta interrompida seguidos por seis bytes na repetição contavam como seis. Agora o tráfego soma nove e o arquivo final tem seis. |
| R07 | `e1b999a` | O par com bases CLIENTS gerava 20% e 90%. Agora retorna ausência de cobertura. Na partição mista, iniciador e ecossistema passavam de 35% para 70%. Agora mantêm 50% nos dois meses, assim como o par legítimo. |

Ruff e formatação aprovados. A suíte local passou nos 189 testes em 88,15 s, com 165 rápidos, 14 do kit 01 e 10 do kit 02. Nenhum pulo. A recuperação offline com os quatro originais levou 19,71 s e confirmou quatro revisões sem duplicação e 5.101.906 linhas. Os 12 membros passaram na [conferência de CRC](coleta.md#conferência-única-de-acervo-anterior-à-r06).

Nos bancos temporários dos dois perfis, a comparação com o SQL de `88dfc7d` manteve os quatro pareceres Markdown idênticos. No JSON mudou apenas `queries.funil.sql`. BTG → Nu variou −6,55 p.p. e BTG → Itaú, +8,83 p.p. Das 2.166 observações de 04a, 99 tinham base zero em outubro e 190 em novembro. As etapas 05, 06 e 07 mantiveram 2.166 linhas HYBRID cada.

Após a segunda revisão, o PR #3 foi aprovado em `d58bf3f` e integrado em `4930253`. A aquisição de ZIP ao vivo continua pendente. O diagnóstico de lacunas por conjunto passou à primeira família da F02.13. F02.14 permanece após a revisão dos três blocos.

## R03 · histórico do Bloco A

Reprodução em `211d95e` com cópias temporárias dos ZIPs e do manifesto. Para Belvo → Dock em outubro e novembro de 2026, corte 500, dois funis e chamadas de novembro geravam o mesmo JSON que a carga com outubro v3 incluído. O teste real falhou antes da correção. A seleção de fontes dependia apenas das datas com registros.

Com `ae3c066`, a cobertura segue as duas janelas consultadas e o escopo das partições ativas. A origem dos valores permanece restrita às datas observadas. As regressões reais de `1a94556` conferem a CLI, a API e o Markdown. O teste de Belvo → Dock guarda as duas exportações em pastas distintas e pode ser repetido conforme o [README](../README.md).

| Trecho da consulta | Sem chamadas de outubro no banco | Após incluir outubro v3 |
| --- | --- | --- |
| 26 a 30/09 | Arquivo ausente | Arquivo ausente |
| 01 a 31/10 | Arquivo ausente | Sem registros do par na rota. Fonte apenas de cobertura. |
| 01 a 30/11 | v7, oito sucessos em 22/11 | v7, mesmos oito sucessos em 22/11 |

A consulta agregada pelos IDs dos 898 pares de pagamento nos dois funis identificou os oito com registros da rota só em novembro. Todos separam outubro de novembro corretamente. No perfil parcial, BTG → Itaú fica fora do recorte e sem evidência T. Os testes incluem meses distantes, ausência de registros na rota e dia com apenas erros de cliente. Dias sem registro continuam ausentes.

Com os dois kits configurados, `uv sync --locked`, Ruff e formatação passaram. A suíte conjunta passou nos 119 testes em 44,30 s, com 96 rápidos, 14 reais do kit 01 e 9 reais do kit 02, sem falhas ou pulos. A recarga e a reconstrução reproduziram as 5.101.906 linhas da edição fixa. As classificações dos 1.121 pares permaneceram iguais. Os 182 pares divergentes somam 6.039.210 de 6.220.864 pedidos da etapa 04a (97,08%). Essa fração mede o volume dos pares, sem quantificar erros de chamada.

### Critérios da revisão do Bloco A atendidos no Bloco B

1. **Fechamento do período.** Distinguir arquivo integral de período fechado. Exibir `dados_ate` e, para um funil parcial até 12/11, suspender comparações, projeções e hipóteses mensais que pressupõem fechamento. Avaliar separadamente as chamadas.
2. **Histórico dos pareceres.** Identificar as exportações por edição ou conjunto de hashes. Conservar as duas saídas anteriores após revisão da fonte e evitar duplicação na repetição da mesma edição.
3. **Integridade das partições anteriores.** Conferir hashes de todos os artefatos ativos, inclusive os herdados ao carregar outra fonte. Testar Parquet modificado com a mesma contagem e ausência do ZIP preservado. Manter a verificação completa separada da sondagem rápida de saúde da API.

Os três critérios foram implementados e cobertos por regressões. F02.14 continua como última etapa obrigatória após A, B e C.

## Evidências do Bloco A antes da R03

| Passo | Commit | Entrega |
| --- | --- | --- |
| F02.6 | `8938fd5` | Perfis isolados, compatibilidade com bancos anteriores, seleção de fontes e proteção local. |
| F02.7 | `5d65150` | Manifesto, ZIP original, dicionário, origem, hashes, datas, histórico e quarentena. |
| F02.8 | `5d65150` | CSV em fluxo, Parquet tipado e publicação transacional das partições ativas. |
| F02.9 | `7a08dc3`, `47b152a`, `21ab6d2` | Oito consultas, serviço, CLI, API, pareceres e aceite independente dos originais. |

As duas cargas e a reconstrução independente em diretórios novos usaram apenas o manifesto e os ZIPs como entrada. As quatro partições mantiveram hashes idênticos entre as reconstruções. Uma conferência adicional comparou por posição todas as colunas originais com os Parquets externos, com zero diferenças. Controles e Parquets externos ficam restritos à validação.

| Perfil integral | Outubro de 2026 | Novembro de 2026 | Linhas |
| --- | ---: | ---: | ---: |
| Funil | 61.161 (v3) | 66.303 (v15) | 127.464 |
| Chamadas | 2.546.153 (v3) | 2.428.289 (v7) | 4.974.442 |
| Total | 2.607.314 | 2.494.592 | 5.101.906 |

Conferidos os 16 grupos mensais, incluindo 53.328 linhas de compartilhamento, 25.992 de pagamento, 27.864 de pagamentos automáticos e 20.280 de vínculo no funil. Os volumes das quatro bases foram validados separadamente.

| Base de chamadas | Linhas nos dois meses | Válidas em outubro | Válidas em novembro |
| --- | ---: | ---: | ---: |
| Dados do cliente | 4.197.424 | 38.987.338.515 | 38.645.232.892 |
| Portabilidade de crédito | 2.047 | 440.386 | 272.498 |
| Pagamentos | 476.359 | 590.407.457 | 691.452.759 |
| Segurança | 298.612 | 19.880.813.143 | 19.090.172.352 |

Nas chamadas há 4.075 pares direcionais e 109 rotas distintas. Pagamentos tem 2.370 pares e 21 rotas. As 890.322 linhas com erro de cliente correspondem a 1.788.559.226 chamadas preservadas. O perfil parcial continua com 128.097 linhas e série técnica apenas de BTG → Nu. As 633 linhas de chamadas desse perfil já estão contidas no integral.

Na coorte de 31/10 a 27/11, BTG → Nu variou −6,55 p.p., com 5.536 válidas e 5.529 sucessos. BTG → Itaú variou +8,83 p.p., com 2.293 válidas e 2.290 sucessos. Os dois pares coincidem com 01 e 02 na rota de consentimentos. Faltam 26 a 30/09 na coorte de outubro. Dos 1.121 pares de pagamento de novembro, 869 têm cobertura parcial. Dos 252 com registros nas 28 datas, 70 coincidem e 182 divergem. Todas as linhas reproduzem o diagnóstico externo. Divergência não identifica falha ou causa.

### Verificação e retomada

- Ambiente limpo com `uv sync --locked`, Ruff e formatação aprovados em 30 arquivos Python. Passaram 93 testes rápidos em 19,01 s, 14 com o kit 01 em 12,95 s e 7 com o kit 02 em 38,80 s. Suíte conjunta com 114 aprovados em 63,14 s, sem pulos. Os testes externos ficam fora da CI.
- A comparação de CLI, JSON, Markdown e API cobriu ambos os pareceres integrais. Em servidor local temporário, saúde, cobertura, reconciliação e investigação do Itaú responderam HTTP 200. O pacote wheel inclui os dois esquemas SQL.
- Ensaio local no Windows 11 Pro, i5-13450HX, 23,7 GiB de RAM, Python 3.12.16 e DuckDB 1.5.6. Uma execução de cada comando via função de entrada da CLI, sem inicialização do interpretador. Carga 16,89 s, recarga 0,374 s, demonstração sobre banco carregado 0,657 s, reconciliação de novembro 0,175 s e reconstrução separada 15,989 s. Pico do conjunto de trabalho medido pelo Windows em 156,95 MiB na carga e 179,61 MiB no processo completo. São observações locais, sujeitas a cache e concorrência.
- Espaço persistente por banco integral em bytes lógicos, excluindo kit, diretórios temporários e relatórios. Bronze 92.804.357, Silver 16.599.730 e DuckDB 1.323.008, somando 105,60 MiB.
- Para retomar, confira `git status -sb`, `git fetch origin`, `git log --oneline origin/main..HEAD` e a CI do SHA publicado. Reproduza a carga e os testes do [README](../README.md). Consulte o [contrato](contrato.md) antes de alterar formatos, filtros ou fórmulas. Os ZIPs atendem à edição atual dos dicionários. A coleta automática e as demais famílias permanecem pendentes.

# Sprint 01 · histórico integrado pelo PR #1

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

## Estado anterior à integração da Sprint 01

Confira `git status -sb`, `git log --oneline main..HEAD` e `git diff --check main`. Reproduza a demonstração e a suíte do README com o kit externo. O núcleo está pronto para revisão de PR. As chamadas cobrem só BTG para Nu e faltam cinco dias para fechar outubro. Atribuição causal continua fora do alcance.

Ponto de parada para revisão conjunta de R01 e R02. As correções foram testadas localmente. A confirmação anterior da CI em 9f9c266 não abrange estes commits. F03.2 ainda não começou.
