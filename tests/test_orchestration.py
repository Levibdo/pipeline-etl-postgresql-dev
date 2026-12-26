"""Contrato da CLI e das saídas por tentativa."""

import json
from pathlib import Path

import psycopg
import pytest

from src import orchestration as cli

SAMPLE = "examples/sales.csv"
HEADER = "sale_id,sale_date,product_code,quantity,unit_price\n"
REASONS = "record_number,field,reason\n"


def test_help(capsys):
    with pytest.raises(SystemExit) as error:
        cli.main(["--help"])
    assert error.value.code == 0
    assert "--output" in capsys.readouterr().out


@pytest.mark.parametrize("args", [[], [SAMPLE, "--password", "segredo"], [SAMPLE]])
def test_bad_configuration(args, monkeypatch, capsys):
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    assert cli.main(args) == 2
    assert "segredo" not in capsys.readouterr().err


@pytest.mark.parametrize("content", ["", "segredo\n", HEADER + "segredo\n"])
def test_invalid_input(tmp_path, content, capsys):
    source = tmp_path / "private.csv"
    source.write_text(content)
    assert cli.main([str(source), "--output", str(tmp_path / "out")]) == 2
    assert not (tmp_path / "out").exists()
    log = capsys.readouterr().err
    assert "segredo" not in log and "etapa=extração" in log


@pytest.mark.parametrize("error,code", [(RuntimeError, 1), (cli.LoadingError, 3)])
def test_private_failure(error, code, monkeypatch, capsys, tmp_path):
    def fail(batch):
        raise error("postgresql://segredo")

    monkeypatch.setattr(cli, "load_sales", fail)
    assert cli.main([SAMPLE, "--output", str(tmp_path)]) == code
    log = capsys.readouterr().err
    assert "segredo" not in log and "inserted=" not in log
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("size", [0, 1])
def test_empty_or_invalid_batch(db, tmp_path, size, capsys):
    source = tmp_path / "sales.csv"
    source.write_text(HEADER + "segredo,2024-01-01,A,0,-1\n" * size)
    out = tmp_path / "reports"
    assert cli.main([str(source), "--output", str(out)]) == 0
    folder, = out.iterdir()
    summary = json.loads((folder / "summary.json").read_text())
    assert summary == dict(run_id=folder.name, status="concluída", exit_code=0,
                           read=size, rejected=size, approved=0, duplicates=0,
                           inserted=0, unchanged=0)
    assert (folder / "rejected.csv").read_text() == REASONS + (
        "1,quantity,invalid_quantity\n1,unit_price,invalid_price\n" * size
    )
    log = capsys.readouterr().err
    assert "segredo" not in log and folder.name in log
    assert "+00:00" in log and "duração=" in log and "status=confirmada" in log


def test_sql_rollback(db, tmp_path):
    db.execute("ALTER TABLE public.sales ADD CHECK (sale_id <> '0002')")
    assert cli.main([SAMPLE, "--output", str(tmp_path)]) == 3
    assert db.execute("SELECT count(*) FROM public.sales").fetchone() == (0,)
    assert not list(tmp_path.iterdir())


def test_uncertain_commit(db, tmp_path, monkeypatch, capsys):
    commit = psycopg.Connection.commit

    def lose_reply(connection):
        commit(connection)
        raise psycopg.OperationalError("segredo")

    with monkeypatch.context() as patch:
        patch.setattr(psycopg.Connection, "commit", lose_reply)
        assert cli.main([SAMPLE, "--output", str(tmp_path)]) == 3
    log = capsys.readouterr().err
    assert "reconcilie as chaves" in log
    assert all(word not in log for word in ("segredo", "approved=", "inserted=", "unchanged="))
    assert not list(tmp_path.iterdir())
    assert db.execute("SELECT count(*) FROM public.sales").fetchone() == (5,)


def test_report_failure_after_commit(db, tmp_path, monkeypatch, capsys):
    def fail(*args, **kwargs):
        raise OSError("segredo")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_text", fail)
        assert cli.main([SAMPLE, "--output", str(tmp_path)]) == 1
    log = capsys.readouterr().err
    assert "carga confirmada" in log and "segredo" not in log
    assert not list(tmp_path.iterdir())
    assert db.execute("SELECT count(*) FROM public.sales").fetchone() == (5,)
    assert cli.main([SAMPLE, "--output", str(tmp_path)]) == 0
    report, = tmp_path.glob("*/summary.json")
    assert json.loads(report.read_text())["unchanged"] == 5
