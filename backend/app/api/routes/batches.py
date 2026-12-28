from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.formparsers import MultiPartException

from backend.app.api.routes import documents
from backend.app.core.config import settings
from backend.app.db.database import get_db
from backend.app.models.ingestion_job import IngestionBatch
from backend.app.schemas.document import DocumentType
from backend.app.services import ingestion_batch_service as batches
from backend.app.services import ingestion_job_service as jobs
from backend.app.services import intake_service
from backend.app.services.document_file_service import InvalidDocument, UploadTooLarge, discard_upload, store_upload
from backend.app.services.stream_watcher import WATCHER


router = APIRouter(prefix="/batches", tags=["Lots d'ingestion"])
stream_router = APIRouter(prefix="/stream", tags=["Streaming local"])


class WatcherStart(BaseModel):
    inbox_path: str = Field(min_length=3, max_length=2048)
    supplier: str = Field(min_length=1, max_length=200)
    document_type: DocumentType = DocumentType.INVOICE
    poll_seconds: int = Field(default=3, ge=1, le=60)


@stream_router.get("/recent", summary="Consulter les dernières réceptions locales")
def read_recent_stream(
    limit: Annotated[int, Query(ge=1, le=50)] = 20, db: Session = Depends(get_db),
):
    return batches.recent_stream_items(db, limit)


@stream_router.get("/watcher", summary="État réel du watcher local")
def read_watcher():
    return WATCHER.status()


@stream_router.post("/watcher/start", summary="Configurer et démarrer le watcher local")
async def start_watcher(body: WatcherStart):
    if settings.APP_ENV not in {"local", "test"}:
        raise HTTPException(403, "La surveillance locale est réservée à l'environnement local.")
    if documents.UPLOAD_DIR is None:
        raise HTTPException(503, "UPLOAD_DIR n'est pas configuré.")
    try:
        return await WATCHER.start(body.inbox_path, documents.UPLOAD_DIR, supplier=body.supplier,
                                   document_type=body.document_type, poll_seconds=body.poll_seconds)
    except RuntimeError:
        raise HTTPException(409, "Le watcher local est déjà en cours.") from None
    except (ValueError, OSError):
        raise HTTPException(422, "Chemin ou configuration de surveillance invalide.") from None


@stream_router.post("/watcher/stop", summary="Arrêter le watcher local")
async def stop_watcher():
    return await WATCHER.stop()


def _bounded_request(request: Request) -> Request:
    # Limit the entire stream before multipart parsing spools the files.
    overhead = 64 * 1024 + settings.BATCH_MAX_FILES * 1024
    limit = settings.BATCH_MAX_TOTAL_BYTES + overhead
    received = 0

    async def receive():
        nonlocal received
        message = await request.receive()
        received += len(message.get("body", b""))
        if received > limit:
            raise MultiPartException("La taille totale du lot est dépassée.")
        return message

    return Request(request.scope, receive)


@router.post(
    "", status_code=202, summary="Accepter un lot de PDF, JPG, JPEG ou PNG",
    openapi_extra={"requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
        "type": "object",
        "required": ["files", "document_type", "supplier"],
        "properties": {
            "files": {"type": "array", "items": {"type": "string", "format": "binary"}},
            "document_type": {"type": "string", "enum": [kind.value for kind in DocumentType]},
            "supplier": {"type": "string", "maxLength": 200},
        },
    }}}}},
)
async def submit(
    request: Request, response: Response, db: Session = Depends(get_db),
    idempotency_key: Annotated[str | None, Header(max_length=200)] = None,
):
    content_type = request.headers.get("content-type", "")
    if content_type.split(";", 1)[0].lower().strip() != "multipart/form-data":
        raise HTTPException(415, "Le lot doit être transmis en multipart/form-data.")
    if idempotency_key is not None:
        idempotency_key = idempotency_key.strip()
        if not idempotency_key or not idempotency_key.isprintable():
            raise HTTPException(422, "Clé d'idempotence invalide.")

    bounded = _bounded_request(request)
    try:
        async with bounded.form(max_files=settings.BATCH_MAX_FILES, max_fields=2, max_part_size=4096) as form:
            files = form.getlist("files")
            if not files or not all(isinstance(upload, UploadFile) for upload in files):
                raise HTTPException(422, "Au moins un fichier est requis dans le champ files.")
            if sum(upload.size or 0 for upload in files) > settings.BATCH_MAX_TOTAL_BYTES:
                raise HTTPException(413, "La taille totale du lot est dépassée.")
            if set(form.keys()) - {"files", "document_type", "supplier"}:
                raise HTTPException(422, "Champ de lot inconnu.")
            try:
                document_type = DocumentType(form.get("document_type"))
            except ValueError:
                raise HTTPException(422, "Type de document invalide.") from None
            supplier_values = form.getlist("supplier")
            type_values = form.getlist("document_type")
            supplier = supplier_values[0].strip() if len(supplier_values) == 1 and isinstance(supplier_values[0], str) else ""
            if len(type_values) != 1 or not 1 <= len(supplier) <= 200 or "\x00" in supplier:
                raise HTTPException(422, "Le fournisseur et le type doivent être renseignés une fois.")
            batch_id, replayed = await batches.submit_batch(
                db, files, document_type=document_type, supplier=supplier, upload_dir=documents.UPLOAD_DIR,
                idempotency_key=idempotency_key,
            )
    except batches.BatchConflict as error:
        raise HTTPException(409, str(error)) from None
    except StarletteHTTPException as error:
        if error.status_code == 400 and (str(error.detail).startswith("Too many files.")
                                         or error.detail == "La taille totale du lot est dépassée."):
            raise HTTPException(413, "Le nombre de fichiers ou la taille du lot dépasse la limite.") from None
        raise
    except (OSError, SQLAlchemyError):
        raise HTTPException(500, "Impossible de stocker le lot.") from None

    summary = await run_in_threadpool(batches.read_batch, db, batch_id)
    response.headers["Location"] = str(request.url_for("batch_status", batch_id=batch_id))
    if replayed:
        response.status_code = 200
    elif not summary["job_count"]:
        response.status_code = 422
    return {**summary, "replayed": replayed}


@router.get("", summary="Derniers lots reçus, tous navigateurs confondus")
def list_batches(limit: Annotated[int, Query(ge=1, le=50)] = 20, offset: Annotated[int, Query(ge=0)] = 0, db: Session = Depends(get_db)):
    with db.begin():
        rows = db.execute(select(IngestionBatch.id, IngestionBatch.created_at, IngestionBatch.manifest)
                          .order_by(IngestionBatch.created_at.desc(), IngestionBatch.id.desc()).offset(offset).limit(limit)).all()
    return {"batches": [{"id": row.id, "created_at": row.created_at, "total": len(row.manifest),
                         "label": str(row.manifest[0].get("name", ""))[:100] if row.manifest else ""} for row in rows]}


@router.post("/inspect", summary="Proposer type et fournisseur avant import (rien n'est enregistré)")
async def inspect_files(request: Request, db: Session = Depends(get_db)):
    bounded = _bounded_request(request)
    try:
        async with bounded.form(max_files=10, max_fields=0) as form:
            files = form.getlist("files")
            if not files or not all(isinstance(upload, UploadFile) for upload in files):
                raise HTTPException(422, "Au moins un fichier est requis dans le champ files.")
            results = []
            for upload in files:
                entry = {"name": batches.display_name(upload.filename), "error": None, "duplicate_of": []}
                path = None
                try:
                    path = await store_upload(upload, documents.UPLOAD_DIR / ".inspection")
                    entry.update(await run_in_threadpool(intake_service.suggest, path))
                    entry["duplicate_of"] = await run_in_threadpool(intake_service.already_imported, db, path)
                except (InvalidDocument, UploadTooLarge) as error:
                    entry["error"] = str(error)
                finally:
                    if path is not None:
                        discard_upload(path)
                results.append(entry)
    except StarletteHTTPException as error:
        if error.status_code == 400:
            raise HTTPException(413, "Analyse limitée à 10 fichiers à la fois.") from None
        raise
    return {"files": results}


class Retry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    positions: list[int] | None = Field(default=None, max_length=100)


@router.post("/{batch_id}/retry", summary="Relancer les traitements en échec d'un lot (tous, ou ceux indiqués)")
def retry_batch(batch_id: UUID, body: Retry, db: Session = Depends(get_db)):
    if batches.read_batch(db, batch_id) is None:
        raise HTTPException(404, "Lot introuvable.")
    requeued = jobs.requeue_failed(db, batch_id, body.positions)
    return {"batch_id": batch_id, "requeued": requeued}


@router.get("/{batch_id}", summary="Consulter l'état d'un lot", name="batch_status")
def read_batch(batch_id: UUID, db: Session = Depends(get_db)):
    summary = batches.read_batch(db, batch_id)
    if summary is None:
        raise HTTPException(404, "Lot introuvable.")
    manifest = db.get(IngestionBatch, batch_id).manifest
    summary["rejected_count"] = sum("error" in item for item in manifest)
    summary["duplicate_count"] = sum("duplicate_of" in item and "error" not in item for item in manifest)
    return summary


@router.get("/{batch_id}/items", summary="Lister les éléments d'un lot")
def read_items(
    batch_id: UUID, db: Session = Depends(get_db),
    offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    page = batches.read_items(db, batch_id, offset=offset, limit=limit)
    if page is None:
        raise HTTPException(404, "Lot introuvable.")
    return page

