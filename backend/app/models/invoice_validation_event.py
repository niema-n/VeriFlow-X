from datetime import datetime, timezone

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.database import Base


class InvoiceValidationEvent(Base):
    __tablename__ = "invoice_validation_events"
    __table_args__ = (
        CheckConstraint("previous_status = 'pending'", name="ck_invoice_validation_previous_pending"),
        CheckConstraint("new_status IN ('approved', 'rejected')", name="ck_invoice_validation_new_status"),
        CheckConstraint("length(trim(decision_reason)) > 0", name="ck_invoice_validation_reason_nonempty"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    invoice_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("invoices.id"), nullable=False, index=True,
    )
    previous_status: Mapped[str] = mapped_column(String(30), nullable=False)
    new_status: Mapped[str] = mapped_column(String(30), nullable=False)
    decision_reason: Mapped[str] = mapped_column(Text, nullable=False)
    decided_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False,
    )
