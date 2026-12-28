"""Registre des anomalies : une ligne par anomalie (empreinte unique), son cycle de vie et son historique."""

from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.database import Base


def _now():
    return datetime.now(timezone.utc)


class Anomaly(Base):
    __tablename__ = "anomalies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)  # jamais deux fois la même
    signature: Mapped[str] = mapped_column(String(64), nullable=False)  # valeurs observées : détecte un changement
    origin: Mapped[str] = mapped_column(String(12), nullable=False)      # documents | ocr | finance | matching
    category: Mapped[str] = mapped_column(String(12), nullable=False)
    rule: Mapped[str] = mapped_column(String(40), nullable=False)
    qualification: Mapped[str] = mapped_column(String(12), nullable=False)  # confirmed|suspicion|technical|insufficient
    severity: Mapped[str] = mapped_column(String(8), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    document_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    related_document_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    run_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    supplier: Mapped[str | None] = mapped_column(String(200), nullable=True)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)  # attendu, observé, écart, preuve
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="open", index=True)
    resolution: Mapped[str | None] = mapped_column(String(8), nullable=True)   # manual | auto
    assignee: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class AnomalyEvent(Base):
    """Historique en ajout seul : détection, changements, décisions, responsables et dates."""

    __tablename__ = "anomaly_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    anomaly_id: Mapped[int] = mapped_column(ForeignKey("anomalies.id"), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    actor: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)


class AnomalySyncState(Base):
    """Une seule ligne : empreinte des données sources à la dernière synchronisation ; sert aussi de verrou."""

    __tablename__ = "anomaly_sync_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    watermark: Mapped[str] = mapped_column(Text, nullable=False, default="")
