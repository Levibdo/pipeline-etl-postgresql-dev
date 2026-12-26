"""Banco isolado por cenário de carga ou orquestração."""

import os
from pathlib import Path
from uuid import uuid4

import pytest
from psycopg import sql

from src.config import connect_db


@pytest.fixture
def db(monkeypatch):
    if os.getenv("SALES_TEST_DB") != "sales_test":
        pytest.skip("Execute bash tests/integration.sh para testar a carga.")
    assert os.environ["POSTGRES_DB"] == "sales_test"
    assert os.environ["POSTGRES_USER"] == "sales_test_owner"
    name = "load_test_" + uuid4().hex
    with connect_db() as admin:
        admin.autocommit = True
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    monkeypatch.setenv("POSTGRES_DB", name)
    with connect_db() as observer:
        observer.autocommit = True
        observer.execute(Path("sql/001_sales.sql").read_text())
        yield observer
