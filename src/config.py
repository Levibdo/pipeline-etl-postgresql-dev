"""Conexão exclusiva ao serviço interno do Compose."""

import os

import psycopg


class ConfigurationError(ValueError):
    """Configuração ausente ou incompatível com a rede do projeto."""


def connect_db() -> psycopg.Connection:
    keys = ("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD")
    for key in keys:
        if not os.getenv(key):
            raise ConfigurationError(f"Defina {key} no ambiente.")
    if os.getenv("PGHOSTADDR") or os.getenv("PGSERVICE"):
        raise ConfigurationError("Remova PGHOSTADDR e PGSERVICE para usar o serviço db.")
    return psycopg.connect(
        host="db", port=5432, connect_timeout=5,
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
    )
