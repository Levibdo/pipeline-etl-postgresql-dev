FROM python:3.12-slim AS base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt .
RUN --mount=type=secret,id=ca_bundle,target=/etc/ssl/certs/ca-certificates.crt \
    python -m pip install --no-cache-dir -r requirements.txt && python -m pip check
COPY --chown=10001:10001 src/ ./src/

FROM base AS test
COPY requirements-dev.txt .
RUN --mount=type=secret,id=ca_bundle,target=/etc/ssl/certs/ca-certificates.crt \
    python -m pip install --no-cache-dir -r requirements-dev.txt && python -m pip check
COPY --chown=10001:10001 tests/ ./tests/
COPY --chown=10001:10001 sql/ ./sql/
COPY --chown=10001:10001 examples/sales.csv ./examples/sales.csv
USER 10001:10001
CMD ["python", "-m", "pytest", "-p", "no:cacheprovider", "-q"]

FROM base AS runtime
RUN chmod 0755 /app/src && chmod 0644 /app/src/*.py
USER 10001:10001
ENTRYPOINT ["python", "-m", "src.orchestration"]
CMD ["--help"]
