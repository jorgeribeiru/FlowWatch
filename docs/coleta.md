# Operação da coleta local

## Fonte e escopo

A página [Arquivos publicados](https://dados.openfinancebrasil.org.br/portal-de-dados/arquivos) oferece o formulário mensal `mes`. Na verificação de 01/01/2027 não foi identificada API pública documentada para esses arquivos mensais. A descoberta lê o HTML, as opções de competência, os identificadores `data-conjunto`, os temas `data-tipo` e os links de download. As chamadas transacionais de pagamento ficam fora da coleta.

A sincronização seleciona links HTTPS do próprio host com nome `AAAA-MM_conjunto.zip`. O mesmo conjunto e mês em vários temas gera uma tentativa. Links conflitantes, páginas vazias e competências devolvidas incorretamente aparecem em `issues`. O programa não constrói URLs históricas de ZIP a partir de meses supostos. O alcance do histórico depende do que o portal publicar. A opção `--recheck-known` inclui endereços já documentados na coleção local.

## Prévia e sincronização

Na raiz do projeto execute `uv sync --locked`. Antes de uma carga volumosa, consulte a prévia, confira o disco e delimite o intervalo se necessário.

```powershell
uv run --locked flowwatch discover
uv run --locked flowwatch sync --preview
uv run --locked flowwatch sync
uv run --locked flowwatch coverage
uv run --locked flowwatch verify --profile integral
```

A prévia consulta os cabeçalhos HTTP sem baixar os ZIPs. `files` inclui URLs com falha de sondagem. Os tamanhos podem mudar entre a sondagem e a transferência. A execução é sequencial. Cada transferência confere a disponibilidade de espaço, com reserva de 512 MiB e margem para duas cópias do tamanho conhecido. Antes da conversão de uma fonte suportada, a checagem inclui espaço para o original e duas vezes o tamanho declarado do CSV. Esses limites não garantem espaço para todo um lote com tamanhos desconhecidos.

O cliente aceita apenas HTTPS no domínio oficial, inclusive após redirecionamento. Limites de 8 MiB por página, 8 GiB por download, timeout de 30 segundos por operação e três tentativas em falhas transitórias, com esperas de um e dois segundos. Um 404 encerra a tentativa daquele arquivo. Sem ETag forte, a execução pode baixar novamente os mesmos bytes para comparar SHA-256. Com ETag forte, uma resposta 304 permite reutilizar a edição conferida. Uma mudança de metadados provoca nova verificação de conteúdo.

### Após falha ou interrupção

1. Consulte `coverage`, o campo `reason` e o log. O retorno 2 indica falha parcial ou problema de descoberta. Verifique `issues`, `failed` e `pending` separadamente. Fontes sem publicação podem ficar pendentes mesmo com retorno 0.
2. Corrija a causa local, por exemplo espaço insuficiente. Repita a mesma sincronização. O arquivo parcial e seu controle de URL e ETag permitem retomar com Range e If-Range quando o servidor confirma a faixa e a edição. Sem confirmação, uma nova transferência integral evita misturar versões.
3. Execute `verify --profile integral` para conferir a publicação local. Uma falha de integridade em uma partição ativa impede nova publicação nesse banco. Preserve a coleção afetada e restaure de uma cópia íntegra ou reconstrua em outro caminho. Uma fonte ausente no portal não revoga o histórico local.
4. Se a fonte antiga voltar a responder, use `sync --preview --recheck-known` e depois `sync --recheck-known`. A opção não recupera edições que deixaram de ser servidas.

Para testar em outro banco passe o mesmo `--db` à prévia, à sincronização e a `coverage`. Para a API, defina `FLOWWATCH_DB` com o caminho absoluto. O diretório `<banco>.files/coleta/` guarda estado, tentativas parciais, originais ainda sem interpretação e quarentena de pré-validação. As fontes suportadas usam também a estrutura Bronze/Silver. Mantenha banco e pasta juntos. O sistema libera o bloqueio por banco ao encerrar o processo. O DuckDB pode recusar a escrita se outro processo mantiver uma consulta aberta. Nesse caso repita após a leitura.

## Agendador de Tarefas do Windows

O projeto não registra tarefa ao instalar ou testar. O script usa o interpretador da pasta `.venv`, caminhos absolutos e o banco integral padrão. A API pode permanecer desligada. Para validar o script sem baixar ZIPs, execute na raiz do clone

```powershell
$script = (Resolve-Path .\scripts\sync.ps1).Path
powershell.exe -NoProfile -NonInteractive -File $script -Preview
```

Os logs ficam em `.local\logs\sync-*.log`, com início, banco, saída da CLI e código de término. Para banco alternativo, use `-Database` com caminho absoluto. Para incluir origens antigas, acrescente `-RecheckKnown`. Respeite a política de execução de scripts da máquina.

### Ativação opcional após revisão

Este exemplo cadastra uma tarefa diária às 08h locais para o usuário conectado. Execute apenas quando decidir ativar o agendamento. Não sobrescreve uma tarefa existente. Mantenha o clone e o ambiente virtual nesse caminho.

```powershell
$nome = 'FlowWatch-Coleta'
$raiz = (Resolve-Path .).Path
$script = (Resolve-Path .\scripts\sync.ps1).Path
$exe = (Get-Command powershell.exe).Source
$argumentos = '-NoProfile -NonInteractive -WindowStyle Hidden -File "' + $script + '"'
$acao = New-ScheduledTaskAction -Execute $exe -Argument $argumentos -WorkingDirectory $raiz
$hora = New-ScheduledTaskTrigger -Daily -At '08:00'
$opcoes = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable
Register-ScheduledTask -TaskName $nome -Action $acao -Trigger $hora -Settings $opcoes
Get-ScheduledTaskInfo -TaskName $nome
```

Para suspender, reativar ou consultar a tarefa, use o comando correspondente.

```powershell
Disable-ScheduledTask -TaskName 'FlowWatch-Coleta'
Enable-ScheduledTask -TaskName 'FlowWatch-Coleta'
Get-ScheduledTaskInfo -TaskName 'FlowWatch-Coleta'
```

## Validação sem rede

`uv run --locked pytest -m "not real"` usa respostas HTTP simuladas e arquivos sintéticos. Com `FLOWWATCH_KIT_FULL` configurado, `uv run --locked pytest tests/test_collection.py -k offline_history` usa transporte simulado e os quatro ZIPs reais preservados. Os resultados desses testes medem o processamento local. O [registro da verificação no portal](progresso.md) identifica separadamente o que foi obtido pela rede.
