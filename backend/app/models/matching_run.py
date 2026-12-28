from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.database import Base


class MatchingRun(Base):
    """Résultat de rapprochement enregistré. Le calcul n'est jamais modifié ; seule la décision humaine
    s'ajoute (avec son historique). Aucune décision financière."""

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
    # Colonnes du lot de finalisation : facultatives, les enregistrements antérieurs restent valides.
    purchase_order_document_ids: Mapped[list | None] = mapped_column(JSON, nullable=True)
    mode: Mapped[str | None] = mapped_column(String(10), nullable=True)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    supplier: Mapped[str | None] = mapped_column(String(200), nullable=True)
    invoice_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    origin: Mapped[str | None] = mapped_column(String(10), nullable=True)
    fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    allocations: Mapped[list | None] = mapped_column(JSON, nullable=True)
    decision: Mapped[str | None] = mapped_column(String(12), nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    events: Mapped[list | None] = mapped_column(JSON, nullable=True)
    row_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
