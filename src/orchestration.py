"""Execução manual do ETL de vendas e publicação dos resultados locais."""

import argparse
import csv
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from .config import ConfigurationError
from .extraction import ExtractionError, extract_csv
from .loading import CommitUncertainError, LoadingError, LoadingResult, load_sales
from .transformation import transform_sales


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # O diagnóstico padrão do argparse pode reproduzir argumentos sensíveis.
        raise ConfigurationError("Argumentos inválidos. Consulte --help.")


def publish(output: Path, run_id: str, result: LoadingResult) -> None:
    """Publica o par de arquivos por renomeação no mesmo sistema de arquivos."""
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output, prefix=".etl-") as stage:
        directory = Path(stage)
        with (directory / "rejected.csv").open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file, lineterminator="\n")
            writer.writerow(("record_number", "field", "reason"))
            # A carga já preserva a ordem do cabeçalho dentro de cada registro.
            for error in result.rejections:
                writer.writerow((error.record_number, error.field, error.reason))
        summary = {"run_id": run_id, "status": "concluída", "exit_code": 0, **result.counts}
        (directory / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        directory.rename(output / run_id)


def main(argv: list[str] | None = None) -> int:
    parser = Parser(description="Carrega vendas no PostgreSQL do projeto.", allow_abbrev=False)
    parser.add_argument("csv", type=Path, help="caminho do CSV de vendas")
    parser.add_argument("--output", type=Path, default=Path("output"),
                        help="diretório dos relatórios (padrão: output)")
    run_id = uuid4().hex
    start = monotonic()
    stage = "argumentos"
    counts = {}

    def log(status: str, code: int = 0) -> int:
        known = " ".join(f"{key}={value}" for key, value in counts.items())
        print(f"{datetime.now(UTC).isoformat()} run_id={run_id} etapa={stage} "
              f"duração={monotonic() - start:.3f}s status={status} código={code} {known}",
              file=sys.stderr, flush=True)
        return code

    try:
        args = parser.parse_args(argv)
        stage = "extração"
        data = extract_csv(args.csv)
        counts = {"read": len(data)}
        log("concluída")

        stage = "transformação"
        batch = transform_sales(data)
        counts = batch.counts
        log("concluída")

        stage = "carga"
        result = load_sales(batch)
        counts = result.counts
        log("confirmada")

        stage = "relatórios"
        publish(args.output, run_id, result)
        return log("concluída")
    except (ConfigurationError, ExtractionError) as exc:
        return log(f"falha · {exc}", 2)
    except CommitUncertainError:
        return log("confirmação incerta · reconcilie as chaves antes de afirmar contagens", 3)
    except LoadingError:
        return log("falha de conexão, SQL ou confirmação", 3)
    except Exception:
        if stage == "relatórios":
            return log("falha nos relatórios · carga confirmada · reexecute o lote", 1)
        return log("falha interna", 1)


if __name__ == "__main__":
    sys.exit(main())
