"""Normalização, validação e classificação de vendas dentro de um lote."""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import pandas as pd

from .extraction import COLUMNS


@dataclass(frozen=True)
class Sale:
    sale_id: str
    sale_date: date
    product_code: str
    quantity: int
    unit_price: Decimal


@dataclass(frozen=True)
class Rejection:
    record_number: int
    field: str
    reason: str


@dataclass
class TransformationResult:
    """Candidatos por origem, motivos individuais e cópias ligadas à primeira origem."""

    read: int
    candidates: dict[int, Sale]
    rejections: list[Rejection]
    duplicates: dict[int, int]

    @property
    def counts(self) -> dict[str, int]:
        """Cada registro rejeitado conta uma vez, mesmo com vários motivos."""
        return {
            "read": self.read,
            "candidates": len(self.candidates),
            "rejected": len({error.record_number for error in self.rejections}),
            "duplicates": len(self.duplicates),
        }


def _parse_date(text: str) -> date | None:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _parse_quantity(text: str) -> int | None:
    if not re.fullmatch(r"[0-9]+", text):
        return None
    # Limita a conversão mesmo quando a origem contém milhares de zeros.
    digits = text.lstrip("0")
    if not digits or len(digits) > 10:
        return None
    value = int(digits)
    return value if value <= 2147483647 else None


def _parse_price(text: str) -> Decimal | None:
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", text):
        return None
    value = Decimal(text)
    if value > Decimal("9999999999.99"):
        return None
    # A escala já foi validada, portanto só acrescentamos zeros.
    return value.quantize(Decimal("0.01"))


def _validate_row(number: int, fields: list[str]) -> Sale | list[Rejection]:
    values = ["" if pd.isna(field) else field.strip(" \t") for field in fields]
    sale_id, raw_date, product, raw_quantity, raw_price = values
    sale_date = _parse_date(raw_date)
    quantity = _parse_quantity(raw_quantity)
    price = _parse_price(raw_price)

    errors = []
    for name, text in zip(COLUMNS, values, strict=True):
        if not text:
            errors.append(Rejection(number, name, "missing_field"))
        elif name == "sale_date" and sale_date is None:
            errors.append(Rejection(number, name, "invalid_date"))
        elif name == "quantity" and quantity is None:
            errors.append(Rejection(number, name, "invalid_quantity"))
        elif name == "unit_price" and price is None:
            errors.append(Rejection(number, name, "invalid_price"))
    if errors:
        return errors
    return Sale(sale_id, sale_date, product, quantity, price)


def transform_sales(data: pd.DataFrame) -> TransformationResult:
    """Classifica o DataFrame de extract_csv sem alterar valores ou índice."""
    if list(data.columns) != COLUMNS or data.index.name != "record_number":
        raise ValueError("Esperado o cabeçalho de vendas e o índice record_number.")
    if not data.index.is_unique:
        raise ValueError("Cada registro deve ter um número de origem único.")

    result = TransformationResult(len(data), {}, [], {})
    valid = {}
    first = {}
    conflicts = set()

    # A ordem lógica vem do arquivo, mesmo se o DataFrame tiver sido reordenado.
    for number, *fields in data.sort_index().itertuples(name=None):
        row = _validate_row(number, fields)
        if isinstance(row, list):
            result.rejections.extend(row)
            continue
        valid[number] = row
        original = first.setdefault(row.sale_id, number)
        if row != valid[original]:
            conflicts.add(row.sale_id)

    # Só depois de conhecer todas as versões é seguro distinguir cópias e conflitos.
    for number, sale in valid.items():
        original = first[sale.sale_id]
        if sale.sale_id in conflicts:
            result.rejections.append(Rejection(number, "sale_id", "batch_conflict"))
        elif number == original:
            result.candidates[number] = sale
        else:
            result.duplicates[number] = original

    result.rejections.sort(key=lambda error: error.record_number)
    return result
