# Contrato local v1

Python 3.12 e DuckDB. Os resultados usam JSON estrito, datas ISO, meses AAAA-MM, taxas como frações e efeitos em pontos percentuais. Não há relógio de execução no resultado comparável. Os índices 0 e 1 correspondem a antes e depois. Taxas indefinidas são nulas e têm motivo. Os filtros inválidos geram `ValueError` e a ausência de funil gera sua subclasse `MissingCoverage`.

## Perfis da Sprint 02

Um arquivo DuckDB pertence a um único perfil. `demo` é a carga original da Sprint 01. `integral` usa `flowwatch.full.load_full(root: Path, db: Path)`, com a pasta de manifesto e ZIPs e o caminho do banco. Retorna a mesma lista de fontes ativas de `ingest.sources(con)`. Metadados em JSON estrito, datas em texto ISO. As views `funil`, `chamadas` e `fontes_ativas` preservam as colunas existentes. No integral, cobertura integral e IDs de escopo nulos. A origem é o ZIP oficial, com dicionário preservado. A revisão combina conjunto, mês, versão e hash do ZIP. Uma mesma versão com hash divergente exige investigação. Uma falha não substitui uma edição válida.

`flowwatch.catalog.query_catalog(con, resource: str, filters: dict)` retorna uma lista de dicionários em ordem estável. Os recursos são `months`, `flows`, `institutions`, `routes`, `coverage`, `stages`, `volumes`, `daily-failures`, `pair-clients`, `pair-servers`, `call-balance` e `reconciliation`. Filtros opcionais `client`, `server` (UUID), `start`, `end` (meses civis inclusivos), `base`, `flow`, `endpoint`. Rejeitar combinações incompatíveis com ValueError. Reconciliação exige start=end e usa a coorte do funil de pagamento. Campos das linhas em português. Sem observações, lista vazia. A CLI e a API usam o mesmo serviço.

### Mapa do armazenamento

Os dois perfis compartilham a consulta das fontes ativas em `flowwatch.storage`. Na carga integral, a leitura do dicionário e a conversão do CSV usam as mesmas definições de colunas e tipos. Os esquemas `storage/schema.sql` e `storage/full.sql` são recursos do pacote instalado. A carga encontra os arquivos com `importlib.resources`, inclusive quando o diretório atual fica fora do clone.

| Módulo em `src/flowwatch/storage/` | Responsabilidade |
| --- | --- |
| `profiles.py` | Identificar o perfil, reconhecer bancos da Sprint 01 e impedir cargas incompatíveis |
| `demo.py` | Conferir o manifesto e os CSVs do recorte e atualizar o histórico demonstrativo |
| `archives.py` | Ler manifesto, dicionário e referências da rede, validar os membros e extrair o CSV com conferência de CRC |
| `parquet.py` | Validar e tipar linhas, gravar partições, verificar a presença de pagamentos e definir as views |
| `artifacts.py` | Resolver a pasta do banco, conferir hashes e dicionários, preservar rejeições e publicar arquivos |
| `publication.py` | Coordenar a transação integral, as revisões, a recomposição dos metadados legados e a troca das views |

A coleta e a CLI continuam usando `flowwatch.full`. Essa entrada mantém os limites de expansão para a inspeção e a carga. Os caminhos `flowwatch.ingest` e `flowwatch.profiles` atendem a scripts e testes anteriores. A leitura da tabela mensal do dicionário continua acessível por `flowwatch.network.network_totals`.

O SQL de elegibilidade está em `flowwatch.rules.PAYMENT_PAIRS_SQL`. A análise e a verificação de cobertura usam a mesma seleção de pares. A cobertura exige uma base positiva para indicar a disponibilidade de conversão. A análise preserva os pares elegíveis com denominador zero.

### Originais e dados tipados

Na primeira carga, `collected_at` opcional registra em `coletado_em` a data documentada de coleta, nula se desconhecida. O catálogo interno `revisoes_integrais` guarda também o instante local de ingestão em `recebido_em` (TIMESTAMPTZ), excluído do resultado comparável. `gerado_em`, `apurado_em` e `dados_ate` descrevem a edição oficial. `origem` identifica a URL, `sha256` identifica o ZIP. O manifesto é a âncora de confiança local.

1. Bronze preserva o ZIP e o LEIA-ME em `<banco>.files/bronze/`. Antes de ler qualquer membro, a carga confere a estrutura e os limites de expansão de 24 GiB por ZIP, 8 GiB por CSV, 1 MiB para LEIA-ME e 16 GiB para JSONL ou outro membro. A primeira publicação exige CRC válido em todos os membros. A leitura do CSV e do JSONL usa blocos de 1 MiB. O JSONL permanece no ZIP, sem interpretação ou carga adicional. A inspeção preliminar do dicionário sozinha não certifica o ZIP.
2. Silver guarda um Parquet Zstandard por conjunto, mês e revisão. O DuckDB lê o CSV temporário com uma thread e limite configurado de 256 MB para o gerenciador de memória. Confere esquema, domínio, datas, contagens e unicidade das etapas. Os campos `sha256_csv` e `sha256_parquet` permitem conferir os conteúdos. Os caminhos `bronze`, `dicionario` e `parquet` são relativos à pasta `.files`.
3. A transação publica apenas a maior versão validada por conjunto e mês. A recarga da mesma edição verifica a integridade dos artefatos. Uma falha de validação reverte o lote e, se há uma cópia do ZIP, preserva o arquivo e o motivo em quarentena. Um manifesto inválido pode ser recusado antes da cópia. Se houver interrupção entre gravar arquivos e confirmar o catálogo, os arquivos ainda invisíveis só são reaproveitados com hashes iguais. As views usam caminhos absolutos. Após mover banco e pasta juntos, repita a carga antes de consultar.

### Consultas e reconciliação

O serviço retorna `profile`, `resource`, `filters` e `rows`. Os filtros do catálogo são compartilhados por CLI e API. IDs canônicos distinguem cliente e servidor. A cobertura conta pares direcionais distintos dentro de cada grupo. Somar pares de vários grupos pode repetir a mesma combinação. As etapas ficam separadas por fluxo e mês. Volumes por mês civil, base e rota exata incluem erros de cliente. As válidas somam sucessos e erros de servidor.

Para reconciliar, o conjunto de partida reúne os pares do funil de `pagamento`. Agregam-se as chamadas por dia e par em `pcm_reports_payments`, rota `/payments/v5/consents`, na janela das semanas fechadas às sextas. Uma data com apenas erros de cliente conta como observada com zero válidas. As contagens de 01 e 02 são comparadas com válidas e sucessos, respectivamente.

| Estado | Leitura |
| --- | --- |
| `sem_registro` | Nenhuma data observada. Volumes nulos. |
| `parcial` | Há registros em parte da janela. Volumes apenas dos dias observados. |
| `sem_etapas` | Há registros em todas as datas e falta 01 ou 02. |
| `confere` | Há registros em todas as datas e as duas contagens coincidem. |
| `diverge` | Há registros em todas as datas e ao menos uma contagem difere. |

Datas completas não garantem medição exaustiva. Ausência de registro não prova ausência de tráfego. Os arquivos por par têm escopo diferente dos totais do portal que incluem chamadas sem par identificado. Nenhum estado permite atribuir causalidade.

## Bloco B · execução e cobertura

`flowwatch.portal.discover(http)` lê o seletor mensal e associa os identificadores de conjuntos aos temas e links HTTPS. `flowwatch.collection.sync(db, ...)` aceita `preview`, `dataset`, `start`, `end` e `recheck_known`. A prévia lê o catálogo e os cabeçalhos. A execução usa o perfil integral, processa um arquivo por vez e registra o estado após cada tentativa por substituição atômica de `coleta/estado.json`. Uma falha posterior mantém as edições já publicadas. O bloqueio de sincronização é exclusivo por banco.

Para funil e chamadas por par, a inspeção do LEIA-ME gera um manifesto temporário. A origem deve corresponder ao endereço oficial canônico da edição. O carregador do Bloco A valida o CSV e publica a revisão. Outros conjuntos passam por verificação de ZIP e CRC e ficam preservados por hash, pendentes de contrato analítico. A confiança na primeira coleta depende do transporte HTTPS e da origem. O SHA-256 local identifica mudanças posteriores.

Para cada conjunto e competência suportados, a sincronização confronta todas as versões do inventário com as revisões do DuckDB, inclusive inativas. Para recuperar a maior versão válida basta republicar essa edição. Antes de publicar um ZIP recebido, o coletor compara origem e SHA-256 com o histórico da versão, inclusive quando um banco restaurado perdeu a revisão intermediária. Divergência no recebido leva à quarentena. Um conflito já presente no histórico interrompe a sincronização daquela competência sem escolher entre as cópias. A revalidação mantém a origem e a data da primeira coleta, nula se desconhecida.

`recovered` conta republicações locais, inclusive quando a consulta remota fica pendente ou falha. Com transferência ou revalidação bem-sucedida, uma recuperação entra em `changed`. A repetição idêntica entra em `unchanged`. `downloaded_bytes` soma os bytes lidos dos corpos de download na execução, inclusive os recebidos em `IncompleteRead.partial` e aqueles de edições rejeitadas. Os bytes da exceção entram uma vez no tráfego e ficam fora do prefixo gravado. O tamanho final está em `original.size`.

`flowwatch coverage` e `GET /coverage` usam `flowwatch.collection.coverage`. Recebem os filtros opcionais `dataset`, `start` e `end` inclusivos. Parâmetros desconhecidos resultam em HTTP 422. A resposta contém `profile`, `checked_at`, `issues` e `rows`. Cada linha representa conjunto e competência. Com filtro temporal, prévia, sincronização e cobertura incluem `requested` e diagnosticam em `issues` uma seleção vazia ou lacunas no intervalo delimitado. Esses diagnósticos são específicos da consulta. A cobertura offline considera apenas o inventário local.

| Campo | Leitura |
| --- | --- |
| `dataset`, `month`, `themes`, `scope` | Identificador oficial, competência, vínculos com os temas do portal e escopo integral. |
| `listed`, `url`, `last_attempt`, `status`, `reason` | Link anunciado, endereço conhecido e última tentativa. Uma carga local sem tentativa remota pode não ter link anunciado. |
| `last_success` | Instante UTC da última transferência ou revalidação bem-sucedida. Para edição sem execução remota, data de coleta documentada, se disponível. |
| `original`, `editions`, `active` | Último original sincronizado, histórico sincronizado por hash e edição efetivamente ativa no DuckDB. A revisão ativa pode ser anterior à última tentativa. |
| `preserved`, `validated`, `indicators` | Presença local do ZIP, publicação analítica no banco e recursos habilitados pela fonte. A presença é uma sondagem, sem recálculo de hash. |
| `version`, `dados_ate` | Metadados da edição ativa ou, na ausência dela, do original. Desconhecidos ficam nulos. |

A tentativa registra `validated` para carga validada, `preserved` para original sem análise, `unavailable` para ausência de link e `failed` para falha. Um 404 pode coexistir com `validated=true` quando o histórico local continua utilizável. Cada item de `editions` indica a presença do ZIP com `preserved`. Se o ZIP sem interpretador desaparecer, a consulta sinaliza a falta.

O funil habilita `stages`. Para `payment_conversion`, exige-se mês civil fechado e ao menos um par do fluxo `pagamento` com 04a positiva e etapa 10 nas bases PAYMENTS ou PAYMENTS/SECURITY. Chamadas habilitam `volumes` e, se houver registro de `pcm_reports_payments` na rota exata `/payments/v5/consents`, também `payment_calls`. São contagens observadas até a data indicada, inclusive zero. A tabela `indicadores_revisao` guarda a disponibilidade por revisão. Para bases antigas, a leitura consulta o Parquet e a próxima carga integral preenche os metadados. Os indicadores por fonte não garantem cobertura de um par. A consulta `/catalog/coverage` e a rastreabilidade R03 continuam independentes.

`GET /health` soma as contagens declaradas no catálogo. `verify` confere os arquivos ativos do banco integral, seus hashes SHA-256, os dicionários contra os ZIPs e as contagens. Toda publicação integral confere também as partições ativas herdadas. Essa validação não certifica arquivos ainda sem interpretador nem todas as edições inativas.

### Períodos e preservação dos pareceres

`funnel_coverage` informa `month`, `dados_ate` e `closed`. O mês fecha no último dia civil. No perfil legado sem data, `closed=null` preserva os cálculos anteriores. Para funil parcial, a aplicação mantém as contagens e o motivo, suspende a taxa do período incompleto, as variações, ranking, projeções e hipóteses dependentes do fechamento. Na reconciliação, `funil_parcial` precede as demais classificações. A cobertura das chamadas tem `dados_ate` próprio.

A exportação acrescenta ao nome 20 dígitos hexadecimais do SHA-256 do conteúdo JSON e Markdown, incluindo versões e hashes das fontes. Uma nova edição gera outro par de caminhos. Uma repetição idêntica reutiliza os arquivos. Se o conteúdo existente divergir, a exportação para sem substituí-lo.

## F02.13 · Chamadas de APIs e consentimentos

A [modelagem da primeira família](chamadas-consentimentos.md) detalha as fontes, unidades, dimensões, regras de agregação e limites. A resposta de cobertura inclui `gaps`, com `dataset`, `start`, `end` e estado `missing_file` para cada faixa consecutiva ausente. O intervalo é inclusivo. Cada limite omitido usa o extremo conhecido nos conjuntos selecionados. Sem inventário suficiente, os limites desconhecidos ficam nulos. Para um filtro temporal, `requested.dataset` continua sendo uma string para um conjunto, uma lista para vários ou nulo para todos. O filtro é repetível em `sync`, `coverage` e `GET /coverage`.

Nas linhas das fontes institucionais, `methodology` informa dimensões conceituais, agregação e janela da metodologia. `partial` compara a data declarada ao fim da janela e fica nulo sem data. Esse metadado não certifica que todos os dias ou instituições foram observados. O campo `dictionary_sha256` do original recebido registra o hash dos bytes do LEIA-ME quando presente. A validação de CRC não habilita indicadores.

**R08.** Para ZIPs sem interpretador, `original.reference_month` registra o mês explícito reconhecido no LEIA-ME, ou nulo se desconhecido. O campo pode faltar em edições antigas. O valor AAAA-MM admite sufixos como a quantidade de dias. Uma divergência com o mês anunciado resulta em `failed`, `reason` e `rejected_sha256` antes da reserva da versão. O ZIP rejeitado fica em quarentena. A edição anterior, a data da coleta e `last_success` permanecem disponíveis. A competência nunca é inferida de `Dados até`, do nome de um CSV ou do calendário.

**R09.** A descoberta distingue meses anunciados em `months` de consultas inconclusivas em `inconclusive_months`. A prévia, a sincronização e a cobertura expõem a lista de competências inconclusivas e `catalog_unreadable`, que indica falha de leitura do índice principal. Esses diagnósticos e os problemas de descoberta em `issues` abrangem o catálogo consultado. Os filtros delimitam as linhas e lacunas. Um mês inconclusivo interrompe intervalos de `gaps` e não cria linhas. Sem índice nem página mensal legível, só se diagnosticam lacunas internas ao acervo local. Sem nova tentativa de arquivo, a linha anterior conserva seus metadados e não entra no contador de tentativas pendentes. A recuperação local e a opção explícita de rever endereços conhecidos continuam disponíveis. Uma sincronização com leitura normal substitui o diagnóstico transitório.

**R13.** O campo adicional `confirmed_months` identifica as competências com resposta conclusiva na descoberta. Em inventários anteriores, a cobertura usa uma lista vazia até a próxima sincronização. A leitura de uma página histórica não apaga a falha do índice. Nesse cenário misto, `gaps` mostra as ausências registradas por conjunto, sem extrapolar intervalos entre o acervo e as páginas isoladas. Os meses confirmados permitem processar links, registrar pendências e orientar `next_step` conforme o resultado local. Nas demais competências, sem reconsulta efetiva, são preservados `listed`, `status`, `reason`, `last_attempt`, `last_success` e a procedência das edições. A orientação de nova descoberta pode mudar sem alterar esse histórico.

O catálogo acrescenta `pair-clients`, `pair-servers` e `call-balance`. Cada linha identifica arquivo, escopo, revisão, hash e data de cobertura. A referência da rede vem da seção mensal do LEIA-ME de chamadas por par. O carregador registra as referências por mês, versão, hash e base na tabela `referencias_rede`. Só as edições ativas participam das consultas. Bancos integrais anteriores recebem as referências ao repetir `load --profile integral` com o manifesto confiável.

## F02.13 · Falhas diárias e resiliência

`catalog daily-failures` e `GET /catalog/daily-failures` usam os filtros opcionais `start`, `end`, `base`, `endpoint`, `client` e `server`. O intervalo contém meses civis inclusivos. A chave de cada linha é data, base, rota exata e ID do servidor. A consulta lê somente as chamadas ativas com par identificado. `clientes_observados` e `clientes_com_falhas` contam IDs de instituições no papel de cliente, a segunda contagem exigindo uma falha positiva. Ambas são distintas dentro do grupo.

| Campo | Numerador | Denominador |
| --- | --- | --- |
| `taxa_falhas` | `falhas` do servidor no dia | `validas` do mesmo servidor e dia |
| `participacao_dia` | `falhas` do servidor no dia | `falhas_dia` de todos os servidores |
| `peso_dia_no_mes` | `falhas_dia` da rota | `falhas_mes` da rota |

Os quocientes são frações, nulas quando falta base positiva. Válidas somam sucessos e erros da classe servidor. Os erros da classe cliente ficam em `erros_cliente`. O filtro de cliente delimita toda a população. O filtro de servidor seleciona linhas depois do cálculo das participações. Cada base e rota tem totais próprios. Os totais diários e mensais se repetem nas linhas de servidor e não devem ser somados.

Uma edição integral incompleta permite as comparações diárias observadas. O total mensal e o peso do dia ficam nulos até o fechamento declarado. O perfil parcial conserva a taxa do par e omite ambos os totais da rota e as duas participações. `mes_fechado` depende de `dados_ate` e fica nulo sem essa data. Arquivo, hash, versão, origem quando disponível e cobertura acompanham a linha.

A CLI e a API acrescentam `periods` à resposta desse recurso. Para cada mês no intervalo, `status` distingue `missing_file`, `out_of_scope`, `no_records` e `observed`, separadamente de `closed`. Um limite omitido considera o extremo conhecido das fontes de chamadas e o outro limite informado. Sem fonte nem limites, a lista fica vazia. As linhas diárias não preenchem datas ausentes.

**R10.** A falta de arquivo tem precedência. Com fonte demonstrativa, somente a base de pagamentos e o par declarado pertencem ao recorte. Um filtro explícito de outra base, cliente ou servidor retorna `out_of_scope`. O texto da rota não determina a base. Se o filtro estiver dentro do escopo e não houver linhas, o mês retorna `no_records`. Isso inclui uma base sem observações na fonte integral.

**R11.** Na sincronização com escrita, antes de verificar versões ou reutilizar uma resposta 304, o coletor reconcilia metadados incompletos dos ZIPs preservados das duas famílias, inclusive edições inativas. Confere SHA-256, limites do arquivo, CRC e LEIA-ME. A lista `unreported` registra os campos sem valor reconhecível nessa leitura. Ela evita reabrir um arquivo a cada sincronização apenas porque faltam campos. A data de coleta e a origem são mantidas separadas da apuração e da geração. A prévia e a cobertura não migram o inventário. Veja a [recuperação do histórico](coleta.md#histórico-anterior-à-r11).

**R12.** Na cobertura de coleta das oito fontes, `methodology` descreve a janela esperada, o nível da medida, a unidade, a agregação e o limite de comparação com pares. As notas mensais distinguem servidor, nível e entidade, ou instituição. Os níveis de tempo de resposta aparecem em `levels`. Os mesmos metadados são fornecidos com o ZIP pendente. `next_step` orienta a retomada. A [modelagem de resiliência](resiliencia.md) registra a distinção entre metodologia e observações validadas.

## F02.13 · Reporte e qualidade

`discover(http, check_months=())` e `sync(db, check_months=())` aceitam competências explícitas adicionais, correspondentes a `--check-month` em `sync`. Quando o portal devolve outra competência, a solicitada entra em `inconclusive_months`. As competências anunciadas continuam em `months`. A ausência de uma partição no kit pode ser diagnosticada localmente sem consultar o portal. Uma resposta histórica inconclusiva interrompe as lacunas conforme R09 e preserva a fonte local.

Em `coverage`, as linhas de `reporte-diario`, `reporte-nota` e `mqd` incluem `methodology` e `next_step` mesmo quando falta o ZIP. A metodologia descreve a janela civil esperada, a fonte pública e o grão conceitual. Os limites de taxas são frações. `next_day_08` significa até as 8h do dia seguinte. `seven_days` significa até sete dias da chamada. As notas são institucionais. `partial=null` indica ausência de data verificável. `version_checked` registra a inspeção do original para o controle de versões, inclusive na migração de acervos anteriores. Uma versão desconhecida continua nula.

Os controles de `flowwatch.reporting` operam somente sobre entradas conceituais já compatibilizadas. `participation_rate` soma contagens disjuntas por prazo. `pcm_context` separa nota e status publicados da conferência local das duas taxas da instituição inteira. `obligation_rate` recebe um mapa completo de obrigações por dia e família de uma única entidade, ou `None` quando faltam dados. Um mapa vazio só é válido com ausência de obrigações comprovada. O filtro de famílias não multiplica chaves. Taxas indefinidas e avaliações sem base ficam nulas.

Esses controles são exercitados com simulações e permanecem fora dos indicadores publicados. Ainda faltam ZIPs e dicionários para validar os campos e a cobertura. Veja as [regras de agregação, de comparação e de retomada](reporte-qualidade.md).

## Ingestão e versões do perfil demo

`flowwatch.ingest.load(data_dir, db)` recebe dois caminhos, o diretório de entrada e o arquivo DuckDB. Retorna a lista ordenada de metadados ativos, também acessível com `flowwatch.ingest.sources(con)`. As chaves são `kind`, `mes`, `versao`, `arquivo`, `sha256`, `bytes`, `linhas`, `cobertura`, `cliente_id` e `servidor_id`. Os dois IDs delimitam o recorte de chamadas. O funil integral deixa esses campos nulos no catálogo.

O SHA256SUMS e a pasta fontes ficam ao lado de entrada. O hash do CSV é distinto do hash do ZIP original. A confiança inicial depende do kit preservado. Alterar conteúdo e manifesto não transforma a edição em uma fonte autenticada.

- A transação valida todo o lote antes do commit. A chave de revisão é conjunto, mês e versão. Conteúdo diferente sob a mesma chave já carregada causa erro. A maior versão aprovada é a ativa.
- As views `funil` e `chamadas` mostram as colunas originais mais `versao`. Contagens usam BIGINT, datas usam DATE, ordem e versão usam INTEGER. Os demais campos são textuais. A classe é nula nos sucessos.
- O funil exige unicidade por versão, mês, fluxo, iniciador, detentor e etapa. Nas chamadas, preservar a multiplicidade evita apagar chamadas válidas com chaves aparentes repetidas. Apenas o perfil `demo` limita as chamadas a um recorte mensal de um par.

## Análise

Nos dois perfis, a análise e a cobertura usam a mesma seleção de pares de pagamento. Antes da agregação, a consulta exige 04a e 10 nas bases PAYMENTS ou PAYMENTS/SECURITY para o mesmo iniciador, detentor, mês e fluxo. Em seguida, inclui as demais etapas desse par no mês, inclusive 05, 06 e 07 em HYBRID. Registros incompatíveis continuam consultáveis no catálogo e ficam fora das comparações, ranking, residual, cenários e hipóteses. Se o par solicitado não for elegível em um dos meses, a investigação retorna `MissingCoverage`. Com 04a igual a zero, o par elegível permanece nas contagens e a taxa é nula. Com 04a positiva e 10 igual a zero, a taxa é 0%.

`flowwatch.analysis.analyze(con, q)` recebe uma conexão aberta pelo chamador e um objeto `Query(client, server, before, after, cutoff=500)`. O fluxo é pagamento. A aplicação valida UUIDs canônicos, ordem dos meses e corte inteiro positivo.

| Bloco | Conteúdo |
| --- | --- |
| `comparisons` | Seis grupos com `periods`, `delta_pp`, `delta_y`, `relative_change` da taxa e `reach_delta_pp` por etapa. Em cada período, n corresponde a 04a e y a 10. |
| `ranking` | Linhas por ID com contagens, taxas, pesos e efeitos de taxa e composição. Inclui corte, cobertura e totais. O residual usa o ID `other` quando existente. |
| `stages` | Contagens por período e variação do alcance de 05, 06 e 07 em p.p. para os detentores no corte. |
| `volume` | Janelas, semanas e médias semanais. Duração, intensidade e conversão em contagens da etapa 10. A diferença é observado menos esperado. |
| `technical` | Disponibilidade, motivo, série diária, meses civis, coortes e janelas de 28 dias. Datas faltantes constam em `missing`. Somente coortes completas permitem comparar com 01 e 02. |
| `queries` | SQL e parâmetros executados sobre as views ativas. As consultas de funil e chamadas agregam separadamente para evitar multiplicação de contagens. |

### R03 · Cobertura das chamadas no parecer v1

O serviço acrescenta `technical.coverage` ao JSON da investigação. A CLI e a API usam o mesmo resultado. A lista cobre a união dos dois intervalos inclusivos de `queries.chamadas.params`, do início de cada coorte ao fim do respectivo mês civil. Há uma linha por trecho mensal consultado, inclusive no mês anterior quando a coorte começa nele. A interseção das janelas conta uma só vez. Meses intermediários fora de ambas ficam de fora.

Cada linha contém `start`, `end`, `status`, `source`, `version`, `sha256`, `observed_days` e `zero_valid_dates`. Versão e hash identificam a edição ativa quando existe. O hash é o do CSV no perfil parcial e o do ZIP no integral. `source` referencia o nome em `sources` apenas quando a fonte se aplica ao par.

| Estado | Interpretação para a rota exata de consentimentos |
| --- | --- |
| `missing_file` | Falta a partição ativa de chamadas do mês. Fonte, versão e hash nulos. |
| `out_of_scope` | O arquivo ativo se restringe a outro par. Fonte nula e edição identificada para explicar o recorte. |
| `no_records` | A fonte cobre o par, mas não retornou linhas na rota e nas datas consultadas. |
| `observed` | A consulta encontrou ao menos uma data com registro do par na rota. |

`observed_days` conta datas distintas com registros. Zero datas não implica tráfego zero. Um dia com apenas erros de cliente aparece em `daily` e `zero_valid_dates`, com zero válidas. Esse dia fica fora de `missing`. Uma janela sem observações mantém contagens nulas quando há série em outra janela. Sem nenhuma observação, `available=false`, as séries do contrato v1 permanecem vazias e a cobertura continua disponível.

`sources` cataloga o funil e as fontes de chamadas aplicáveis à consulta, inclusive as que serviram apenas para aferir cobertura. `evidence.T.sources` inclui exclusivamente os arquivos com observações. Sem registros, o parecer omite T. No Markdown, a tabela de cobertura distingue os quatro estados e as fontes ativas indicam quais forneceram valores. A cobertura consultada não certifica o fechamento da edição.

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
