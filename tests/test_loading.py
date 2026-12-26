"""Carga real no projeto descartável de tests/integration.sh."""

from dataclasses import astuple, replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest

from src.config import ConfigurationError
from src.extraction import extract_csv
from src.loading import CommitUncertainError, LoadingError, load_sales
from src.transformation import Rejection, Sale, TransformationResult, transform_sales

SALE = Sale("0001", date(2024, 2, 29), "0010", 2, Decimal("12.50"))


def batch(*sales):
    return TransformationResult(len(sales), dict(enumerate(sales, 1)), [], {})


def test_missing_config(monkeypatch):
    monkeypatch.delenv("POSTGRES_DB", raising=False)
    with pytest.raises(ConfigurationError, match="POSTGRES_DB"):
        load_sales(batch())


def test_official_sample_and_replay(db):
    path = Path("examples/sales.csv")
    original = path.read_bytes()
    sample = transform_sales(extract_csv(path))
    for inserted, unchanged in [(5, 0), (0, 5)]:
        result = load_sales(sample)
        assert result.counts == dict(read=16, approved=5, rejected=9, duplicates=2,
                                     inserted=inserted, unchanged=unchanged)
        assert result.inserted + result.unchanged == [1, 2, 4, 7, 16]
        assert result.rejections == sample.rejections
        assert result.duplicates == {3: 1, 8: 7}
        rows = db.execute(Path("sql/002_verify_sales.sql").read_text())
        assert rows.fetchone() == (5, 11, Decimal("55.29"))
        assert rows.nextset()
        assert rows.fetchall() == [astuple(s) for s in sample.candidates.values()]
    assert path.read_bytes() == original


@pytest.mark.parametrize("change", [
    dict(quantity=3), dict(product_code="10"), dict(sale_date=date.min),
    dict(unit_price=Decimal("12.51")),
])
def test_conflict_preserves_original_and_duplicates(db, change):
    load_sales(batch(SALE))
    other = replace(SALE, sale_id="0002")
    errors = [Rejection(3, "quantity", "invalid_quantity"),
              Rejection(3, "unit_price", "invalid_price")]
    data = TransformationResult(4, {1: replace(SALE, **change), 4: other}, errors, {2: 1})
    result = load_sales(data)
    assert result.counts == dict(read=4, approved=1, rejected=2, duplicates=1,
                                 inserted=1, unchanged=0)
    assert result.rejections == [Rejection(1, "sale_id", "target_conflict"), *errors]
    assert len(errors) == 2
    assert result.duplicates == {2: 1}
    assert db.execute("SELECT * FROM public.sales ORDER BY sale_id").fetchall() == [
        astuple(SALE), astuple(other)
    ]


@pytest.mark.parametrize("size", [0, 1])
def test_no_candidates(db, size):
    errors = [Rejection(1, "sale_id", "missing_field")] * size
    result = load_sales(TransformationResult(size, {}, errors, {}))
    assert result.counts == dict(read=size, approved=0, rejected=size, duplicates=0,
                                 inserted=0, unchanged=0)
    assert db.execute("SELECT count(*) FROM public.sales").fetchone() == (0,)


def test_bound_text_and_precision(db):
    sale = Sale("00' OR 'a'='a", date.max, "O'Brien %s; --", 1, Decimal("9999999999.99"))
    assert load_sales(batch(sale)).inserted == [1]
    assert load_sales(batch(sale)).unchanged == [1]
    assert db.execute("SELECT * FROM public.sales").fetchone() == astuple(sale)


def test_sql_error_rolls_back_earlier_insert(db):
    load_sales(batch(SALE))
    # As sequências avançam mesmo em rollback. A segunda inserção viola o CHECK.
    db.execute("CREATE SEQUENCE attempts")
    db.execute("""ALTER TABLE public.sales ADD CONSTRAINT test_attempts
                  CHECK (nextval('attempts') <> 2) NOT VALID""")
    data = batch(replace(SALE, sale_id="02"), replace(SALE, sale_id="03"))
    with pytest.raises(LoadingError, match="Falha SQL"):
        load_sales(data)
    assert db.execute("SELECT last_value FROM attempts").fetchone() == (2,)
    assert db.execute("SELECT * FROM public.sales").fetchall() == [astuple(SALE)]
    assert load_sales(data).inserted == [1, 2]
    assert load_sales(data).unchanged == [1, 2]


def test_lost_commit_response(db, monkeypatch):
    original = psycopg.Connection.commit

    def lose_response(connection):
        original(connection)
        raise psycopg.OperationalError("resposta indisponível")

    with monkeypatch.context() as patch:
        patch.setattr(psycopg.Connection, "commit", lose_response)
        with pytest.raises(CommitUncertainError, match="Confirmação incerta"):
            load_sales(batch(SALE))
    assert load_sales(batch(SALE)).unchanged == [1]
