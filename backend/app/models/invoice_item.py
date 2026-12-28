
from decimal import Decimal

from sqlalchemy import JSON, BigInteger, CheckConstraint, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.database import Base
from backend.app.db.types import ExactNumeric


# A2 : une seule ligne par numéro et par facture ; départage aussi deux enregistrements concurrents.
INVOICE_LINE_UNIQUE = "uq_invoice_items_invoice_line"


class InvoiceItem(Base):
    __tablename__ = "invoice_items"
    __table_args__ = (
        UniqueConstraint("invoice_id", "line_number", name=INVOICE_LINE_UNIQUE),
        CheckConstraint("confidence IN ('high', 'medium', 'low')", name="ck_invoice_items_confidence"),
        CheckConstraint("vat_rate >= 0 AND vat_rate <= 100", name="ck_invoice_items_vat_rate"),
        CheckConstraint("discount_percent >= 0 AND discount_percent <= 100", name="ck_invoice_items_discount"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
    )

    invoice_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("invoices.id"),
        nullable=False,
        index=True,
    )

    line_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )

    quantity: Mapped[Decimal | None] = mapped_column(
        ExactNumeric(22, 6, min_places=3),
        nullable=True,
    )

    unit_price: Mapped[Decimal | None] = mapped_column(
        ExactNumeric(22, 6),
        nullable=True,
    )

    line_total: Mapped[Decimal | None] = mapped_column(
        ExactNumeric(20, 4),
        nullable=True,
    )

    # Colonnes A2 : toutes nullables, les lignes existantes restent valides.
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(30), nullable=True)
    discount_percent: Mapped[Decimal | None] = mapped_column(Numeric(6, 3), nullable=True)
    vat_rate: Mapped[Decimal | None] = mapped_column(Numeric(6, 3), nullable=True)
    vat_amount: Mapped[Decimal | None] = mapped_column(ExactNumeric(20, 4), nullable=True)
    confidence: Mapped[str | None] = mapped_column(String(10), nullable=True)
    source: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    extraction_version: Mapped[str | None] = mapped_column(String(20), nullable=True)
