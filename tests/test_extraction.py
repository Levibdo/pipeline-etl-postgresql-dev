import csv
from pathlib import Path

import pandas as pd
import pytest

from src.extraction import ExtractionError, extract_csv

HEADER = "sale_id,sale_date,product_code,quantity,unit_price"
SAMPLE = Path(__file__).resolve().parents[1] / "examples" / "sales.csv"


def test_sample_preserves_every_field_and_source_bytes():
    original = SAMPLE.read_bytes()
    data = extract_csv(SAMPLE)
    assert data.shape == (16, 5)
    assert data.columns.tolist() == HEADER.split(",")
    assert data.index.equals(pd.RangeIndex(1, 17))
    assert data.index.name == "record_number"
    with SAMPLE.open(encoding="utf-8", newline="") as stream:
        expected = list(csv.reader(stream))[1:]
    assert data.values.tolist() == expected
    assert data.loc[1].tolist() == data.loc[3].tolist()
    assert data.loc[7, "product_code"] == " PR-05 "
    assert data.loc[9, "sale_id"] == ""
    assert data.loc[11, "sale_date"] == "2023-02-29"
    assert data.loc[12, "quantity"] == "-2"
    assert data.loc[15, "unit_price"] == "1.005"
    assert SAMPLE.read_bytes() == original


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize("ending", [True, False])
def test_multiline_and_literal_text(tmp_path, encoding, newline, ending):
    path = tmp_path / "sales.csv"
    text = newline.join([
        HEADER,
        '0001,NA,"Café, ""A""',
        "",
        'continuação", 02 ,0.00',
        '"",,0010,\t,NaN',
        ",,,,",
    ])
    content = (text + (newline if ending else "")).encode(encoding)
    path.write_bytes(content)
    data = extract_csv(str(path))
    assert data.index.tolist() == [1, 2, 3]
    assert data.loc[1].tolist() == [
        "0001", "NA", 'Café, "A"' + newline * 2 + "continuação", " 02 ", "0.00"
    ]
    assert data.loc[2].tolist() == ["", "", "0010", "\t", "NaN"]
    assert data.loc[3].tolist() == [""] * 5
    assert not data.isna().any().any()
    assert path.read_bytes() == content


@pytest.mark.parametrize("ending", ["", "\n", "\r\n"])
def test_header_only(tmp_path, ending):
    path = tmp_path / "sales.csv"
    path.write_bytes((HEADER + ending).encode("utf-8-sig"))
    data = extract_csv(path)
    assert data.shape == (0, 5)
    assert data.columns.tolist() == HEADER.split(",")
    assert data.index.name == "record_number" and data.index.start == 1


@pytest.mark.parametrize("header", [
    "", "1,2024-01-01,X,2,5", HEADER.upper(), HEADER.replace(",", ";"),
    HEADER + ",extra", HEADER.rsplit(",", 1)[0], " " + HEADER,
    HEADER.replace("sale_id,sale_date", "sale_date,sale_id"),
    HEADER.replace("product_code", "sale_id"), HEADER.replace("quantity", ""),
])
def test_invalid_header(tmp_path, header):
    path = tmp_path / "sales.csv"
    path.write_text(header + "\n1,2,3,4,5")
    with pytest.raises(ExtractionError, match="Cabeçalho"):
        extract_csv(path)


@pytest.mark.parametrize("content, message", [
    (b"", "vazio"), (b"\xef\xbb\xbf", "vazio"),
    (b"\xff", "UTF-8"), (b"sale\x00_id", "NUL"),
    (HEADER.encode() + b"\n1,2,\xff,4,5", "UTF-8"),
    (HEADER.encode() + b'\n1,2,"a\x00b",4,5', "NUL"),
    (HEADER.encode() + b"\r1,2,3,4,5", "LF"),
])
def test_invalid_bytes(tmp_path, content, message):
    path = tmp_path / "sales.csv"
    path.write_bytes(content)
    with pytest.raises(ExtractionError, match=message):
        extract_csv(path)
    assert path.read_bytes() == content


@pytest.mark.parametrize("record, message", [
    ('1,2,"sigilo,4,5', "aspas"), ('1,2,"sigilo"x,4,5', "aspas"),
    ('1,2,si"gilo,4,5', "Aspas"), ('1,2, "sigilo",4,5', "Aspas"),
    ("", "branco no registro 2"), ("   ", "Registro 2"),
    ("sigilo,2,3,4", "Registro 2"), ("sigilo,2,3,4,5,", "Registro 2"),
])
def test_invalid_record_after_multiline(tmp_path, record, message):
    path = tmp_path / "sigilo.csv"
    path.write_text(f'{HEADER}\n1,2,"a\nb",4,5\n{record}\n')
    with pytest.raises(ExtractionError, match=message) as error:
        extract_csv(path)
    assert "sigilo" not in str(error.value)


def test_missing_file(tmp_path):
    with pytest.raises(ExtractionError, match="não encontrado") as error:
        extract_csv(tmp_path / "sigilo.csv")
    assert "sigilo" not in str(error.value)


def test_access_denied(monkeypatch):
    def denied(*args, **kwargs):
        raise PermissionError("sigilo")

    monkeypatch.setattr(Path, "open", denied)
    with pytest.raises(ExtractionError, match="acesso") as error:
        extract_csv("sigilo.csv")
    assert "sigilo" not in str(error.value)
