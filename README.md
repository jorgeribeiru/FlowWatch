# FlowWatch

Investigue a conversão de consentimentos de pagamentos com redirecionamento. Compare dois meses, identifique quais detentores mais contribuíram para a variação e confira as evidências no mesmo relatório. Estudo independente com [dados públicos do Open Finance Brasil](https://dados.openfinancebrasil.org.br/portal-de-dados/arquivos) preservados em 26/12/2026.

## Demonstração local

Use [uv](https://docs.astral.sh/uv/) e Python 3.12. O uv instala o interpretador e as dependências se necessário. Depois da instalação, as análises são locais, sem credenciais ou acesso ao portal.

Extraia o kit da Sprint 01 ao lado do clone. A raiz do kit deve conter `entrada/`, `fontes/` e `SHA256SUMS.txt`. Somente os testes de aceite usam `referencia/`. Os dados e relatórios ficam fora do Git.

```powershell
uv sync --locked
uv run flowwatch demo --data-dir ../FlowWatch_Kit_Sprint_01/entrada
```

A demonstração carrega os quatro CSVs, verifica a base e gera dois pareceres. Os caminhos saem no terminal. Abra o Markdown em `.local/reports/` e o JSON de mesmo nome para investigar uma afirmação. O nome inclui os dois IDs, os meses e o corte. Uma nova execução com os mesmos filtros substitui os relatórios locais. Use outro `--output-dir` para preservar uma execução.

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

Todos os comandos aceitam `--db CAMINHO`. Para reconstruir sem apagar a base existente, use `demo` com um caminho novo. O padrão é `.local/flowwatch.duckdb`. A carga valida o SHA-256 do manifesto e de cada CSV. O comando `verify` compara catálogo e contagens ativas e confere a relação entre 10 e 04a. Uma versão nova com erro reverte o lote. Reimportar uma edição antiga preserva a edição mais alta aprovada por conjunto e mês.

## Como interpretar

- A conversão é a soma da etapa 10 dividida pela soma da 04a. Base zero gera taxa indefinida. As etapas posteriores podem aparecer sem registro da etapa anterior.
- O ranking separa variação da taxa e da participação de cada detentor. O corte vale nos dois meses. O residual reúne também entradas e saídas. Quando só há exposição em um mês, a contribuição líquida do residual é atribuída à composição por convenção.
- A semana pertence ao mês da sexta-feira de fechamento. A estimativa aplica a taxa anterior à nova base. O resultado depende da ordem das substituições e não quantifica Pix liquidados, pessoas ou perdas financeiras.
- O kit cobre chamadas apenas do BTG para a Nu. Faltam 26 a 30 de setembro na primeira coorte. O Itaú tem funil e fica sem série técnica. Os agregados não permitem concluir causalidade.
- Para auditar, localize o código da tabela em `evidence`, siga os caminhos em `inputs` e `result`, confira versão e hash em `sources` e consulte `queries` para ver o SQL e os parâmetros. A consulta pressupõe a mesma versão ativa. Veja o [contrato](docs/contrato.md).

### Quando o parecer limita a interpretação

Se nenhum detentor atingir o corte nos dois meses, o ranking mantém o residual e o parecer explica por que não há comparação individual. O corte só muda em uma nova consulta solicitada pelo analista. Uma lista de hipóteses vazia indica evidência insuficiente para as hipóteses avaliadas. A estabilidade de uma etapa exige duas medidas comparáveis.

Se 04a for zero no mês inicial, falta a taxa usada na estimativa. A duração e as contagens semanais continuam disponíveis. Se apenas a base final for zero, a estimativa e a diferença valem zero, e a taxa final continua indefinida. Uma taxa inicial medida de 0% permite estimar normalmente.

Após a carga, reproduza os dois casos da revisão sem substituir os relatórios da demonstração.

```powershell
uv run flowwatch investigate --client 0bd0b05e-ce18-5105-bbe9-ddf16a79eff9 --server 926e3037-a685-553c-afa3-f7cb46ff8084 --before 2026-10 --after 2026-11 --cutoff 10000 --output-dir .local/revisao-s01
uv run flowwatch investigate --client 63157678-2559-4c12-a1f8-859a278e408a --server a72a6d4f-79be-5362-afb6-f8d9c9c39cf5 --before 2026-10 --after 2026-11 --cutoff 500 --output-dir .local/revisao-s01
```

## API local de leitura

Com a base já carregada, inicie o servidor em um terminal.

```powershell
uv run uvicorn flowwatch.api:create_app --factory --host 127.0.0.1 --port 8000
```

Para outro banco, defina `$env:FLOWWATCH_DB` antes de iniciar. Em outro terminal, consulte a saúde e os resultados do mesmo serviço usado pela CLI.

```powershell
$base = 'http://127.0.0.1:8000'
$filtros = 'client=0bd0b05e-ce18-5105-bbe9-ddf16a79eff9&server=926e3037-a685-553c-afa3-f7cb46ff8084&before=2026-10&after=2026-11&cutoff=500'
Invoke-RestMethod "$base/health"
Invoke-RestMethod "$base/comparisons?$filtros"
Invoke-RestMethod "$base/ranking?$filtros"
Invoke-RestMethod "$base/investigation?$filtros"
```

O documento OpenAPI está em `/openapi.json`. As quatro rotas usam GET. A investigação retorna o JSON completo. As outras consultas analíticas recortam suas seções. Um filtro inválido gera 422, ausência de funil gera 404 e indisponibilidade do banco gera 503. A falta de chamadas mantém a investigação disponível com `technical.available=false`. Encerre com Ctrl+C antes de atualizar o banco em outro processo.

Os grupos de desenvolvimento e API são instalados por padrão. Para executar somente o núcleo, use `uv run --locked --no-default-groups flowwatch verify`.

## Testes

```powershell
uv run ruff check .
uv run ruff format --check .
uv run pytest -m "not real"
$env:FLOWWATCH_KIT = (Resolve-Path ../FlowWatch_Kit_Sprint_01).Path
uv run pytest -m real
uv run pytest
```

Sem a variável, o pytest informa quais testes reais pulou. A CI executa as verificações rápidas com dados mínimos. [Progresso e retomada](docs/progresso.md).
