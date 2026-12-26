# Limitações e validação do pipeline de vendas

## Entrada e memória

Cada execução processa um CSV local. A extração acumula os registros e
constrói um DataFrame. A transformação mantém os grupos por chave e a carga
consulta as chaves candidatas em lote. O uso de memória cresce com a entrada.
O leitor respeita o limite de campo do módulo `csv`. Não há garantia de
capacidade para arquivos grandes. Dividir um lote pode mudar a classificação
de conflitos e duplicidades entre partes.

## Concorrência e transações

Execute uma carga por vez. A comparação e as inserções usam uma transação
por lote. A chave primária impede inserções repetidas, mas dois escritores
simultâneos podem causar erro e rollback. Uma divergência detectada na
reconciliação gera `target_conflict` e preserva a venda existente.

Uma falha SQL antes do commit reverte o lote. Se o cliente perder a resposta
do commit, o código 3 e a mensagem de confirmação incerta exigem conferência
das chaves com [a consulta de vendas](../sql/002_verify_sales.sql).
Uma reexecução identifica as vendas já presentes. Ela não reconstrói quantas
foram inseridas pela tentativa anterior.

## Relatórios e logs

O PostgreSQL e o disco não compartilham uma transação. A CLI publica o par
de relatórios após confirmação, renomeando a pasta temporária no mesmo
sistema de arquivos. Uma interrupção abrupta pode deixar uma pasta temporária.
Se a escrita falhar após o commit, a carga continua válida. Corrija espaço
ou permissões e reexecute para obter outro UUID e novas contagens.

Os logs vão ao terminal. O relatório de rejeições identifica origem, campo e
motivo. Uma linha com vários motivos conta uma vez em `rejected`. Conserve
o CSV original separadamente para investigação. Use `output/` ou um caminho
fora do repositório. A exclusão pelo Git não restringe o acesso local.

## Docker e persistência

O serviço ETL precisa de um UID sem privilégios com leitura do CSV e escrita
na pasta de saída. O teste verifica as permissões Linux do processo. A conta
inicial criada pela imagem PostgreSQL tem privilégios administrativos no
banco dedicado. O isolamento do contêiner não equivale a permissões SQL
mínimas. O projeto é destinado a demonstração local com dados fictícios.

A recriação do contêiner conserva as vendas quando reutiliza o mesmo volume.
O SQL inicial só roda em volume vazio. A persistência não substitui backup.
Cada execução de `bash tests/integration.sh` usa um projeto novo e deixa
volume, contêiner parado e relatórios de teste em disco. Monitore o espaço
com `docker system df`. O script não remove volumes nem publica portas.

## O que a validação cobre

- **Real em Docker** — leitura do CSV, classificação, carga, conflito com o
  destino, falha de CHECK e rollback, relatórios e segunda execução. A
  [integração](../tests/integration.sh) compara todas as colunas das cinco
  vendas e os totais de 11 unidades e 55,29 após cada execução e após
  recriar o contêiner. O marcador no banco auxiliar é verificado à parte.
- **Falhas simuladas** — os testes provocam perda da resposta após commit
  real e erro de escrita do JSON. Não reproduzem queda física de rede,
  esgotamento do disco ou perda de energia.
- **Validação do mantenedor** — executar no Linux Mint 22.2 com Docker
  Compose, Python 3.12 e usuário comum. Na raiz, rode
  `bash tests/integration.sh` e confira as duas pastas em
  `output/<projeto-de-teste>/`. A execução em nuvem não verifica as
  permissões, versões ou recursos do notebook.
