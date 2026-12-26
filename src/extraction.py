"""Extração local do CSV de vendas, sem interpretação dos valores."""

import csv
from collections.abc import Iterable, Iterator
from pathlib import Path

import pandas as pd

COLUMNS = ["sale_id", "sale_date", "product_code", "quantity", "unit_price"]


class ExtractionError(ValueError):
    """Falha de acesso, codificação ou estrutura do arquivo de entrada."""


def _checked_lines(stream: Iterable[str]) -> Iterator[str]:
    """Complementa o modo estrito de csv.reader, preservando as quebras originais."""
    quoted = False
    for line in stream:
        if "\0" in line:
            raise ExtractionError("O CSV contém byte NUL.")
        if line.endswith("\r"):
            raise ExtractionError("Use quebras de linha LF ou CRLF.")

        # csv.reader aceita aspas soltas em campos sem delimitadores de texto.
        # Aspas duplicadas alternam o estado duas vezes, inclusive em multilinha.
        for position, char in enumerate(line):
            if char == '"':
                if not quoted and position and line[position - 1] not in ',"':
                    raise ExtractionError("Aspas inválidas em campo do CSV.")
                quoted = not quoted
        yield line


def extract_csv(path: str | Path) -> pd.DataFrame:
    """Retorna os cinco campos textuais com índice lógico record_number desde 1."""
    rows = []
    try:
        with Path(path).open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(_checked_lines(stream), strict=True)
            header = next(reader, None)
            if header is None:
                raise ExtractionError("Arquivo vazio. O cabeçalho é obrigatório.")
            if header != COLUMNS:
                raise ExtractionError("Cabeçalho inválido. Esperado " + ",".join(COLUMNS))

            for number, row in enumerate(reader, start=1):
                if not row:
                    raise ExtractionError(f"Linha em branco no registro {number}.")
                if len(row) != len(COLUMNS):
                    raise ExtractionError(f"Registro {number} deve conter cinco campos.")
                rows.append(row)
    except FileNotFoundError:
        raise ExtractionError("Arquivo CSV não encontrado.") from None
    except OSError:
        raise ExtractionError("Não foi possível ler o CSV. Confira o acesso ao arquivo.") from None
    except UnicodeDecodeError:
        raise ExtractionError("Codificação inválida. Use UTF-8 com ou sem BOM.") from None
    except csv.Error:
        raise ExtractionError("CSV inválido. Confira as aspas e o tamanho dos campos.") from None

    index = pd.RangeIndex(1, len(rows) + 1, name="record_number")
    return pd.DataFrame(rows, columns=COLUMNS, index=index, dtype="string")
