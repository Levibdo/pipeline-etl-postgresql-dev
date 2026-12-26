# AGENTS.md

## Objetivo
Desenvolver o Pipeline ETL de dados comerciais como projeto de portfólio profissional de Engenharia de Dados. Trabalhar por entregas pequenas, verificáveis e compreensíveis. Antes de implementar, leia a issue correspondente e docs/requirements.md, quando existir.

## Ambiente e isolamento
- Linux Mint 22.2, Python 3.12, VS Code/Codex e Codex Cloud. Nunca usar sudo, apt, pip global, --break-system-packages ou alterar serviços/configurações do sistema operacional.
- Dependências Python somente em .venv local ou contêiner; declarar versões diretas reproduzíveis. Nenhuma dependência nova desnecessária.
- PostgreSQL 16 em serviço Docker Compose dedicado ao projeto, com volume e banco próprios. Não usar o PostgreSQL instalado no host nem dados/bancos preexistentes. Preferir comunicação pela rede interna do Compose; se precisar expor ao host, restringir a 127.0.0.1 e escolher porta livre distinta de 5432 (por exemplo, 5433).
- Usar variáveis de ambiente, .env ignorado, .env.example apenas com placeholders não secretos. Não versionar credenciais, tokens, dados privados, arquivos locais, logs ou .venv. Usar exclusivamente dados fictícios ou públicos autorizados; nenhum serviço pago ou API externa necessária.
- Documentar como subir/parar os serviços sem apagar volumes; nunca executar operações destrutivas sobre volumes ou bancos sem aprovação específica.

## Escopo e qualidade
- MVP: extrair arquivo CSV sintético de vendas, validar e padronizar campos, rejeitar ou registrar inconsistências com regras explícitas, carregar registros válidos em PostgreSQL com chaves, parâmetros SQL e transações; reexecutar sem duplicar dados.
- Definir contrato dos dados, comportamento de duplicidades, conflitos, erros, rejeições e reexecução na issue #1. Não criar funcionalidades fora da issue nem inferir dados ambíguos.
- Arquitetura modular: extraction, transformation, loading, configuração e orquestração separados; SQL versionado; testes em tests/. Código e nomes em inglês; mensagens, README e documentação em português.
- Preservar origem e precisão monetária (Decimal / NUMERIC); não interpolar dados em SQL; evitar explicitar valores sensíveis nos logs. Testes com casos válidos, inválidos, limítrofes, idempotência e rollback.
- Documentar decisões, limitações e evidências; não inventar resultados. Testes de integração devem usar banco/volume de teste isolado, nunca o banco habitual do mantenedor.

## Fluxo de trabalho
1. Somente uma issue por vez; confirmar dependências já concluídas antes de começar. Não iniciar outro projeto até a validação final deste.
2. Criar branch descritiva a partir da main atualizada; manter alterações no escopo.
3. Executar testes relevantes e registrar comandos, resultados e verificações não executadas.
4. Abrir PR para main vinculado à issue, sem merge, fechamento ou publicação pública por conta própria. Revisão, execução local e aprovação cabem ao mantenedor.
5. Explicar código e decisões técnicas com exemplos, distinguir execução em nuvem de validação no notebook. Não afirmar domínio individual do mantenedor sem avaliação.
