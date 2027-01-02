# FlowWatch

Investigue a conversão de consentimentos de pagamentos com redirecionamento. Compare dois meses, identifique quais detentores mais contribuíram para a variação e confira as evidências no mesmo relatório. Estudo independente com [dados públicos do Open Finance Brasil](https://dados.openfinancebrasil.org.br/portal-de-dados/arquivos) preservados em 26/12/2026.

## Organização local

Use Python 3.12 e [uv](https://docs.astral.sh/uv/). Execute os comandos na raiz do clone. Os testes rápidos e a instalação funcionam sem os kits. Para reproduzir os dados preservados, mantenha as pastas extraídas ao lado do clone.

| Caminho relativo ao clone | Conteúdo e uso |
| --- | --- |
| `../FlowWatch_Kit_Sprint_01/` | Perfil parcial com `entrada/`, `fontes/`, `referencia/` e `SHA256SUMS.txt` |
| `../FlowWatch_Kit_Sprint_02/` | Perfil integral com `manifesto.csv`, `originais/`, dicionários e controles de validação |
| `../FlowWatch_Apoio/` | Material privado opcional de revisão e recuperação. A aplicação e a suíte permanente não dependem dessa pasta |
| `.local/` | Bancos, originais coletados, históricos, logs e pareceres locais |
| `.venv/` | Ambiente criado por `uv sync --locked` e usado pelo script do Windows |

Antes da primeira carga, confira os hashes de cada kit. Preserve os ZIPs de distribuição fora do clone. Para recuperar um banco, mantenha a pasta `.files` correspondente e siga o [guia de restauração](docs/coleta.md#restauração-e-lacunas).

## Coleta automática local

Consulte o [catálogo oficial](https://dados.openfinancebrasil.org.br/portal-de-dados/arquivos) e veja a estimativa de armazenamento antes de sincronizar.

```powershell
uv sync --locked
uv run --locked flowwatch discover
uv run --locked flowwatch sync --preview
uv run --locked flowwatch sync
uv run --locked flowwatch coverage
```

`discover` percorre as competências do formulário e lista conjuntos, temas e links oficiais. `sync` percorre por padrão todo o histórico anunciado. Ele usa `.local/integral.duckdb` e a pasta adjacente `.files`. Pode iniciar sem kit. Se ainda não há partições analisáveis, consulte `coverage` para ver as pendências. A saúde e as investigações exigem um banco publicado.

A prévia informa os bytes conhecidos dos ZIPs (`known_bytes`), arquivos de tamanho desconhecido (`unknown_sizes`) e espaço disponível (`free_bytes`). Reserve também espaço para as revisões, os Parquets e o CSV temporário da maior partição. Uma soma de zero com tamanhos desconhecidos é inconclusiva. Para limitar a execução ou usar um banco separado, repita os mesmos filtros na prévia e na carga.

```powershell
$escopo = @('--db', '.local/historico.duckdb', '--dataset', 'funil-de-conversao', '--start', '2026-10', '--end', '2026-11')
uv run --locked flowwatch sync @escopo --preview
uv run --locked flowwatch sync @escopo
uv run --locked flowwatch coverage @escopo
```

Na [primeira família da F02.13](docs/chamadas-consentimentos.md), repita `--dataset` para consultar várias fontes. Cada intervalo ausente aparece em `gaps` com o respectivo conjunto. A prévia consulta o portal e `coverage` consulta o inventário local da última sincronização.

```powershell
$familia = @('--dataset', 'chamadas-de-apis', '--dataset', 'consentimentos', '--start', '2026-10', '--end', '2026-11')
uv run --locked flowwatch sync @familia --preview
uv run --locked flowwatch coverage @familia
```

Repita `sync` após interrupções. Para reconsultar também URLs oficiais conhecidas que saíram do catálogo, inclua `--recheck-known` na prévia e na execução. Uma pendência ou um 404 preserva a edição local aprovada. O código de saída 0 inclui meses ainda sem publicação. O código 2 com resultado JSON indica falha parcial ou de descoberta, detalhada em `issues` ou `rows`. O código 1 indica erro da operação. O Agendador do Windows pode executar [scripts/sync.ps1](scripts/sync.ps1) diariamente. Consulte o [guia de operação](docs/coleta.md) para ativar, verificar e desativar o agendamento.

### Verificar se há dados de reporte

Consulte a [matriz dos 15 conjuntos e o caso de 03/11/2026](docs/reporte-qualidade.md). Para verificar meses fora do seletor, repita `--check-month` na prévia e na sincronização. A opção amplia a descoberta. Para limitar os arquivos, use `--start` e `--end`.

```powershell
uv run --locked flowwatch sync --preview --check-month 2026-11
uv run --locked flowwatch sync --check-month 2026-11
uv run --locked flowwatch coverage --dataset reporte-diario --dataset reporte-nota --dataset mqd --start 2026-11 --end 2026-11
```

Confira `inconclusive_months` e `issues` antes de interpretar `gaps`. Se o portal devolver outro mês, a consulta é inconclusiva. O kit integral permite analisar as falhas por dia e o saldo de chamadas sem par. Os prazos de envio e as obrigações por família exigem fontes próprias.

## Instalação e demonstração integral

O uv instala o interpretador e as dependências se necessário. Depois da instalação, as análises são locais, sem credenciais ou acesso ao portal.

Na raiz do clone, instale o ambiente e indique a pasta que contém `manifesto.csv` e `originais/` do kit 02. Esses são os únicos insumos da carga integral. O perfil `integral` inclui todos os fluxos e bases dos quatro ZIPs de outubro e novembro de 2026. A data informada abaixo é a da coleta documentada para este kit.

```powershell
uv sync --locked
$kit = (Resolve-Path ../FlowWatch_Kit_Sprint_02).Path
uv run --locked flowwatch demo --profile integral --data-dir $kit --collected-at 2026-12-26
uv run --locked flowwatch verify --profile integral
```

O comando `demo` carrega, verifica e grava os pareceres BTG → Nu e BTG → Itaú com corte 500 em `.local/reports/`. Os arquivos com prefixo `integral_` correspondem ao banco `.local/integral.duckdb`. Mantenha a pasta `.files` adjacente ao banco, pois contém os originais, dicionários e Parquets locais. A carga inicial usa espaço temporário adicional para um CSV de cada vez.

Para retomar, repita a carga. Se uma edição falhar, consulte `quarentena/` dentro de `.files`, confira o manifesto e a origem e tente novamente com a fonte íntegra. Para reconstruir separadamente, escolha um caminho novo.

```powershell
uv run --locked flowwatch load --profile integral --data-dir $kit --collected-at 2026-12-26
uv run --locked flowwatch load --profile integral --data-dir $kit --collected-at 2026-12-26 --db .local/outra.duckdb
uv run --locked flowwatch verify --profile integral --db .local/outra.duckdb
```

### Demonstração parcial da Sprint 01

O perfil padrão `demo` mantém o banco `.local/flowwatch.duckdb`. Cada banco aceita um único perfil, inclusive ao usar `--db`. Extraia o kit 01 ao lado do clone com `entrada/`, `fontes/` e `SHA256SUMS.txt`. Apenas os testes usam `referencia/` e os controles do kit 02.

```powershell
uv run flowwatch demo --data-dir ../FlowWatch_Kit_Sprint_01/entrada
```

A demonstração carrega os quatro CSVs, verifica a base e gera dois pareceres. Os caminhos saem no terminal. Abra o Markdown em `.local/reports/` e o JSON de mesmo nome para investigar uma afirmação. O nome inclui os IDs, os meses, o corte e uma assinatura do conteúdo. Repetir uma exportação idêntica reutiliza os arquivos. Uma nova edição preserva as anteriores.

### Outros filtros e comandos individuais

```powershell
uv run flowwatch load --data-dir ../FlowWatch_Kit_Sprint_01/entrada
uv run flowwatch verify
$btg = '0bd0b05e-ce18-5105-bbe9-ddf16a79eff9'
$nu = '926e3037-a685-553c-afa3-f7cb46ff8084'
$itau = '9c721898-9ce0-50f1-bf85-05075557850b'
uv run flowwatch investigate --client $btg --server $nu --before 2026-10 --after 2026-11 --cutoff 500
uv run flowwatch investigate --client $btg --server $itau --before 2026-10 --after 2026-11 --cutoff 100
```

O perfil parcial confere os hashes do manifesto e dos CSVs. O integral compara os ZIPs com o manifesto e verifica os dicionários. Em ambos, `verify` compara catálogo e contagens ativas e confere a relação entre 10 e 04a em pagamentos. Uma versão nova com erro reverte o lote. Reimportar uma edição antiga preserva a edição mais alta aprovada por conjunto e mês.

### Consultar o perfil integral

Use os IDs definidos acima. Os filtros por mês são inclusivos. Para reconciliar, escolha um único mês do funil. A coorte pode incluir dias do mês anterior.

```powershell
uv run flowwatch catalog months --profile integral
uv run flowwatch catalog flows --profile integral
uv run flowwatch catalog institutions --profile integral --client $btg
uv run flowwatch catalog routes --profile integral --base pcm_reports_payments
uv run flowwatch catalog coverage --profile integral
uv run flowwatch catalog call-balance --profile integral
uv run flowwatch catalog pair-clients --profile integral --client $btg --base pcm_reports_payments
uv run flowwatch catalog pair-servers --profile integral --server $itau --base pcm_reports_payments
uv run flowwatch catalog stages --profile integral --flow vinculo-de-conta
uv run flowwatch catalog volumes --profile integral --base pcm_reports_payments --endpoint /payments/v5/consents --start 2026-11
uv run flowwatch catalog daily-failures --profile integral --base pcm_reports_payments --endpoint /payments/v5/consents --start 2026-11 --end 2026-11
uv run flowwatch catalog reconciliation --profile integral --start 2026-11 --end 2026-11 --client $btg --server $itau
uv run flowwatch investigate --profile integral --client $btg --server $itau --before 2026-10 --after 2026-11 --cutoff 500
```

As consultas de etapas aceitam fluxo. As de chamadas aceitam base e rota exata. A descoberta por instituição mantém o papel de cada ID. A taxa de conversão especializada está disponível apenas para pagamentos com redirecionamento. A taxa de falhas diárias usa as chamadas válidas de cada rota. Veja o [contrato de consulta](docs/contrato.md) e o [progresso da sprint](docs/progresso.md).

### Localizar um pico de erros de servidor

Com o kit integral carregado, a consulta abaixo encontra o dia com mais falhas na rota em novembro e o servidor com mais falhas nesse dia. Os três quocientes usam bases diferentes. Consulte a [investigação de 03/11 e a cobertura de resiliência](docs/resiliencia.md) antes de interpretar os números.

```powershell
$recorte = @('--profile', 'integral', '--start', '2026-11', '--end', '2026-11', '--base', 'pcm_reports_payments', '--endpoint', '/payments/v5/consents')
$serie = uv run --locked flowwatch catalog daily-failures @recorte | ConvertFrom-Json
$serie.rows | Where-Object { $_.falhas_dia -gt 0 } |
    Sort-Object @{Expression='falhas_dia';Descending=$true}, data, @{Expression='falhas';Descending=$true}, servidor_id |
    Select-Object -First 1 data, servidor, validas, falhas, falhas_dia, falhas_mes, taxa_falhas, participacao_dia, peso_dia_no_mes
```

## Como interpretar

- A conversão é a soma da etapa 10 dividida pela soma da 04a. Base zero gera taxa indefinida. As etapas posteriores podem aparecer sem registro da etapa anterior.
- O ranking separa variação da taxa e da participação de cada detentor. O corte vale nos dois meses. O residual reúne também entradas e saídas. Quando só há exposição em um mês, a contribuição líquida do residual é atribuída à composição por convenção.
- A semana pertence ao mês da sexta-feira de fechamento. A estimativa aplica a taxa anterior à nova base. O resultado depende da ordem das substituições e não quantifica Pix liquidados, pessoas ou perdas financeiras.
- O perfil parcial cobre chamadas apenas de BTG para Nu. O integral também mostra a série do Itaú. Em ambos faltam 26 a 30 de setembro na primeira coorte. Datas sem registro ficam ausentes. Mesmo com todas as datas, uma divergência em relação ao funil não identifica falha ou causa.
- Confira a data de fechamento do funil. Se uma edição declarar um mês incompleto, o parecer informa até quando existem contagens e suspende as comparações e projeções mensais. A cobertura das chamadas é independente.
- Para auditar, localize o código da tabela em `evidence`, siga os caminhos em `inputs` e `result`, confira versão e hash em `sources` e consulte `queries` para ver o SQL e os parâmetros. A consulta pressupõe a mesma versão ativa. Veja o [contrato](docs/contrato.md).

### Quando o parecer limita a interpretação

Na tabela de cobertura, confira se o arquivo de chamadas estava disponível, se o recorte incluía o par e em quais datas houve registros. Um dia com zero válidas é observado. A lista `technical.coverage` do JSON detalha os intervalos e `evidence.T.sources` identifica os arquivos que forneceram valores. Para reproduzir a regressão de Belvo → Dock com o kit 02, defina `FLOWWATCH_KIT_FULL` conforme a seção de testes e execute `uv run --locked pytest -q tests/test_full_acceptance.py -k belvo`. O teste utiliza uma cópia temporária do manifesto e compara os dois cenários pela CLI e pela API.

Se nenhum detentor atingir o corte nos dois meses, o ranking mantém o residual e o parecer explica por que não há comparação individual. O corte só muda em uma nova consulta solicitada pelo analista. Uma lista de hipóteses vazia indica evidência insuficiente para as hipóteses avaliadas. A estabilidade de uma etapa exige duas medidas comparáveis.

Se 04a for zero no mês inicial, falta a taxa usada na estimativa. A duração e as contagens semanais continuam disponíveis. Se apenas a base final for zero, a estimativa e a diferença valem zero, e a taxa final continua indefinida. Uma taxa inicial medida de 0% permite estimar normalmente.

Após a carga, reproduza os dois casos da revisão sem substituir os relatórios da demonstração.

```powershell
uv run flowwatch investigate --client 0bd0b05e-ce18-5105-bbe9-ddf16a79eff9 --server 926e3037-a685-553c-afa3-f7cb46ff8084 --before 2026-10 --after 2026-11 --cutoff 10000 --output-dir .local/revisao-s01
uv run flowwatch investigate --client 63157678-2559-4c12-a1f8-859a278e408a --server a72a6d4f-79be-5362-afb6-f8d9c9c39cf5 --before 2026-10 --after 2026-11 --cutoff 500 --output-dir .local/revisao-s01
```

## API local de leitura

Com a base já carregada, inicie o servidor em um terminal. Para o perfil parcial padrão, deixe `FLOWWATCH_DB` sem definição.

```powershell
$env:FLOWWATCH_DB = (Resolve-Path .local/integral.duckdb).Path
uv run uvicorn flowwatch.api:create_app --factory --host 127.0.0.1 --port 8000
```

Para outro banco, defina `$env:FLOWWATCH_DB` antes de iniciar. Em outro terminal, consulte a saúde e os resultados do mesmo serviço usado pela CLI.

```powershell
$base = 'http://127.0.0.1:8000'
$filtros = 'client=0bd0b05e-ce18-5105-bbe9-ddf16a79eff9&server=926e3037-a685-553c-afa3-f7cb46ff8084&before=2026-10&after=2026-11&cutoff=500'
Invoke-RestMethod "$base/health"
Invoke-RestMethod "$base/coverage"
Invoke-RestMethod "$base/coverage?dataset=chamadas-de-apis&dataset=consentimentos&start=2026-10&end=2026-11"
Invoke-RestMethod "$base/catalog/call-balance?base=pcm_reports_payments"
Invoke-RestMethod "$base/catalog/daily-failures?start=2026-11&end=2026-11&base=pcm_reports_payments&endpoint=/payments/v5/consents"
Invoke-RestMethod "$base/coverage?dataset=funil-de-conversao&start=2026-10"
Invoke-RestMethod "$base/catalog/coverage"
Invoke-RestMethod "$base/catalog/reconciliation?start=2026-11&end=2026-11"
Invoke-RestMethod "$base/comparisons?$filtros"
Invoke-RestMethod "$base/ranking?$filtros"
Invoke-RestMethod "$base/investigation?$filtros"
```

O documento OpenAPI está em `/openapi.json`. As rotas usam GET. `/catalog/{resource}` recebe os mesmos filtros da CLI como parâmetros da URL. A investigação retorna o JSON completo. Comparações e ranking recortam suas seções. Um filtro inválido gera 422, ausência de funil na investigação gera 404 e indisponibilidade do banco gera 503. A falta de chamadas mantém a investigação disponível com `technical.available=false`. Encerre com Ctrl+C antes de atualizar o banco em outro processo.

No perfil integral, `/coverage` lê a situação da coleta e `/catalog/coverage` agrega as partições validadas. `/health` verifica o catálogo rapidamente. Para conferir os hashes dos ZIPs e Parquets ativos, os dicionários e as contagens, use `uv run --locked flowwatch verify --profile integral`. A API não inicia downloads.

Os grupos de desenvolvimento e API são instalados por padrão. Para executar somente o núcleo, use `uv run --locked --no-default-groups flowwatch verify`.

## Testes

```powershell
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest -m "not real"
$env:FLOWWATCH_KIT = (Resolve-Path ../FlowWatch_Kit_Sprint_01).Path
uv run --locked pytest -m "real and not full"
$env:FLOWWATCH_KIT_FULL = (Resolve-Path ../FlowWatch_Kit_Sprint_02).Path
uv run --locked pytest -m full
uv run --locked pytest
```

Sem cada variável, o pytest pula os testes do respectivo kit. O aceite integral compartilha uma carga temporária por sessão. `test_full_load.py` verifica a recarga e a reconstrução independente, `test_full_analysis.py` confere os indicadores e `test_full_acceptance.py` cobre as interfaces e os cenários de cobertura. A carga usa apenas cópias de `originais/` e `manifesto.csv`. Os testes usam `controle/` separadamente para verificar as saídas. A CI executa Ruff, formatação e apenas os testes rápidos com dados mínimos.

Consulte o [mapa do armazenamento](docs/contrato.md#mapa-do-armazenamento) para localizar as regras de ingestão, os dois esquemas SQL e a verificação dos artefatos.
