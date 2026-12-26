"""Do arquivo físico ao relatório e ao estado observado em outra conexão."""

import json
from decimal import Decimal

import pytest

from src.orchestration import main

HEADER = "sale_id,sale_date,product_code,quantity,unit_price\n"


@pytest.mark.parametrize("content", ["", "outro,cabeçalho\n", HEADER + "1,2024-01-01\n"])
def test_structural_failure_preserves_destination(db, tmp_path, content):
    source = tmp_path / "sales.csv"
    source.write_text(content, encoding="utf-8")
    output = tmp_path / "output"
    assert main([str(source), "--output", str(output)]) == 2
    assert not output.exists()
    assert db.execute("SELECT count(*) FROM public.sales").fetchone() == (0,)
    assert source.read_bytes() == content.encode()


def test_mixed_batch_with_target_conflict(db, tmp_path, capsys):
    source = tmp_path / "sales.csv"
    output = tmp_path / "output"

    def run():
        before = set(output.glob("*"))
        original = source.read_bytes()
        assert main([str(source), "--output", str(output)]) == 0
        assert source.read_bytes() == original
        folder, = set(output.iterdir()) - before
        return folder

    source.write_text(HEADER + "0001,2024-02-29,0010,2,0\n")
    first = run()
    snapshot = {file: file.read_bytes() for file in first.iterdir()}
    source.write_text(
        HEADER
        + "0001,2024-02-29,0010,3,0\n"
        + "0001,2024-02-29,0010,3,0.00\n"
        + "0002,2024-02-30,,0,-1\n"
        + "0003,2024-03-01,produto-ficticio,1,2.50\n",
        encoding="utf-8-sig", newline="\r\n",
    )
    second = run()
    assert {file: file.read_bytes() for file in first.iterdir()} == snapshot
    assert json.loads((second / "summary.json").read_text()) == dict(
        run_id=second.name, status="concluída", exit_code=0, read=4, approved=1,
        rejected=2, duplicates=1, inserted=1, unchanged=0,
    )
    assert (second / "rejected.csv").read_text() == (
        "record_number,field,reason\n"
        "1,sale_id,target_conflict\n"
        "3,sale_date,invalid_date\n"
        "3,product_code,missing_field\n"
        "3,quantity,invalid_quantity\n"
        "3,unit_price,invalid_price\n"
    )
    assert "produto-ficticio" not in capsys.readouterr().err
    assert db.execute(
        "SELECT sale_id, product_code, quantity, unit_price FROM public.sales ORDER BY sale_id"
    ).fetchall() == [
        ("0001", "0010", 2, Decimal("0.00")),
        ("0003", "produto-ficticio", 1, Decimal("2.50")),
    ]
