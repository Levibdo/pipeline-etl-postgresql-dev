from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

from src.extraction import COLUMNS, extract_csv
from src.transformation import Rejection, Sale, transform_sales

SAMPLE = Path(__file__).resolve().parents[1] / "examples" / "sales.csv"
BASE = dict(zip(COLUMNS, ["0001", "2024-02-29", "0010", "1", "2.50"], strict=True))


def batch(*changes):
    return pd.DataFrame(
        [BASE | change for change in changes],
        columns=COLUMNS,
        index=pd.RangeIndex(1, len(changes) + 1, name="record_number"),
        dtype="string",
    )


def check_batch(data):
    original = data.copy(deep=True)
    result = transform_sales(data)
    pd.testing.assert_frame_equal(data, original, check_exact=True)
    rejected = {error.record_number for error in result.rejections}
    origins = [*result.candidates, *rejected, *result.duplicates]
    assert sorted(origins) == sorted(original.index)
    assert result.counts["read"] == len(data) == sum(
        result.counts[key] for key in ("candidates", "rejected", "duplicates")
    )
    return result


def test_official_sample():
    raw = SAMPLE.read_bytes()
    result = check_batch(extract_csv(SAMPLE))
    assert SAMPLE.read_bytes() == raw
    assert result.counts == {"read": 16, "candidates": 5, "rejected": 9, "duplicates": 2}
    assert list(result.candidates) == [1, 2, 4, 7, 16]
    assert result.duplicates == {3: 1, 8: 7}
    assert result.rejections == [
        Rejection(5, "sale_id", "batch_conflict"),
        Rejection(6, "sale_id", "batch_conflict"),
        Rejection(9, "sale_id", "missing_field"),
        Rejection(10, "product_code", "missing_field"),
        Rejection(11, "sale_date", "invalid_date"),
        Rejection(12, "quantity", "invalid_quantity"),
        Rejection(13, "quantity", "invalid_quantity"),
        Rejection(14, "unit_price", "invalid_price"),
        Rejection(15, "unit_price", "invalid_price"),
    ]
    sales = result.candidates.values()
    assert sum(s.quantity for s in sales) == 11
    assert sum(s.quantity * s.unit_price for s in sales) == Decimal("55.29")


def test_multiline_bom_and_normalization(tmp_path):
    path = tmp_path / "sales.csv"
    path.write_bytes(("\ufeff" + ",".join(COLUMNS) + "\r\n"
                      ' 0001\t,\t2024-02-29 ," A  b\r\nC\t", 001 ,\t2.5 \r\n'
                      "NA,0001-01-01,NA,1,0\r\n").encode())
    result = check_batch(extract_csv(path))
    assert result.candidates == {
        1: Sale("0001", date(2024, 2, 29), "A  b\r\nC", 1, Decimal("2.50")),
        2: Sale("NA", date.min, "NA", 1, Decimal("0.00")),
    }
    for sale in result.candidates.values():
        assert type(sale.quantity) is int
        assert isinstance(sale.unit_price, Decimal)
        assert sale.unit_price.as_tuple().exponent == -2


@pytest.mark.parametrize("text", ["", " \t ", None, pd.NA])
def test_all_missing(text):
    result = check_batch(batch(dict.fromkeys(COLUMNS, text)))
    assert result.rejections == [Rejection(1, name, "missing_field") for name in COLUMNS]
    assert result.counts["rejected"] == 1


@pytest.mark.parametrize("text", [
    "0000-01-01", "10000-01-01", "1900-02-29", "2023-02-29", "2024-04-31",
    "20240229", "2024-2-29", "29/02/2024", "2024-W01-1", "2024-01-01T00:00",
    "２０２４-01-01", "\n2024-01-01",
])
def test_invalid_dates(text):
    result = check_batch(batch({"sale_date": text}))
    assert result.rejections == [Rejection(1, "sale_date", "invalid_date")]


@pytest.mark.parametrize("text", [
    "0", "000", "-1", "+1", "1.0", "1e2", "1 0", "١", "2147483648", "9" * 5000,
])
def test_invalid_quantity(text):
    result = check_batch(batch({"quantity": text}))
    assert result.rejections == [Rejection(1, "quantity", "invalid_quantity")]


@pytest.mark.parametrize("text", [
    "10000000000", "10000000000.00", "1.005", "2.500", "-0", "-0.01", "+1",
    "1e2", "NaN", "inf", ".5", "1.", "1,50", "1,000.00", "1_000", "０.５", "1\n",
])
def test_invalid_price(text):
    result = check_batch(batch({"unit_price": text}))
    assert result.rejections == [Rejection(1, "unit_price", "invalid_price")]


def test_boundaries_and_identifiers():
    data = batch(
        {"sale_id": "A", "sale_date": "9999-12-31", "quantity": "2147483647",
         "unit_price": "9999999999.99"},
        {"sale_id": "a", "product_code": "\u00a0A\tB\u00a0", "unit_price": "000.01"},
        {"sale_id": "01", "quantity": "0" * 5000 + "1"},
        {"sale_id": "1", "sale_date": "2000-02-29"},
    )
    sales = check_batch(data).candidates
    assert sales[1] == Sale("A", date.max, "0010", 2147483647, Decimal("9999999999.99"))
    assert sales[2].product_code == "\u00a0A\tB\u00a0"
    assert sales[2].unit_price == Decimal("0.01")
    assert sales[3].quantity == 1
    assert [sale.sale_id for sale in sales.values()] == ["A", "a", "01", "1"]


def test_all_invalid_and_multiple_reasons():
    data = batch(
        {"sale_date": "NA", "product_code": "", "quantity": "0", "unit_price": "-1"},
        {"sale_id": "", "sale_date": "\t", "quantity": " "},
    )
    result = check_batch(data)
    assert result.counts == {"read": 2, "candidates": 0, "rejected": 2, "duplicates": 0}
    assert result.rejections == [
        Rejection(1, "sale_date", "invalid_date"),
        Rejection(1, "product_code", "missing_field"),
        Rejection(1, "quantity", "invalid_quantity"),
        Rejection(1, "unit_price", "invalid_price"),
        Rejection(2, "sale_id", "missing_field"),
        Rejection(2, "sale_date", "missing_field"),
        Rejection(2, "quantity", "missing_field"),
    ]


def test_empty_file_with_header(tmp_path):
    path = tmp_path / "empty.csv"
    path.write_text(",".join(COLUMNS))
    result = check_batch(extract_csv(path))
    assert result.counts == {"read": 0, "candidates": 0, "rejected": 0, "duplicates": 0}


def test_duplicate_origin_uses_logical_order_and_excludes_invalid_rows():
    data = batch(
        {"quantity": "0"}, {}, {"sale_id": " 0001 ", "product_code": "\t0010",
                                "quantity": "01", "unit_price": "2.5"}, {},
    )
    result = check_batch(data.iloc[::-1])
    assert list(result.candidates) == [2]
    assert result.duplicates == {3: 2, 4: 2}
    assert result.rejections == [Rejection(1, "quantity", "invalid_quantity")]


@pytest.mark.parametrize("change", [
    {"quantity": "2"}, {"product_code": "10"}, {"sale_date": "2024-03-01"},
    {"unit_price": "2.51"},
])
def test_conflict_rejects_entire_valid_group(change):
    result = check_batch(batch({}, {"quantity": "-1"}, {}, change, {"sale_id": "other"}))
    assert list(result.candidates) == [5]
    assert result.duplicates == {}
    assert result.rejections == [
        Rejection(1, "sale_id", "batch_conflict"),
        Rejection(2, "quantity", "invalid_quantity"),
        Rejection(3, "sale_id", "batch_conflict"),
        Rejection(4, "sale_id", "batch_conflict"),
    ]


def test_rejects_ambiguous_origin():
    data = batch({}, {})
    data.index = pd.Index([1, 1], name="record_number")
    with pytest.raises(ValueError, match="único"):
        transform_sales(data)


def test_requires_extraction_index():
    with pytest.raises(ValueError, match="record_number"):
        transform_sales(batch({}).reset_index(drop=True))
