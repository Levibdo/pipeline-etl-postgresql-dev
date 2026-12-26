# Contrato do MVP · Pipeline ETL de vendas

A [amostra fictícia](../examples/sales.csv) e este contrato constituem a entrega da issue #1. Os comportamentos abaixo são requisitos para a implementação futura.

## Problema, objetivo e público

Somar vendas diretamente de arquivos recebidos pode inflar o faturamento quando uma linha se repete. Duas quantidades para o mesmo identificador deixam o valor correto indeterminado. Uma carga parcial ainda pode tornar a reconciliação impossível.

O objetivo é transformar um CSV local em uma tabela PostgreSQL de vendas válidas e rastreáveis, preservar a origem e permitir reprocessamento seguro. Analistas de BI e equipes comerciais consultam os dados aprovados. Engenharia de dados e suporte usam o resumo e os motivos de rejeição para investigar a entrada.

**Granularidade.** Cada registro representa uma venda de um item de produto, que pode incluir várias unidades. Cada item tem seu próprio `sale_id` global. Uma venda com produtos diferentes precisa de identificadores distintos na origem. A chave não é composta com o produto ou a data.

## Requisitos funcionais e fluxo

| ID | Etapa | Comportamento observável |
|---|---|---|
| RF01 | Extração | Receber o caminho de um CSV por execução, verificar estrutura e numerar registros lógicos a partir de 1 após o cabeçalho. Preservar os bytes do arquivo. |
| RF02 | Transformação | Ler como texto com Pandas, sem inferência de tipos ou marcadores automáticos de nulos. Aplicar a normalização e validar os cinco campos. |
| RF03 | Classificação | Separar rejeições de campo, conflitos e cópias excedentes. Produzir no máximo um candidato por chave. |
| RF04 | Reconciliação | Comparar cada candidato com o destino por chave e conteúdo. Proteger as vendas já gravadas. |
| RF05 | Carga | Inserir apenas vendas novas e aprovadas em uma transação SQL por lote. |
| RF06 | Prestação de contas | Emitir resumo, rejeições e código de saída. Permitir conciliar cada registro de entrada com um único resultado. |

## Contrato de entrada e dicionário

CSV UTF-8 com BOM opcional, vírgula entre campos, aspas duplas para delimitar texto e aspas duplicadas para escapar aspas internas. Aceitar LF e CRLF. Exigir exatamente este cabeçalho, nesta ordem, sem colunas adicionais.

```csv
sale_id,sale_date,product_code,quantity,unit_price
```

Arquivo ausente, ilegível, sem cabeçalho, codificação inválida, aspas malformadas ou contagem de campos diferente de cinco interrompem o lote antes da carga. Uma linha em branco no corpo é erro estrutural. A quebra final de linha não cria um registro. Um cabeçalho válido sozinho representa lote vazio. Um campo vazio entre delimitadores é erro de registro.

Todos os campos da tabela `sales` são obrigatórios (`NOT NULL`). Remover apenas espaços ASCII e tabulações das extremidades de cada campo. Após isso, ausência ou texto vazio gera `missing_field` sem outro erro de tipo no mesmo campo. Preservar caixa, zeros iniciais e espaços internos dos códigos. Por exemplo, `0010` e `10` são códigos diferentes, e `NA` é texto literal.

| Campo | Tipo no PostgreSQL 16 | Regra após normalização | Motivo se inválido |
|---|---|---|---|
| `sale_id` | `TEXT PRIMARY KEY` | Identificador textual não vazio, sensível à caixa | `missing_field` |
| `sale_date` | `DATE` | Data real do calendário em AAAA-MM-DD, anos 0001 a 9999, sem hora | `invalid_date` |
| `product_code` | `TEXT` | Código textual não vazio, sem conversão numérica | `missing_field` |
| `quantity` | `INTEGER` | Somente dígitos ASCII, valor entre 1 e 2147483647 inclusive | `invalid_quantity` |
| `unit_price` | `NUMERIC(12,2)` | Dígitos ASCII com ponto opcional seguido de uma ou duas casas. De 0 a 9999999999.99 inclusive | `invalid_price` |

Usar `Decimal` diretamente sobre o texto do preço. Não usar ponto flutuante, arredondamento implícito, notação científica, agrupamento de milhares nem conversão de moeda. Rejeitar escala excessiva antes do SQL, inclusive `1.005`. Padronizar `2.5` para `2.50` sem perda. O banco deve reforçar a chave, a obrigatoriedade, os textos preenchidos e os limites numéricos com restrições. A amostra pressupõe uma única moeda e não inclui impostos ou descontos.

## Duplicidades, conflitos e carga

Aplicar as decisões nesta ordem. Igualdade significa igualdade dos cinco valores normalizados e tipados.

1. **Validar campos.** Rejeitar cada registro inválido com todos os motivos aplicáveis. Uma linha inválida não participa da comparação por chave e não invalida outra linha válida.
2. **Comparar dentro do lote.** Se uma chave tiver conteúdos diferentes entre as linhas válidas, rejeitar todas as linhas dessa chave por `batch_conflict`, inclusive eventuais repetições. Nenhuma versão vence por ordem de chegada.
3. **Separar cópias idênticas.** Se todos os conteúdos de uma chave forem iguais, aprovar o primeiro registro lógico como candidato e classificar os demais como duplicados excedentes. Uma chave isolada também gera um candidato.
4. **Comparar com o destino.** Uma chave ausente gera inserção. Se o conteúdo for igual, contar o candidato como aprovado já existente, sem escrita. Se for diferente, rejeitar o candidato por `target_conflict`, sem sobrescrever a venda. As cópias já separadas continuam duplicadas.

Exemplos de conflito: três linhas válidas com a mesma chave e quantidades 1, 1 e 2 geram três rejeições e zero duplicados. Se o destino já contém `0001` com quantidade 2, uma nova linha isolada com essa chave e quantidade 3 gera uma rejeição e preserva a quantidade 2.

### Transação e idempotência

A comparação com o destino e todas as inserções do lote pertencem à mesma transação. Usar SQL parametrizado. Confirmar uma única vez depois de todas as inserções. Rejeições de qualidade são resultados previstos e permitem carregar as demais chaves. Erro técnico antes da confirmação exige rollback integral e status de falha. Se houver perda de conexão durante a confirmação e o estado for incerto, registrar a incerteza e reconciliar por chave antes de afirmar contagens gravadas.

O MVP admite um único processo de carga por vez. A chave primária protege contra inserção repetida. Conflito inesperado durante a escrita é erro transacional. Reexecutar o mesmo lote após sucesso deve manter todo o conteúdo da tabela, sem duplicar, apagar ou atualizar vendas. A idempotência aplica-se aos dados comerciais. Cada tentativa possui identificação própria.

## Saídas e indicadores

Para cada execução concluída, gerar localmente `output/<run_id>/summary.json` e `output/<run_id>/rejected.csv`, com identificador exclusivo por tentativa. O CSV UTF-8 contém `record_number,field,reason`, uma linha por motivo. Usar o nome do campo ou `sale_id` para conflito. Ordenar por registro e ordem do cabeçalho. Sem rejeições, gravar apenas o cabeçalho. A localização no arquivo permite corrigir a origem sem copiar valores para o relatório. Duplicados excedentes entram apenas no resumo.

| Indicador no resumo | Definição |
|---|---|
| `read` | Registros lógicos lidos, sem cabeçalho |
| `approved` | Candidatos inseridos ou confirmados como idênticos no destino |
| `rejected` | Registros distintos rejeitados por campo ou conflito |
| `duplicates` | Cópias excedentes no arquivo, excluídas as chaves em conflito interno |
| `inserted` | Novas linhas confirmadas no banco |
| `unchanged` | Candidatos já existentes com conteúdo igual |

Em toda execução concluída, exigir `read = approved + rejected + duplicates` e `approved = inserted + unchanged`. Contar uma linha com dois erros uma vez em `rejected` e duas vezes no relatório de motivos.

Registrar em português no terminal o identificador, etapa, horário UTC, duração, status e contagens conhecidas. O resumo inclui identificador, status, código e os seis indicadores. Não registrar linhas completas, credenciais ou strings de conexão. Publicar saídas definitivas de sucesso somente após confirmação do banco. O sistema de arquivos não participa da transação SQL. Se a gravação das saídas falhar após o commit, informar a carga confirmada e permitir nova execução para recompor relatórios.

| Código de saída | Resultado |
|---|---|
| 0 | Execução concluída, inclusive com rejeições de negócio, duplicados ou lote vazio. Distinguir esses casos no resumo. |
| 1 | Falha interna ou de geração das saídas |
| 2 | Configuração inválida ou erro de entrada estrutural, sem carga |
| 3 | Falha de conexão, execução SQL ou confirmação |

Em falha técnica, emitir diagnóstico da etapa, sem declarar sucesso ou inventar indicadores desconhecidos. Logs e saídas devem ficar fora do Git.

## Requisitos não funcionais e limites

- **RNF01 — Ambiente.** Linux Mint 22.2, Python 3.12 em `.venv` ou contêiner, Pandas e SQL versionado. Declarar versões das dependências diretas. Separar extração, transformação, carga, configuração e orquestração. Manter testes em `tests/`.
- **RNF02 — Isolamento.** PostgreSQL 16 somente em serviço dedicado `db` do Docker Compose, com banco, volume e rede próprios. Usar `db:5432` dentro da rede. Para o cliente Python na máquina local, permitir apenas porta livre de loopback diferente de 5432, por exemplo `127.0.0.1:5433`. Nunca acessar PostgreSQL do host. Testes de integração precisam de projeto Compose, banco e volume exclusivos.
- **RNF03 — Operação futura.** Quando existir o Compose, iniciar com `docker compose up -d db`, verificar prontidão com `docker compose ps` e encerrar com `docker compose stop db`. Aguardar o serviço saudável antes da carga. Reiniciar sem remover o volume e conferir a persistência. Nenhum desses serviços é criado nesta entrega.
- **RNF04 — Segurança e rastreabilidade.** Configuração via ambiente, `.env` ignorado, exemplos apenas com placeholders. Usar dados sintéticos, processamento local e mensagens sem conteúdo sensível. Não alterar o arquivo original.
- **Limites do MVP.** Um CSV por execução, processamento em memória e carga manual. Fora do escopo estão Excel, APIs, agendamento, cargas concorrentes, atualização automática de conflitos, devoluções, múltiplas moedas, painéis e serviços externos.

## Resultados esperados para a amostra

Numeração a partir de 1 após o cabeçalho de [sales.csv](../examples/sales.csv). Na primeira execução, a tabela de teste está vazia.

| Registros | Resultado | Explicação |
|---|---|---|
| 1, 2, 4, 7, 16 | 5 aprovados | Chaves `0001`, `0002`, `0003`, `0005` e `0013`. Data bissexta e preço zero são válidos. |
| 3, 8 | 2 duplicados | Cópia exata de 1 e cópia de 7 após remover espaços de `PR-05` e comparar os preços decimais |
| 5, 6 | 2 rejeitados | `batch_conflict` em `sale_id` para `0004` com quantidades 1 e 2 |
| 9, 10 | 2 rejeitados | `missing_field` em `sale_id` e `product_code`, respectivamente |
| 11 | 1 rejeitado | `invalid_date` em `sale_date` para 2023-02-29 |
| 12, 13 | 2 rejeitados | `invalid_quantity` para -2 e 0 |
| 14, 15 | 2 rejeitados | `invalid_price` para -0.01 e 1.005 |

| Cenário concluído | Lidos | Aprovados | Rejeitados | Duplicados | Inseridos | Inalterados | Linhas finais |
|---|---:|---:|---:|---:|---:|---:|---:|
| Primeira carga | 16 | 5 | 9 | 2 | 5 | 0 | 5 |
| Reexecução imediata | 16 | 5 | 9 | 2 | 0 | 5 | 5 |

## Critérios mensuráveis para a implementação futura

1. Nas duas execuções, obter código 0, os totais acima e nove linhas de motivos além do cabeçalho. A soma de quantidades no destino deve ser 11 e a soma de `quantity × unit_price` deve ser 55.29 em ambas. Preservar `0010` no produto do primeiro registro e os bytes da origem.
2. Com a tabela vazia, aceitar arquivo só com cabeçalho com seis contagens zero. Arquivo de zero bytes ou cabeçalho incorreto deve retornar 2 sem gravar vendas.
3. Aceitar quantidade 1 e preço 0.00. Rejeitar uma linha com quantidade 0 e preço negativo com dois motivos e uma única rejeição. Para lote totalmente inválido, inserir zero linhas.
4. Com uma venda existente divergente, reproduzir o exemplo de `target_conflict` e verificar que nenhum campo dela mudou.
5. Em banco de teste isolado, provocar falha SQL após a primeira inserção e antes do commit. Exigir código 3 e estado final igual ao inicial. Corrigir a causa e reexecutar sem duplicações.
6. Conferir conexão exclusiva ao serviço dedicado, persistência após parada e reinício, ausência de segredos nos logs e saídas separadas por tentativa. A conclusão operacional depende de testes futuros e da validação do mantenedor.
