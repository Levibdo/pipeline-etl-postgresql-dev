#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

# A execução não lê o .env do desenvolvimento e nunca reutiliza um volume.
project="sales-test-$(python3 -c 'import secrets; print(secrets.token_hex(8))')"
export POSTGRES_DB=sales_test POSTGRES_USER=sales_test_owner
POSTGRES_PASSWORD=$(python3 -c 'import secrets; print(secrets.token_hex(32))')
export POSTGRES_PASSWORD
compose=(docker compose --env-file /dev/null -f compose.yaml -p "$project")
image=sales-etl:test
build_args=()
if [[ -n "${CA_BUNDLE:-}" ]]; then
    build_args+=(--secret "id=ca_bundle,src=$CA_BUNDLE")
fi
docker build "${build_args[@]}" --target test -t "$image" .
echo "Projeto de teste: $project"
trap '"${compose[@]}" stop db' EXIT
"${compose[@]}" up -d --wait --wait-timeout 90 db
"${compose[@]}" ps
docker run --rm --network "${project}_default" \
    -e SALES_TEST_DB=sales_test -e POSTGRES_USER -e POSTGRES_DB -e POSTGRES_PASSWORD "$image"

# Banco auxiliar para os testes de schema e persistência do marcador.
psql_test() {
    "${compose[@]}" exec -T db psql -X -v ON_ERROR_STOP=1 -At \
        -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$1"
}
# Exercita o serviço de produção em cópia vazia do schema de teste.
psql_test "CREATE DATABASE sales_cli TEMPLATE sales_test"
export ETL_UID="$(id -u)" ETL_GID="$(id -g)"
export ETL_INPUT="$PWD/examples/sales.csv" ETL_OUTPUT="$PWD/output/$project"
mkdir -p "$ETL_OUTPUT"
docker build "${build_args[@]}" -t "$project-etl" .
check_isolation() {
    local container
    container=$("${compose[@]}" ps -q db)
    [[ -n "$container" && -z "$(docker port "$container")" ]]
    [[ "$(docker network inspect --format '{{.Internal}}' "${project}_default")" == true ]]
    [[ "$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/var/lib/postgresql/data"}}{{.Name}}{{end}}{{end}}' "$container")" == "${project}_pgdata" ]]
}
check_isolation
"${compose[@]}" run --rm --no-deps -T --entrypoint python etl - <<'PY'
import os
from pathlib import Path

assert os.geteuid() != 0
status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines())
assert int(status["CapEff"], 16) == 0 and int(status["NoNewPrivs"]) == 1
assert os.statvfs("/input/sales.csv").f_flag & os.ST_RDONLY
assert os.access("/output", os.W_OK)
print("ETL sem privilégios, entrada somente leitura e saída gravável.")
PY

sample_state() {
    "${compose[@]}" exec -T db psql -X -v ON_ERROR_STOP=1 -At \
        -U "$POSTGRES_USER" -d sales_cli < sql/002_verify_sales.sql
}
expected=$(cat <<'ROWS'
5|11|55.29
0001|2024-02-29|0010|2|12.50
0002|2024-03-01|PR-02|1|0.00
0003|2024-03-01|PR-03|3|0.10
0005|2024-03-02|PR-05|4|2.50
0013|2024-03-05|PR-13|1|19.99
ROWS
)
before=$(sha256sum "$ETL_INPUT")
for attempt in 1 2; do
    "${compose[@]}" run --rm --no-deps -T -e POSTGRES_DB=sales_cli etl 2>&1 |
        python3 tests/verify_sample.py "$attempt"
    [[ "$(sha256sum "$ETL_INPUT")" == "$before" ]]
    [[ "$(sample_state)" == "$expected" ]]
    echo "Execução $attempt confirmada: 5 vendas, 11 unidades, 55.29."
done

psql_test "INSERT INTO public.sales VALUES ('0099', '2024-02-29', '0010', 2, 12.50)"
"${compose[@]}" up -d --force-recreate --wait --wait-timeout 90 db
check_isolation
[[ "$(sample_state)" == "$expected" ]]
echo "Cinco vendas e totais preservados após recriar o contêiner."
saved=$(psql_test "SELECT * FROM public.sales")
[[ "$saved" == '0099|2024-02-29|0010|2|12.50' ]]
echo "Persistência confirmada no volume ${project}_pgdata."
