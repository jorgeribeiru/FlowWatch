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

Último ensaio do núcleo no diretório de desenvolvimento, 39 testes rápidos e 10 reais passaram. Próxima verificação em cópia limpa antes de habilitar F03.1. Nenhum resultado da CI remota confirmado.
