from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.database import Base


class MatchingRun(Base):
    """Résultat de rapprochement enregistré à la demande d'une personne. Ajout seul : aucune décision financière."""

    __tablename__ = "matching_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), nullable=False, index=True)
    purchase_order_document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), nullable=False)
    delivery_note_document_ids: Mapped[list] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    lines_total: Mapped[int] = mapped_column(Integer, nullable=False)
    lines_matched: Mapped[int] = mapped_column(Integer, nullable=False)
    lines_discrepancy: Mapped[int] = mapped_column(Integer, nullable=False)
    requires_review: Mapped[bool] = mapped_column(Boolean, nullable=False)
    anomaly_codes: Mapped[list] = mapped_column(JSON, nullable=False)
    actor: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                 default=lambda: datetime.now(timezone.utc))
