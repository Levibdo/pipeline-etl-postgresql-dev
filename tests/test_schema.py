"""Testes exclusivos do PostgreSQL descartável criado por tests/integration.sh."""

import os
from datetime import date
from decimal import Decimal

import psycopg
import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("SALES_TEST_DB") != "sales_test",
    reason="Execute bash tests/integration.sh para usar o PostgreSQL de teste.",
)

INSERT = """
    INSERT INTO public.sales (sale_id, sale_date, product_code, quantity, unit_price)
    VALUES (%s, %s, %s, %s, %s)
"""
VALID = ("0001", date(2024, 2, 29), "0010", 1, Decimal("0.00"))


@pytest.fixture
def db():
    connection = psycopg.connect(
        host="db", port=5432, dbname="sales_test", user="sales_test_owner",
        password=os.environ["POSTGRES_PASSWORD"], connect_timeout=5,
    )
    try:
        assert connection.info.server_version // 10000 == 16
        assert connection.info.dbname == "sales_test"
        yield connection
    finally:
        connection.rollback()
        connection.close()


def test_boundaries_and_text_identity(db):
    rows = [
        VALID,
        ("1", date.min, "A B", 2147483647, Decimal("9999999999.99")),
        ("Ab", date.max, "B", 1, Decimal("0.01")),
        ("ab", date(2025, 1, 1), "B", 1, Decimal("2.50")),
    ]
    for row in rows:
        db.execute(INSERT, row)
    assert set(db.execute("SELECT * FROM public.sales").fetchall()) == set(rows)


def test_primary_key(db):
    db.execute(INSERT, VALID)
    with pytest.raises(psycopg.errors.UniqueViolation):
        db.execute(INSERT, VALID)


@pytest.mark.parametrize("position", range(5))
def test_required(db, position):
    row = list(VALID)
    row[position] = None
    with pytest.raises(psycopg.errors.NotNullViolation):
        db.execute(INSERT, row)


@pytest.mark.parametrize("position", [0, 2])
@pytest.mark.parametrize("value", ["", " ", "\t", " x", "x ", "\tx", "x\t"])
def test_normalized_text(db, position, value):
    row = list(VALID)
    row[position] = value
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute(INSERT, row)


@pytest.mark.parametrize("position, value", [
    (1, "0001-01-01 BC"), (1, "10000-01-01"), (1, "infinity"), (1, "-infinity"),
    (3, 0), (3, -1), (4, "-0.01"), (4, "NaN"),
])
def test_constraints(db, position, value):
    row = list(VALID)
    row[position] = value
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute(INSERT, row)


@pytest.mark.parametrize("position, value", [
    (3, 2147483648), (4, "10000000000.00"), (4, "Infinity"), (4, "-Infinity"),
])
def test_numeric_overflow(db, position, value):
    row = list(VALID)
    row[position] = value
    with pytest.raises(psycopg.errors.NumericValueOutOfRange):
        db.execute(INSERT, row)


def test_numeric_scale(db):
    # Demonstra por que a transformação deve verificar a escala antes do INSERT.
    db.execute(INSERT, (*VALID[:4], Decimal("1.005")))
    price, = db.execute("SELECT unit_price FROM public.sales").fetchone()
    assert price == Decimal("1.01") and price.as_tuple().exponent == -2
