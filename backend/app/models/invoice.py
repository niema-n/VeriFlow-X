
from datetime import date

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    ForeignKey,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.database import Base
from backend.app.db.types import ExactNumeric


class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
    )

    document_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("documents.id"),
        unique=True,
        nullable=False,
        index=True,
    )

    invoice_number: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    invoice_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )

    supplier_name: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
    )

    customer_name: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
    )

    subtotal_ht = mapped_column(
        ExactNumeric(20, 4),
        nullable=True,
    )

    vat_amount = mapped_column(
        ExactNumeric(20, 4),
        nullable=True,
    )

    total_ttc = mapped_column(
        ExactNumeric(20, 4),
        nullable=True,
    )

    currency: Mapped[str | None] = mapped_column(
        String(3),
        nullable=True,
    )

    requires_review: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )

    validation_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="pending",
    )

    document = relationship("Document")
