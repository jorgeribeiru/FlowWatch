# Operação da coleta local

## Mapa do código

As entradas continuam sendo `flowwatch.collection.sync` e `flowwatch.collection.coverage`. A CLI usa ambas e a API de leitura usa apenas a segunda.

| Arquivo em `src/flowwatch/collection/` | Onde alterar cada regra |
| --- | --- |
| `__init__.py` | Prévia ou escrita, ordem das tentativas, contadores e persistência após cada item |
| `inventory.py` | Bloqueio por banco, troca atômica com repetição, leitura do inventário e das revisões do DuckDB |
| `diagnostics.py` | Filtros, indicadores, competências inconclusivas e lacunas por conjunto |
| `planning.py` | Combinação do catálogo com o histórico, reconsulta de URLs e estimativa de espaço |
| `editions.py` | Metadados, conflitos, recuperação, transferência, publicação e quarentena |

`flowwatch.portal.discover` interpreta o catálogo e `flowwatch.transfer.Http` cuida de HTTPS e retomada. Ambos têm consumidores diretos e mantêm os caminhos originais. A cada chamada de `sync`, o coordenador usa o transporte e o relógio vigentes. A recuperação e a publicação recebem os mesmos limites e o mesmo leitor de metadados.

Os testes internos usam `tests/support/` para o portal, ZIPs e transporte. As revisões externas ainda importam `Portal` de `test_collection`, os construtores de `test_full`, `synthetic` de `test_resilience` e `URL`, `Response` e `simulated` de `test_transfer`. Esses nomes apontam para as implementações compartilhadas.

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

### Conferir competências fora do seletor

Para repetir uma consulta histórica, use `sync --preview --check-month 2026-11` e depois `sync --check-month 2026-11` no mesmo banco. A opção é repetível e acrescenta competências ao formulário `mes`. Os filtros de conjunto e intervalo continuam delimitando as transferências. Somente links encontrados no portal e endereços registrados com `--recheck-known` entram na prévia.

Uma resposta com outro mês gera código 2 e diagnóstico em `issues` e `inconclusive_months`, mesmo com zero falhas de transferência. O inventário local mantém as edições anteriores. Cada sincronização registra o diagnóstico da sua própria descoberta. Repita as opções históricas para reconferir esses meses. O campo `checked_at` data a conferência do catálogo. Uma página inconclusiva não cria tentativas fictícias de arquivo.

Na primeira sincronização de `reporte-diario`, `reporte-nota` e `mqd`, o coletor confere também os originais legados com metadados completos, inclusive os inativos. Se houver erro, siga a [recuperação de histórico](#histórico-anterior-à-r11). Preserve o inventário anterior. A confirmação de versão não habilita a leitura de medidas. Consulte os [critérios por fonte](reporte-qualidade.md).

### Após falha ou interrupção

1. Consulte `coverage`, o campo `reason` e o log. O retorno 2 indica falha parcial ou problema de descoberta. Verifique `issues`, `failed` e `pending` separadamente. Fontes sem publicação podem ficar pendentes mesmo com retorno 0.
2. Corrija a causa local, por exemplo espaço insuficiente. Repita a mesma sincronização. O arquivo parcial e seu controle de URL, ETag forte e tamanho conhecido permitem retomar com Range e If-Range. Um HTTP 206 com faixa ou comprimento inconsistente invalida o controle. A execução seguinte pode buscar o arquivo inteiro. Compare `downloaded_bytes` com `original.size` para distinguir tráfego recebido e tamanho final.
3. Execute `verify --profile integral` para conferir a publicação local. Uma falha de integridade em uma partição ativa impede nova publicação nesse banco. Preserve a coleção afetada e restaure de uma cópia íntegra ou reconstrua em outro caminho. Uma fonte ausente no portal não revoga o histórico local.
4. Se a fonte antiga voltar a responder, use `sync --preview --recheck-known` e depois `sync --recheck-known`. A opção não recupera edições que deixaram de ser servidas.

### Restauração e lacunas

Para comparar várias fontes, repita `--dataset` na CLI ou `dataset` em `GET /coverage`. Por exemplo, `flowwatch coverage --dataset funil-de-conversao --dataset chamadas-entre-instituicoes --start 2026-10 --end 2026-11`. Cada item de `gaps` indica um intervalo inclusivo sem registro do conjunto. Sem filtros, o intervalo vai da menor à maior competência do inventário. Informe os limites e os conjuntos explicitamente para incluir uma fonte inteiramente ausente. O filtro de tempo nunca cria URLs de download.

Um conjunto ausente em uma competência do catálogo pode aparecer com `missing_file`. Um conjunto anunciado que ainda não tem link aparece como `unavailable`. Veja também `validated` e `preserved` para saber se há uma fonte local. Os estados `no_records` e `observed` pertencem à investigação de um par, depois que a fonte está disponível. Consulte o [contrato das chamadas e dos consentimentos](chamadas-consentimentos.md).

**Consulta inconclusiva (R09 e R13).** Se o portal devolver outra competência, falhar ou apresentar uma página ilegível, consulte `issues` e `inconclusive_months`. Os meses afetados ficam fora das novas lacunas. Uma linha antiga ainda pode aparecer com a última situação conhecida. Confira `last_attempt` antes de interpretar `listed`. A prévia, sozinha, não atualiza o inventário.

Com `catalog_unreadable=true`, confira também `confirmed_months`. Por exemplo, se o índice falhar e apenas dezembro responder a `--check-month 2026-12`, o coletor ainda processa dezembro. Se o MQD aparecer sem link, essa pendência conta uma vez. As edições de outubro e novembro mantêm a última situação conhecida. A opção `--recheck-known` permite novas tentativas nos endereços registrados, mesmo com o índice indisponível. Uma tentativa efetiva atualiza o histórico. A CLI de sincronização mantém o código 2 pelo problema de descoberta. Repita a sincronização após a recuperação do portal e confira a atualização dos diagnósticos.

No Windows, se a troca atômica do inventário for bloqueada temporariamente, o coletor repete a troca após 50, 150 e 300 ms. Se o bloqueio persistir, a execução termina com erro e a versão anterior permanece legível.

- **Banco restaurado e pasta preservada.** Guarde cópia dos dois antes de intervir. Execute `sync` no conjunto e período afetados. O coletor verifica a maior edição registrada no histórico local, republica o ZIP íntegro quando necessário e preserva origem e data de coleta conhecidas. Uma data ausente no estado antigo fica nula. Confira `recovered`, a versão em `coverage` e o resultado de `verify`. Uma resposta 304, a oferta de uma edição antiga ou a retirada do link não impedem a recuperação local. Se o original falhar na conferência, a última versão válida permanece ativa e `reason` indica o problema.
- **ZIP ausente.** Confira `editions` por hash e o campo `preserved`. Para edição inativa, procure uma cópia confiável do mesmo ZIP no backup ou kit, confira o SHA-256 com `Get-FileHash` e recomponha a pasta em uma cópia separada da coleção. Compare com o hash registrado antes de repor um arquivo ausente. Para um conjunto sem interpretador, repita `sync` para buscar a edição disponível, que pode ser diferente da perdida. Sem backup nem publicação com o mesmo hash, a recuperação exata fica pendente.
- **Intervalo ausente.** Compare `sync --preview --dataset funil-de-conversao --start 2026-10 --end 2026-11` com `coverage` usando os mesmos filtros. Verifique `requested` e `issues`. A CLI de sincronização retorna 2 se houver lacunas diagnosticadas. Uma linha com `listed=false` e `validated=true` pode continuar consultável a partir do histórico local. Um intervalo vazio não permite concluir que o volume foi zero.
- **ZIP rejeitado.** A carga integral guarda o original e o motivo em `<banco>.files/quarentena/`. Falhas antes da carga ficam em `<banco>.files/coleta/quarentena/`. Preserve o material para análise e repita a sincronização quando houver uma edição íntegra. O CRC confere os membros do ZIP, sem validar a equivalência semântica entre CSV e JSONL.

Para testar em outro banco passe o mesmo `--db` à prévia, à sincronização e a `coverage`. Para a API, defina `FLOWWATCH_DB` com o caminho absoluto. O diretório `<banco>.files/coleta/` guarda estado, tentativas parciais, originais ainda sem interpretação e quarentena de pré-validação. As fontes suportadas usam também a estrutura Bronze/Silver. Mantenha banco e pasta juntos. O sistema libera o bloqueio por banco ao encerrar o processo. O DuckDB pode recusar a escrita se outro processo mantiver uma consulta aberta. Nesse caso repita após a leitura.

Se o portal voltar a oferecer uma versão intermediária, confira o hash em `editions` e a data em `collected`. A tentativa atualiza `last_attempt` e, em caso de sucesso, `last_success`. Um ZIP divergente fica em quarentena e uma próxima versão legítima pode ser recebida normalmente. Se a mensagem indicar conflito no próprio histórico, preserve o inventário e ambas as cópias. Compare com o manifesto ou um backup confiável em ambiente separado antes de restaurar a coleção.

### Histórico anterior à R11

Alguns inventários antigos não registraram versões e datas que constavam do LEIA-ME com dois pontos após o rótulo. A primeira sincronização do conjunto e da competência faz a conferência dos originais que precisam dessa leitura, mesmo sem link novo. Uma edição sem versão reconhecível continua sem versão. A coleta não preenche uma data histórica com o dia da atualização.

- Se o material local estiver íntegro e o servidor enviar bytes diferentes para uma versão conhecida, confira `rejected_sha256` e o motivo em `coleta/quarentena`. A próxima versão legítima pode ser recebida normalmente.
- Diante de arquivo ausente, hash divergente, falha de leitura ou conflito entre duas edições já preservadas, a coleta daquela competência do conjunto falha antes de receber outra edição. Os demais itens continuam. Preserve o banco e a pasta de arquivos. Em cópia separada, confira os hashes de `editions` e restaure a cópia correspondente a partir de backup confiável. Se houver dois hashes da mesma versão, confirme a procedência de ambos antes de escolher o inventário íntegro.
- Rode `sync` com o conjunto e o mês delimitados. Confira `original`, `editions`, `collected` e `reason` em `coverage`. A recuperação de metadados não habilita indicadores de serviço.

### Competência incompatível em acervo anterior à R08

1. Suspenda as escritas nesse acervo e preserve uma cópia do banco, se existir, e de toda a pasta `<banco>.files`. A atualização não remove edições antigas. A verificação `verify` cobre as partições analíticas ativas e não certifica ZIPs apenas preservados.
2. Rode `uv run --locked flowwatch coverage --db $banco --dataset chamadas-de-apis --dataset consentimentos`. Para cada hash em `editions`, localize `path` sob `<banco>.files`, confira o SHA-256 com `Get-FileHash` e leia o LEIA-ME dentro do ZIP. Compare o campo explícito `Mês de referência` com `month` da linha. Examine todas as versões, inclusive inativas. Em inventários antigos, `reference_month` pode faltar mesmo quando o dicionário contém o campo. Uma data em outra competência, por si só, não comprova erro.
3. Se houver contradição, registre conjunto, competência, versão, hash e motivo. Mantenha o acervo original intacto. Para recuperar, use uma cópia íntegra anterior à entrada incompatível ou um caminho novo para banco e inventário. Reponha as partições analíticas pelo manifesto confiável, se aplicável. Em seguida, use a prévia e a sincronização no destino separado. Por exemplo, para a edição de outubro de chamadas, escolha um caminho ainda livre em `$destino`.

```powershell
$filtros = @('--db', $destino, '--dataset', 'chamadas-de-apis', '--start', '2026-10', '--end', '2026-10')
uv run --locked flowwatch sync @filtros --preview
uv run --locked flowwatch sync @filtros
uv run --locked flowwatch coverage @filtros
```

Confira a edição aceita, o dicionário, o hash, a data de coleta e a repetição sem duplicação. Antes de trocar de acervo, compare também as outras competências e revisões com o backup. Um banco novo registra a nova coleta. Para manter a data histórica, é preciso recuperar o inventário íntegro correspondente. Se faltar uma edição necessária e o portal não a oferecer, mantenha a recuperação pendente e as cópias preservadas.

### Conferência única de acervo anterior à R06

Na raiz do clone, aponte `$acervo` para uma pasta de originais confiáveis. Repita para o Bronze e para `coleta/originais` de cada acervo legado, se presentes. O comando lê todos os membros sem extraí-los. O primeiro erro interrompe o ensaio. Registre os hashes dos ZIPs conferidos para evitar repetir a varredura em consultas rotineiras.

```powershell
$acervo = (Resolve-Path ../FlowWatch_Kit_Sprint_02/originais).Path
@'
from pathlib import Path
from zipfile import ZipFile
import sys
from flowwatch.full import check_archive_limits

paths = sorted(Path(sys.argv[1]).rglob("*.zip"))
if not paths:
    raise SystemExit("Nenhum ZIP encontrado")
for path in paths:
    with ZipFile(path) as archive:
        check_archive_limits(archive)
        if len(set(archive.namelist())) != len(archive.infolist()):
            raise SystemExit(f"Membros duplicados em {path}")
        bad = archive.testzip()
        if bad is not None:
            raise SystemExit(f"CRC inválido em {path} / {bad}")
        print(path.name, len(archive.infolist()), "OK")
'@ | uv run --locked python - "$acervo"
```

Em caso de erro, preserve o arquivo e recupere uma cópia íntegra da mesma edição. A conferência do CRC complementa a comparação do SHA-256 com o manifesto. A carga de novas edições já executa a verificação dos membros.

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
