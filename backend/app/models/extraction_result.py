
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.database import Base


class ExtractionResult(Base):
    __tablename__ = "extraction_results"

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
    )

    document_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("documents.id"),
        nullable=False,
        index=True,
    )

    extraction_method: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    extracted_text: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    extracted_fields: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )

    warnings: Mapped[list | None] = mapped_column(
        JSON,
        nullable=True,
    )

    # « analysis » : lecture de référence ; « reextraction » : essai explicite qui ne modifie rien d'autre.
    run_kind: Mapped[str] = mapped_column(String(20), nullable=False, default="analysis", server_default="analysis")

    # Métadonnées OCR de l'exécution (moteur, mots, coordonnées, durées) ; nul pour les lignes historiques.
    ocr_run: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
