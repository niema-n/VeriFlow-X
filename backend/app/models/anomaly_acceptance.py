from datetime import datetime, timezone

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.database import Base


class AnomalyAcceptance(Base):
    """Anomalie d'extraction acceptée par une personne habilitée, avec sa justification. Ajout seul."""

    __tablename__ = "anomaly_acceptances"
    __table_args__ = (UniqueConstraint("invoice_id", "extraction_id", "message", name="uq_anomaly_acceptance"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("invoices.id"), nullable=False, index=True)
    extraction_id: Mapped[int] = mapped_column(Integer, nullable=False)  # une nouvelle analyse rend l'alerte active
    message: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    accepted_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                  default=lambda: datetime.now(timezone.utc))
