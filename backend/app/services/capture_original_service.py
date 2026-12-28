"""Image d'origine d'une capture et sa provenance, conservées à côté des dépôts (écriture unique, sans migration).

Seuls les documents créés par la page Capture en reçoivent une ; elle n'est jamais remplacée ni lue par l'OCR :
c'est la pièce à comparer avec l'image redressée.
"""

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image
from sqlalchemy import select

from backend.app.models.ingestion_job import IngestionBatch, IngestionJob
from backend.app.services.document_file_service import InvalidDocument

FOLDER = ".originaux"
CAPTURE_PREFIX = "capture-"
SOURCES = ("webcam", "phone", "mp4", "image")
IMAGES = {".jpg", ".jpeg", ".png"}


class AlreadyStored(ValueError):
    pass


def _record_path(upload_dir, document_id: int) -> Path:
    return Path(upload_dir) / FOLDER / f"{int(document_id)}.json"


def is_capture(db, document_id: int) -> bool:
    """Le serveur renomme les dépôts : le nom donné par la page Capture est celui du manifeste du lot."""
    row = db.execute(select(IngestionBatch.manifest, IngestionJob.batch_position)
                     .join(IngestionJob, IngestionJob.batch_id == IngestionBatch.id)
                     .where(IngestionJob.document_id == document_id).limit(1)).first()
    if row is None or not 0 < (row.batch_position or 0) <= len(row.manifest):
        return False
    return str(row.manifest[row.batch_position - 1].get("name", "")).startswith(CAPTURE_PREFIX)


def read(upload_dir, document_id: int) -> dict | None:
    try:
        return json.loads(_record_path(upload_dir, document_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def stored_file(upload_dir, record: dict) -> Path | None:
    path = Path(upload_dir) / FOLDER / Path(record.get("file", "")).name
    return path if path.is_file() else None


def parse_corners(text: str | None) -> list | None:
    if not text:
        return None
    try:
        points = json.loads(text)
        if len(points) != 4:
            raise ValueError
        return [[round(float(x), 1), round(float(y), 1)] for x, y in points]
    except (ValueError, TypeError):
        raise InvalidDocument("Coins de capture invalides.") from None


def keep(upload_dir, document_id: int, temporary: Path, *, source: str, corners: list | None,
         full_resolution: bool, recorded_by: str) -> dict:
    """« temporary » : fichier déjà validé par store_upload dans le dossier des originaux."""
    if temporary.suffix.lower() not in IMAGES:
        raise InvalidDocument("L'original d'une capture est une image.")
    if source not in SOURCES:
        raise InvalidDocument("Source de capture inconnue.")
    with Image.open(temporary) as image:
        width, height = image.size
    with temporary.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    target = temporary.with_name(f"{int(document_id)}{temporary.suffix.lower()}")
    record = {"document_id": int(document_id), "file": target.name, "sha256": digest, "bytes": temporary.stat().st_size,
              "width": width, "height": height, "source": source, "full_resolution": bool(full_resolution),
              "corners": corners, "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "recorded_by": recorded_by}
    try:   # création exclusive : une seconde écriture est refusée, jamais substituée
        with _record_path(upload_dir, document_id).open("x", encoding="utf-8") as stream:
            json.dump(record, stream, ensure_ascii=False)
    except FileExistsError:
        raise AlreadyStored("L'original de ce document est déjà enregistré.") from None
    os.replace(temporary, target)
    return record
