"""Confere os artefatos do serviço Compose usando apenas a biblioteca padrão."""

import json
import os
import sys
from pathlib import Path
from uuid import UUID

EXPECTED = """record_number,field,reason
5,sale_id,batch_conflict
6,sale_id,batch_conflict
9,sale_id,missing_field
10,product_code,missing_field
11,sale_date,invalid_date
12,quantity,invalid_quantity
13,quantity,invalid_quantity
14,unit_price,invalid_price
15,unit_price,invalid_price
"""


def verify(attempt: int, logs: str) -> None:
    # Não reproduzir a saída capturada se uma credencial aparecer nela.
    for key in ("POSTGRES_PASSWORD", "POSTGRES_USER"):
        if os.environ[key] in logs:
            raise RuntimeError("Credencial encontrada no terminal.")
    assert "postgresql://" not in logs and "postgres://" not in logs
    reports = list(Path(os.environ["ETL_OUTPUT"]).iterdir())
    assert len(reports) == attempt
    insertions = []
    for folder in reports:
        assert UUID(folder.name).hex == folder.name
        assert {p.name for p in folder.iterdir()} == {"summary.json", "rejected.csv"}
        data = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
        assert data == dict(run_id=folder.name, exit_code=0, status="concluída",
                            read=16, approved=5, rejected=9, duplicates=2,
                            inserted=data["inserted"], unchanged=5 - data["inserted"])
        insertions.append(data["inserted"])
        assert (folder / "rejected.csv").read_text(encoding="utf-8") == EXPECTED
        if data["inserted"] == (5 if attempt == 1 else 0):
            for stage in ("extração", "transformação", "carga", "relatórios"):
                assert f"run_id={folder.name} etapa={stage} " in logs
    assert sorted(insertions) == ([5] if attempt == 1 else [0, 5])
    print(logs.strip())


if __name__ == "__main__":
    verify(int(sys.argv[1]), sys.stdin.read())
