# Pipeline ETL de vendas · material para portfólio

[Como reproduzir a demonstração](../README.md) · [Contrato](requirements.md) · [Limitações](limitations.md)

## Resumo profissional

Projeto de estudo em Engenharia de Dados sobre a confiabilidade de uma
carga de vendas. O pipeline lê um CSV fictício, valida campos, diferencia
repetições de conflitos e grava vendas no PostgreSQL. A demonstração permite
rastrear o destino de cada registro e conferir o resultado com SQL.

A pergunta central é o que acontece se o mesmo arquivo chegar duas vezes.
As duas execuções mantêm cinco vendas, 11 unidades e valor total de 55,29.
Cada tentativa produz seu próprio resumo e os motivos de rejeição.

## Versão curta para currículo

**Pipeline ETL de vendas | Projeto de portfólio**
Python, Pandas, PostgreSQL, Docker Compose e GitHub Actions. Definição de
requisitos e validação de carga idempotente com dados fictícios, controle
de duplicidades, rollback e relatórios por execução. Desenvolvimento
assistido pelo Codex. Suíte de 159 testes aprovada na nuvem e no Linux Mint.

## Texto para LinkedIn

> O que acontece com o faturamento se o mesmo arquivo de vendas for processado duas vezes?
>
> Explorei essa pergunta em um projeto de estudo com Python, Pandas e PostgreSQL. Na amostra fictícia, a venda 0001 aparece duas vezes com os mesmos dados. Já a 0004 aparece com quantidades diferentes. A primeira situação permite separar uma cópia. Na segunda, escolher qualquer versão mudaria o total sem justificativa.
>
> Dos 16 registros, 5 foram aprovados, 9 rejeitados e 2 classificados como cópias excedentes. Na reexecução, as cinco vendas permaneceram inalteradas. A consulta SQL confirmou 11 unidades e total de 55,29, inclusive após recriar o contêiner.
>
> Defini os critérios de aceite e validei o fluxo no Linux Mint 22.2. O desenvolvimento contou com assistência do Codex para implementação, testes e documentação. A suíte passou nos 159 testes.
>
> Um ponto importante para mim foi separar dois resultados possíveis. O banco pode confirmar a carga e o relatório falhar depois. Nesse caso, a recuperação precisa preservar a venda e permitir uma nova tentativa.
>
> #EngenhariaDeDados #Python #PostgreSQL #ETL

## Competências demonstradas pelo projeto

| Competência | Evidência para apresentar |
|---|---|
| Modelagem relacional | [Chave primária, CHECK e tipos SQL](../sql/001_sales.sql) |
| Qualidade de dados | [Conversão estrita, classificação e rastreabilidade](../src/transformation.py) |
| Engenharia de software | [CLI e separação das etapas](../src/orchestration.py) |
| Transações | [Reconciliação parametrizada e tratamento de falhas](../src/loading.py) |
| Análise com SQL | [Comparação de contagens, unidades e valor](../sql/002_verify_sales.sql) |
| Reprodutibilidade | [Compose](../compose.yaml), [teste integrado](../tests/integration.sh) e [CI](../.github/workflows/tests.yml) |

## Roteiro de demonstração em dois minutos

Antes da entrevista, execute `bash tests/integration.sh`. Deixe abertos a
[amostra](../examples/sales.csv), os dois resumos, um CSV de rejeições e
a consulta de conferência. Evite exibir variáveis de ambiente ou credenciais.

**0:00–0:25 · Problema.** Mostre os registros 1 e 3. Ambos representam a
mesma venda de duas unidades a 12,50. Somá-los acrescentaria 25,00 ao
total. Compare com a chave 0004, que tem quantidades incompatíveis.

**0:25–0:50 · Caminho do dado.** Use o diagrama do README. A extração
mantém o texto original. A transformação valida e agrupa as chaves.
A carga consulta o destino antes de inserir. Mostre o produto 0010 para
explicar por que a leitura preserva zeros.

**0:50–1:15 · Qualidade.** Abra o relatório de rejeições. Os registros 5
e 6 têm `batch_conflict`. O registro 15 tem preço com três casas. Explique
por que as cópias 3 e 8 entram somente no resumo.

**1:15–1:40 · Prova de reexecução.** Compare os UUIDs e os campos `inserted`
e `unchanged`. A primeira execução inseriu cinco vendas. A segunda encontrou
as mesmas cinco. A consulta confirmou 11 unidades e 55,29 após a recriação.

**1:40–2:00 · Falhas e autoria.** Explique a diferença entre rollback
antes do commit e erro de relatório depois dele. Cite o limite de memória,
a premissa de um escritor e como o Codex participou. Indique quais resultados
você conferiu pessoalmente.

## Dez perguntas técnicas de entrevista

### 1. Por que ler o CSV como texto antes de criar o DataFrame?

Uma inferência numérica poderia converter `0010` em `10`. A
[extração](../src/extraction.py) usa `csv.reader` em modo estrito, confere
a estrutura e cria colunas textuais. O índice conta registros lógicos.
Uma quebra de linha dentro de aspas não desloca os números das rejeições.

### 2. Por que validar o preço antes do PostgreSQL?

O banco pode converter `1.005` para `1.01` antes de aplicar um CHECK.
A [transformação](../src/transformation.py) valida a representação textual
e cria um `Decimal` sem passar por ponto flutuante. O [teste de escala](../tests/test_schema.py)
demonstra a conversão no PostgreSQL.

### 3. Quando uma repetição vira conflito?

Depois da validação dos campos, a [classificação](../src/transformation.py)
compara valores tipados por chave. Se três versões têm quantidades 1, 1 e 2,
as três são rejeitadas. Classificar a segunda imediatamente como duplicada
perderia a informação de que o grupo inteiro diverge.

### 4. Como evitar sobrescrever uma venda já gravada?

A [carga](../src/loading.py) consulta as chaves por parâmetro e compara
cada venda com a existente. Se a chave coincidir e o conteúdo divergir,
o candidato recebe `target_conflict`. A linha original fica intacta. O
[teste misto](../tests/test_integrated.py) verifica também a cópia excedente.

### 5. O que exatamente é idempotente?

O estado comercial da tabela. Repetir a amostra não aumenta a quantidade
de vendas nem o total monetário. Os [relatórios](../src/orchestration.py)
registram tentativas diferentes, com UUIDs próprios e contagens de inserções
diferentes. Isso permite auditar cada execução.

### 6. Como provar que o rollback desfez uma inserção anterior?

O [teste de carga](../tests/test_loading.py) usa uma sequência auxiliar
e um CHECK que falha na segunda tentativa. A sequência avança mesmo com
rollback. Outra conexão confirma que apenas a venda anterior ao lote
permaneceu. O teste então reexecuta o lote.

### 7. O que fazer se a conexão cair durante o commit?

O cliente pode ter perdido a resposta após o servidor confirmar a transação.
A [camada de carga](../src/loading.py) sinaliza confirmação incerta. A CLI
retorna 3 e orienta conferir as chaves. Uma nova tentativa informa o estado
atual sem atribuir inserções à tentativa anterior.

### 8. Como tratar uma falha de escrita do resumo?

A [orquestração](../src/orchestration.py) prepara os dois arquivos em uma
pasta temporária e publica o conjunto por renomeação. Se a escrita falhar,
o commit continua válido. O código 1 orienta corrigir a saída e reexecutar.
O [teste da CLI](../tests/test_orchestration.py) simula esse erro.

### 9. Por que contar registros rejeitados e motivos separadamente?

Uma venda pode ter data inválida e produto ausente. Ela ocupa duas linhas
no relatório e conta uma vez no indicador. O [resultado da carga](../src/loading.py)
conta origens distintas. Assim, 16 lidos se reconciliam com 5 aprovados,
9 rejeitados e 2 duplicados.

### 10. Como adaptar a solução para arquivos maiores ou cargas concorrentes?

Hoje a [transformação](../src/transformation.py) compara o lote inteiro em
memória e a carga pressupõe um escritor. Uma possibilidade seria carregar
partes em uma tabela intermediária, mantendo origem e identificador de lote,
e agrupar por chave antes da gravação final. Seria preciso testar concorrência
e definir como resolver colisões. Essa evolução ainda não foi implementada.

## Participação do mantenedor e uso de IA

O mantenedor definiu o problema, as restrições e os critérios de aceite,
organizou o trabalho por issues e registrou a validação no Linux Mint.
O ChatGPT e o Codex auxiliaram na discussão técnica, escrita de código,
testes, revisão e documentação. O Codex executou verificações na nuvem
e preparou os pull requests.

Este é um projeto de estudo com dados fictícios. Os testes medem o
comportamento do software. O mantenedor deve avaliar pessoalmente o que
consegue explicar e reproduzir, ajustar os textos à própria experiência e
aprovar qualquer divulgação.
