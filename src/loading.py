"""Reconciliação e carga atômica de um lote com um único escritor."""

from contextlib import suppress
from dataclasses import astuple, dataclass

import psycopg

from .config import connect_db
from .transformation import Rejection, Sale, TransformationResult


class LoadingError(RuntimeError):
    """Falha técnica sem indicadores de sucesso."""


class CommitUncertainError(LoadingError):
    """O cliente não conseguiu determinar o resultado do COMMIT."""


@dataclass
class LoadingResult:
    """Origens por resultado, motivos por campo e cópias por origem."""

    read: int
    inserted: list[int]
    unchanged: list[int]
    rejections: list[Rejection]
    duplicates: dict[int, int]

    @property
    def counts(self) -> dict[str, int]:
        return {
            "read": self.read,
            "approved": len(self.inserted) + len(self.unchanged),
            "rejected": len({error.record_number for error in self.rejections}),
            "duplicates": len(self.duplicates),
            "inserted": len(self.inserted),
            "unchanged": len(self.unchanged),
        }


def _reconcile(db: psycopg.Connection, batch: TransformationResult) -> LoadingResult:
    ids = [sale.sale_id for sale in batch.candidates.values()]
    rows = db.execute(
        """SELECT sale_id, sale_date, product_code, quantity, unit_price
           FROM public.sales WHERE sale_id = ANY(%s)""",
        (ids,),
    )
    existing = {row[0]: Sale(*row) for row in rows}
    result = LoadingResult(batch.read, [], [], batch.rejections.copy(), batch.duplicates.copy())
    for number, sale in batch.candidates.items():
        if sale.sale_id not in existing:
            db.execute(
                """INSERT INTO public.sales
                   (sale_id, sale_date, product_code, quantity, unit_price)
                   VALUES (%s, %s, %s, %s, %s)""",
                astuple(sale),
            )
            result.inserted.append(number)
        elif existing[sale.sale_id] == sale:
            result.unchanged.append(number)
        else:
            result.rejections.append(Rejection(number, "sale_id", "target_conflict"))

    result.rejections.sort(key=lambda error: error.record_number)
    counts = result.counts
    if batch.read != counts["approved"] + counts["rejected"] + counts["duplicates"]:
        raise LoadingError("As contagens do lote não conciliam.")
    return result


def load_sales(batch: TransformationResult) -> LoadingResult:
    """Retorna indicadores somente após confirmação de toda a transação."""
    try:
        db = connect_db()
    except psycopg.Error:
        raise LoadingError("Falha na conexão com o banco de vendas.") from None

    try:
        try:
            result = _reconcile(db, batch)
        except Exception as exc:
            with suppress(psycopg.Error):
                db.rollback()
            if isinstance(exc, psycopg.Error):
                raise LoadingError("Falha SQL antes da confirmação do lote.") from None
            raise

        try:
            db.commit()
        except psycopg.Error as exc:
            if exc.sqlstate and exc.sqlstate.startswith(("23", "40")) and exc.sqlstate != "40003":
                raise LoadingError("O banco recusou a confirmação do lote.") from None
            raise CommitUncertainError(
                "Confirmação incerta. Reconcilie as chaves antes de afirmar contagens."
            ) from None
        return result
    finally:
        db.close()
