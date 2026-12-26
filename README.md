# Pipeline ETL de vendas com PostgreSQL

Como reprocessar um CSV sem contar a mesma venda duas vezes? Este projeto de
portfólio transforma vendas fictícias em uma tabela consultável, explica
cada rejeição e preserva o que já foi gravado.

Na [amostra de 16 registros](examples/sales.csv), a venda `0001` aparece
duas vezes. Somar as duas linhas inflaria o valor em 25,00. Já a venda
`0004` aparece com duas quantidades diferentes. O pipeline separa a cópia
de `0001` e rejeita as duas versões de `0004`. Assim, quem analisa o
faturamento pode conferir os totais e quem corrige o arquivo sabe onde agir.

**Resultado da demonstração** — 5 vendas, 11 unidades e valor total de
**55,29**. A segunda execução insere zero vendas. Os mesmos cinco registros
permanecem após recriar o contêiner do banco.

[Contrato de dados](docs/requirements.md) · [Limitações](docs/limitations.md) · [Apresentação e entrevistas](docs/portfolio.md) · [Licença MIT](LICENSE)

## Reprodução rápida em ambiente isolado

No Linux Mint 22.2, use Bash, Git, Python 3.12 como `python3`, Docker com
BuildKit e Compose v2 com suporte a `up --wait`. Execute como usuário comum
com acesso ao Docker. O primeiro build precisa acessar os registros de
imagens e pacotes. Não é necessário instalar PostgreSQL ou pacotes Python
no host.

```bash
git clone https://github.com/Levibdo/pipeline-etl-postgresql-portfolio.git
cd pipeline-etl-postgresql-portfolio
python3 --version
docker version
docker compose version
bash tests/integration.sh
```

Se já tiver o repositório, comece na raiz.
O [script](tests/integration.sh) gera credenciais de teste, ignora o `.env`
habitual e cria projeto, rede interna e volume exclusivos. Ele executa pytest,
processa a amostra duas vezes em `sales_cli` e compara as cinco linhas com
o resultado esperado antes e depois de recriar o contêiner. Ao final, para o
banco e preserva o volume e os relatórios em `output/<projeto>/<run_id>/`.

### Resultados conferidos

| Execução | Lidos | Aprovados | Rejeitados | Duplicados | Inseridos | Inalterados |
|---|---:|---:|---:|---:|---:|---:|
| Tabela vazia | 16 | 5 | 9 | 2 | 5 | 0 |
| Mesmo arquivo | 16 | 5 | 9 | 2 | 0 | 5 |

Os registros 1, 2, 4, 7 e 16 foram aprovados. Os registros 3 e 8 são
cópias excedentes. Uma venda com dois campos inválidos conta como um
registro rejeitado e produz dois motivos. As contagens sempre satisfazem
`read = approved + rejected + duplicates` e `approved = inserted + unchanged`.

## Arquitetura

```mermaid
flowchart LR
    CSV["sales.csv · somente leitura"] --> E
    subgraph ETL["Serviço etl · Python 3.12"]
        E["Extração · Pandas"] --> T["Transformação · date e Decimal"]
        T --> L["Reconciliação e carga · Psycopg"]
        T -->|Motivos e duplicados| R["Resultado consolidado"]
        L -->|Commit confirmado| R
    end
    L <-->|SQL parametrizado| DB[("db · PostgreSQL 16")]
    DB --> V[("Volume pgdata")]
    R --> J["summary.json"]
    R --> C["rejected.csv"]
```

A [CLI](src/orchestration.py) coordena as três etapas e registra UUID,
horário UTC, etapa, duração acumulada, status e contagens conhecidas no
terminal. Os serviços se comunicam em `db:5432` pela rede interna do
[Compose](compose.yaml), sem publicar portas. O ETL roda sem privilégios
Linux e só precisa escrever no diretório de saída.

| Tecnologia | Uso |
|---|---|
| Python 3.12, `argparse` e `csv` | CLI e leitura estrita de registros lógicos |
| Pandas 3.1.2 | DataFrame textual com índice de origem |
| Psycopg 3.2.13 e PostgreSQL 16 | Parâmetros tipados, transações e integridade relacional |
| Docker e Compose | Imagens de execução e teste, rede e persistência |
| pytest 9.2.0 e GitHub Actions | Testes unitários e integração automatizada |

```text
src/
  extraction.py       leitura e numeração de origem
  transformation.py   validação e classificação do lote
  loading.py          comparação com o destino e transação
  config.py           conexão por variáveis de ambiente
  orchestration.py    CLI, logs e relatórios
sql/
  001_sales.sql       criação de public.sales
  002_verify_sales.sql totais e detalhes ordenados
examples/sales.csv    amostra fictícia
tests/                pytest e demonstração integrada
docs/                 contrato, limitações e portfólio
.github/workflows/    integração contínua
Dockerfile            imagens de teste e execução
compose.yaml          serviços db e etl
```

## Dicionário e regras de qualidade

Cada linha representa uma venda de um item, com uma ou mais unidades.
O CSV aceita UTF-8 com BOM opcional, vírgula, aspas duplas e LF ou CRLF.
O cabeçalho deve seguir exatamente esta ordem.

```csv
sale_id,sale_date,product_code,quantity,unit_price
```

| Campo | Tipo em [public.sales](sql/001_sales.sql) | Regra |
|---|---|---|
| `sale_id` | `TEXT PRIMARY KEY` | Identificador global textual, sensível à caixa |
| `sale_date` | `DATE` | Data real em AAAA-MM-DD, anos 0001 a 9999 |
| `product_code` | `TEXT` | Código textual, inclusive `0010` |
| `quantity` | `INTEGER` | Dígitos ASCII, de 1 a 2147483647 |
| `unit_price` | `NUMERIC(12,2)` | De 0 a 9999999999.99, ponto opcional com uma ou duas casas |

1. **Extrair.** A [leitura](src/extraction.py) preserva os bytes de origem,
   zeros iniciais e `NA` literal. O primeiro registro após o cabeçalho é 1.
   Um campo entre aspas pode ocupar várias linhas físicas.
2. **Validar.** A [transformação](src/transformation.py) remove apenas espaços
   ASCII e tabulações nas extremidades. Todos os campos são obrigatórios.
   Ausência gera `missing_field`. Datas, quantidades e preços inválidos geram
   `invalid_date`, `invalid_quantity` e `invalid_price`. O preço `1.005` é
   rejeitado antes que o banco possa arredondá-lo. `2.5` vira `2.50` com `Decimal`.
3. **Comparar no lote.** Só linhas válidas participam. Conteúdos tipados
   idênticos mantêm a primeira origem. Se houver divergência, todas as
   linhas válidas daquela chave recebem `batch_conflict`.
4. **Reconciliar no destino.** A [carga](src/loading.py) insere chaves novas,
   mantém vendas idênticas e rejeita divergências por `target_conflict`.
   Nenhuma venda existente é sobrescrita. Cópias já separadas continuam
   duplicadas. Esse comportamento torna a carga idempotente.

## Demonstração manual com Docker Compose

Esta alternativa grava no banco do projeto. Para reproduzir a primeira
carga sem reutilizar dados, abra um terminal na raiz e mantenha a mesma
sessão nos passos abaixo. O nome aleatório separa a demonstração dos
projetos anteriores. O exemplo gera a senha em memória, sem exibi-la.
Use somente a [amostra oficial](examples/sales.csv).

```bash
export COMPOSE_PROJECT_NAME="sales-demo-$(python3 -c 'import secrets; print(secrets.token_hex(8))')"
export POSTGRES_DB=sales_demo POSTGRES_USER=sales_owner
export POSTGRES_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export ETL_UID="$(id -u)" ETL_GID="$(id -g)"
export ETL_INPUT="$PWD/examples/sales.csv"
export ETL_OUTPUT="$PWD/output/$COMPOSE_PROJECT_NAME"
mkdir -p "$ETL_OUTPUT"
docker compose config -q
docker compose build etl
docker compose run --rm --no-deps etl --help
docker compose up -d --wait --wait-timeout 90 db
docker compose ps
```

O comando padrão usa a entrada montada somente para leitura. A segunda
chamada explicita os mesmos argumentos da CLI. Ambas devem retornar código 0.

```bash
docker compose run --rm etl
echo "$?"
docker compose run --rm etl /input/sales.csv --output /output
echo "$?"
cat "$ETL_OUTPUT"/*/summary.json
cat "$ETL_OUTPUT"/*/rejected.csv
```

Dentro da imagem, a sintaxe é `python -m src.orchestration CSV --output DIRETÓRIO`.
Credenciais entram pelo ambiente. Para um projeto persistente, guarde o nome
do projeto e as variáveis do banco em `.env` privado, conforme
[.env.example](.env.example). A inicialização ocorre apenas em volume vazio.
Gerar outra senha não altera a conta de um volume já inicializado.

### Conferência SQL e parada

A [consulta versionada](sql/002_verify_sales.sql) calcula o total e lista
as vendas por chave. Execute no mesmo terminal.

```bash
docker compose exec -T db sh -c 'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < sql/002_verify_sales.sql
docker compose stop db
unset POSTGRES_PASSWORD POSTGRES_DB POSTGRES_USER COMPOSE_PROJECT_NAME
unset ETL_UID ETL_GID ETL_INPUT ETL_OUTPUT
```

```sql
SELECT count(*) AS sales_count,
       coalesce(sum(quantity), 0) AS units,
       coalesce(sum(quantity * unit_price), 0.00) AS total
FROM public.sales;

SELECT sale_id, sale_date, product_code, quantity, unit_price
FROM public.sales
ORDER BY sale_id;
```

| Venda | Data | Produto | Unidades | Preço unitário |
|---|---|---|---:|---:|
| 0001 | 2024-02-29 | 0010 | 2 | 12,50 |
| 0002 | 2024-03-01 | PR-02 | 1 | 0,00 |
| 0003 | 2024-03-01 | PR-03 | 3 | 0,10 |
| 0005 | 2024-03-02 | PR-05 | 4 | 2,50 |
| 0013 | 2024-03-05 | PR-13 | 1 | 19,99 |

## Relatórios reais da amostra

**Primeira carga** · `summary.json`

```json
{
  "run_id": "e7660881055a4e1c98f653009e059153",
  "status": "concluída",
  "exit_code": 0,
  "read": 16,
  "approved": 5,
  "rejected": 9,
  "duplicates": 2,
  "inserted": 5,
  "unchanged": 0
}
```

**Reexecução** · `summary.json`

```json
{
  "run_id": "3ac29f75210548209a2c19c2630edb94",
  "status": "concluída",
  "exit_code": 0,
  "read": 16,
  "approved": 5,
  "rejected": 9,
  "duplicates": 2,
  "inserted": 0,
  "unchanged": 5
}
```

**Motivos de rejeição** · `rejected.csv` foi idêntico nas duas tentativas.

```csv
record_number,field,reason
5,sale_id,batch_conflict
6,sale_id,batch_conflict
9,sale_id,missing_field
10,product_code,missing_field
11,sale_date,invalid_date
12,quantity,invalid_quantity
13,quantity,invalid_quantity
14,unit_price,invalid_price
15,unit_price,invalid_price
```

Cada tentativa recebe outro UUID. A CLI publica o par de arquivos após
o commit, renomeando uma pasta temporária. Sem rejeições, o CSV contém
apenas o cabeçalho. Os relatórios não copiam valores brutos dos campos.

## Falhas e recuperação

| Código | O que aconteceu | Como agir |
|---|---|---|
| 0 | Execução concluída, inclusive se todos os registros forem rejeitados | Conferir o resumo e os motivos |
| 1 | Falha interna ou de relatório | Se a carga foi confirmada, corrigir espaço ou permissões e reexecutar |
| 2 | Argumentos, configuração ou estrutura inválidos | Conferir o CSV, o cabeçalho e o ambiente |
| 3 | Falha de conexão, SQL ou confirmação | Verificar o banco e reconciliar as chaves em caso de confirmação incerta |

Um CSV vazio é um erro estrutural. Um CSV só com cabeçalho conclui com
seis zeros. Erros de qualidade permitem carregar as demais chaves.

A comparação com o destino e as inserções pertencem a uma transação.
Uma falha SQL antes do commit provoca **rollback integral**. Já uma perda
da resposta do commit deixa o resultado incerto. A CLI evita declarar
inserções nessa situação. Disco e banco são independentes. Uma tentativa
posterior recompõe relatórios com as contagens da nova execução.

## Testes e integração contínua

| Ambiente | Evidência |
|---|---|
| Docker na nuvem | 159 testes aprovados, duas cargas e conferência das cinco vendas após recriação |
| Linux Mint 22.2 | 159 testes aprovados, duas cargas e persistência validadas pelo mantenedor |

O [GitHub Actions](.github/workflows/tests.yml) verifica PRs para `main` e
pushes nessa branch. Inclui build, CLI, integração com PostgreSQL 16 e
transformação sem rede. Consulte as [execuções da CI](https://github.com/Levibdo/pipeline-etl-postgresql-portfolio/actions/workflows/tests.yml).

O [teste de rollback](tests/test_loading.py) provoca uma violação real
de `CHECK` na segunda inserção. Os [testes da CLI](tests/test_orchestration.py)
simulam perda da resposta após commit real e falha de escrita do JSON.
O [teste integrado](tests/test_integrated.py) combina conflito com o destino,
duplicidade e vários erros por registro.

Se o ambiente de build exigir uma autoridade certificadora própria,
indique o pacote de certificados confiável ao script, mantendo a validação TLS.

```bash
CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt bash tests/integration.sh
```

## Limites e próximos passos possíveis

O MVP processa um CSV por vez em memória, admite um único escritor e usa
uma moeda sem impostos ou descontos. A conta inicial do PostgreSQL possui
privilégios administrativos no banco isolado. Volumes de teste permanecem
em disco. Veja as [limitações operacionais](docs/limitations.md).

Evoluções possíveis incluem separar a conta de carga da conta administrativa,
avaliar uma tabela intermediária para lotes grandes e medir o consumo de
memória. Qualquer particionamento precisaria comparar chaves entre partes
para preservar as regras de conflito.
