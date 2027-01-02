# F02.13 · Chamadas de APIs e consentimentos

## Alcance em 01/01/2027

O [catálogo oficial](https://dados.openfinancebrasil.org.br/portal-de-dados/arquivos) lista os dois conjuntos em janeiro de 2027, sem links de ZIP. O portal indica que o dicionário aplicável acompanha cada edição na seção 4 do LEIA-ME. Os ZIPs de outubro e novembro preservados no kit contêm apenas funil e chamadas por par. A análise disponível nesta entrega usa as linhas de chamadas por par e os controles mensais de rede publicados nos respectivos LEIA-ME. Não há microdados institucionais novos nesta carga.

## Qual pergunta cada fonte responde

| Fonte | Grão e dimensões | Medida e operação permitida |
| --- | --- | --- |
| `chamadas-entre-instituicoes` | Dia, base, cliente, servidor, endpoint, desfecho e classe de erro | Chamadas com os dois lados identificados. Somar volumes, mantendo a multiplicidade das linhas. |
| LEIA-ME da mesma edição | Mês civil e base, no escopo da rede | Chamadas válidas declaradas para o arquivo, para as telas e diferença. Conferir com a soma dos pares antes de interpretar a diferença. |
| `chamadas-de-apis` | Dia, base, instituição, papel, endpoint, método e código HTTP | Chamadas por instituição. Somar dentro de um único papel. Não há ID da contraparte nesse grão. |
| `consentimentos` | Dia, instituição e papel, com medidas de pessoa física e jurídica quando informadas | Estoque de consentimentos ativos e contagens de clientes distintos na data de referência. Comparar fotografias, sem acumular dias. |

O identificador da instituição é a chave de entidade. Nomes e famílias de API são atributos descritivos. Para cada edição, conjunto, mês de referência, versão declarada e SHA-256 identificam a procedência. As dimensões da tabela são chaves de agrupamento. A unicidade física das duas fontes institucionais ainda precisa ser verificada nos arquivos. Nenhum processamento deduplica chamadas por essas dimensões.

## Chamadas com contraparte conhecida

As consultas `catalog pair-clients` e `catalog pair-servers` produzem subtotais separados pelo lado que chamou e pelo lado que atendeu. Cada linha agrupa mês civil, base, papel e ID de instituição. O filtro opcional de endpoint restringe as linhas antes da soma. Os filtros de cliente e servidor podem restringir o par. Os campos `contrapartes` e `dias_observados` contam IDs e datas distintos dentro do grupo. Não some essas contagens entre grupos.

Os dois relatórios são projeções alternativas das mesmas chamadas. Somá-los duplicaria o volume. Cada um inclui o total bruto, sucessos, falhas de servidor, erros de cliente, válidas e linhas lidas. O subtotal de pares pode ficar abaixo do volume institucional. A chamada sem contraparte conhecida não pode ser alocada a um banco. Não há abertura por método ou código HTTP no arquivo por par.

### Conferência com a rede

`catalog call-balance` aceita apenas `start`, `end` e `base`. O LEIA-ME traz o total de rede sem instituição selecionada. Em Segurança, a referência corresponde à rede em Dados Totais. A análise lê o quadro mensal identificado dentro do ZIP oficial conferido, sem usar os controles externos na produção.

1. Somar sucessos e erros da classe servidor das linhas com par. Manter os erros de cliente no volume bruto.
2. Comparar a soma com o total do arquivo declarado no LEIA-ME ativo.
3. Conferir se rede menos arquivo corresponde à diferença declarada. Só publicar `sem_par` quando ambas as verificações fecham em uma edição integral encerrada.

| Estado | Interpretação |
| --- | --- |
| `confere` | As duas igualdades foram verificadas. A diferença pode ser zero. |
| `diverge` | A contagem ou a subtração não confere. Verificar a edição antes de interpretar. |
| `sem_referencia` | O quadro está ausente, não foi reconhecido ou falta recarregar o banco antigo. |
| `sem_registro` | O quadro declara a base, mas não há linhas dela na partição. |
| `mes_incompleto` | A data declarada ainda não fecha o mês civil. |
| `recorte_parcial` | O perfil de demonstração não representa todos os pares. |

Nos cinco últimos estados, `sem_par` é nulo. Os campos declarados, quando presentes, continuam disponíveis para diagnóstico. A diferença pertence ao agregado de rede. Ela não identifica volume financeiro, falha operacional, cliente ou instituição.

### Chamadas institucionais

A [metodologia de pagamentos](https://dados.openfinancebrasil.org.br/portal-de-dados/iniciacao-de-pagamentos/chamadas-de-apis/sucesso-e-falha) classifica 2xx e 422 como sucesso, 5xx e 408 como falha. Os demais códigos ficam fora do denominador de válidas. Percentuais exigem denominador positivo e devem ser recalculados sobre as somas. O total bruto inclui os demais códigos. A [visão de Segurança](https://dados.openfinancebrasil.org.br/portal-de-dados/seguranca/chamadas-de-apis/evolucao) descreve os papéis de quem fez e de quem atendeu a chamada. A comparação futura deve alinhar dia, base, papel, instituição e rota, agregando método e código antes de confrontar a fonte por par.

A versão indexada dessa visão apontava para o [ZIP mensal de novembro](https://dados.openfinancebrasil.org.br/arquivos/2026-11_chamadas-de-apis.zip). HEAD e GET retornaram 404. O dicionário da edição integral e as linhas permanecem indisponíveis. Uma descrição de tela não confirma cabeçalho, ordem, domínios ou nulabilidade do ZIP.

## Consentimentos

A metodologia de [ativos por receptor](https://dados.openfinancebrasil.org.br/portal-de-dados/dados-do-cliente/consentimentos-ativos/receptor) e [por transmissor](https://dados.openfinancebrasil.org.br/portal-de-dados/dados-do-cliente/consentimentos-ativos/transmissor) usa a fotografia da última sexta-feira da janela mensal, iniciada no sábado anterior à primeira sexta. Durante o período incompleto, a referência é a última apuração disponível. A cobertura mostra a janela esperada e indica se a data declarada ainda não atingiu o fechamento. Sem data, o estado de fechamento é desconhecido. Não se presume que houve envio em todos os dias.

- Estoque ativo é medido em consentimentos. Usar o último reporte aplicável na data. Uma variação líquida de estoque não mede novas autorizações.
- [Clientes distintos](https://dados.openfinancebrasil.org.br/portal-de-dados/dados-do-cliente/consentimentos-unicos/receptor) são medidos em clientes por instituição e papel. O portal identifica `unicos_pf` e `unicos_pj`. Quando ambos estão presentes, a soma representa essa instituição. A falta de um componente deixa o total desconhecido. Não somar clientes entre instituições ou entre papéis.
- Para valores distintos, a metodologia usa o último envio do dia que informou cada componente. Não transportar valores de um dia anterior nem converter ausência em zero. A ordem dos reportes e a eventual consolidação prévia dependem do dicionário da edição.

## Fontes históricas e retomada

O [índice histórico de dados](https://dados.openfinancebrasil.org.br/conjuntos-de-dados) e as páginas legadas consultadas de [chamadas de clientes](https://dados.openfinancebrasil.org.br/conjuntos-de-dados/chamadas-por-apis-dados-do-cliente?page=5), [serviços](https://dados.openfinancebrasil.org.br/conjuntos-de-dados/chamadas-por-apis-servicos?page=2), [dados abertos](https://dados.openfinancebrasil.org.br/conjuntos-de-dados/chamadas-por-apis-dados-abertos?page=4), [ativos](https://dados.openfinancebrasil.org.br/conjuntos-de-dados/consentimentos-ativos?page=2) e [únicos](https://dados.openfinancebrasil.org.br/conjuntos-de-dados/consentimentos-unicos?page=5) retornaram 404 na consulta direta. Há referências indexadas a consolidados anteriores. O [arquivo histórico técnico](https://openfinancebrasil.atlassian.net/wiki/spaces/OF/pages/1216872461) documenta versões de reporte. Ele não fornece uma série de observações comparável. Não foi localizada API pública documentada com os dois históricos mensais completos.

Repita a prévia e a sincronização conforme o [guia](coleta.md). Quando uma edição estiver disponível, o coletor preserva o ZIP por hash e registra a versão, as datas disponíveis e o hash do dicionário. Antes da publicação analítica, conferir a seção 4, tipos, unidades, chaves, cobertura e alterações de metodologia. Validar com controles independentes e testar revisões. Para fontes legadas, exigir equivalência de janela, população, lado reportante, tratamento de ausências e códigos. Uma série incompatível deve ficar separada. Não habilitar a análise institucional enquanto faltarem essas conferências.
