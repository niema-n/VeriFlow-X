"""Local ingestion worker. One OCR task per process, with recoverable leases."""

import argparse
import hashlib
import logging
import os
import signal
import time
from datetime import datetime, timezone
from pathlib import Path
from threading import Event, Thread
from uuid import uuid4

from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from backend.app.core.config import settings
from backend.app.db.database import SessionLocal
from backend.app.models.document import Document
from backend.app.models.extraction_result import ExtractionResult
from backend.app.schemas.document import DocumentType
from backend.app.services import document_analysis_service, ocr_engine_service, ocr_service
from backend.app.services import ingestion_job_service as jobs
from backend.app.services.document_file_service import (
    DEFAULT_UPLOAD_DIR, InvalidDocument, resolve_stored_file, validate_document_file,
)
from backend.app.services.field_extraction_service import extract_invoice_fields
from backend.app.services.field_verification_service import verify_extraction_fields
from backend.app.services import extraction_run_service
from backend.app.services.hybrid_extraction_service import extract_hybrid_document
from backend.app.services.invoice_persistence_service import RetryableInvoiceConflict, save_invoice_extraction
from backend.app.services.line_item_extraction_service import extract_line_items
from backend.app.services.procurement_extraction_service import extract_procurement_document


logger = logging.getLogger(__name__)


def _prepare(sessions, job, upload_dir):
    with sessions() as db:
        document = db.get(Document, job.document_id) if job.document_id is not None else None
        if document is None:
            raise InvalidDocument("Document associé absent.")
        filename, document_type = document.filename, document.document_type

    if job.document_type != document_type or document_type not in {kind.value for kind in DocumentType}:
        raise InvalidDocument("Type du document incompatible avec le job.")
    path = resolve_stored_file(upload_dir, filename)
    if job.content_sha256 is not None:
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != job.content_sha256:
                raise InvalidDocument("Le fichier associé a changé depuis son import.")
    validate_document_file(path)

    result = {"document_id": job.document_id, "document_type": document_type, "financial_approval": False}
    # Attente en file : horloges murales (import puis prise en charge) ; le traitement, lui, est mesuré en monotone.
    created = getattr(job, "created_at", None)
    wait_ms = None if created is None else max(0, round(
        (datetime.now(timezone.utc) - (created if created.tzinfo else created.replace(tzinfo=timezone.utc)))
        .total_seconds() * 1000))
    started, analysis = time.monotonic(), None
    if document_type == DocumentType.INVOICE:
        if settings.DOCUMENT_ENGINE == "p7":
            analysis = document_analysis_service.analyze_cached(path, Path(upload_dir) / ".analyse")
            extraction, fields = analysis["extraction"], analysis["fields"]
            if analysis["table"] is not None:
                result["line_items_preview"] = analysis["table"]
        else:
            extraction = extract_hybrid_document(path)
            fields = verify_extraction_fields(extract_invoice_fields(extraction["text"]), extraction)
            if path.suffix.lower() == ".pdf":
                result["line_items_preview"] = extract_line_items(path)
        result.update(page_count=extraction["page_count"], requires_review=fields["requires_review"])

        run = extraction_run_service.build_run(
            path, extraction=extraction, analysis=analysis, wait_ms=wait_ms,
            duration_ms=round((time.monotonic() - started) * 1000))

        def persist(db):
            save_invoice_extraction(db, job.document_id, extraction, fields, ocr_run=run)

        return result, persist

    if path.suffix.lower() == ".pdf":
        fields = extract_procurement_document(path, document_type)
        result.update(page_count=fields["page_count"], requires_review=fields["requires_review"],
                      procurement_status=fields["status"])
        extracted_text = None
        method = fields["method"]
    else:
        extraction = extract_hybrid_document(path)
        extracted_text, method = extraction["text"], extraction["extraction_mode"]
        fields = {"warnings": ["L'extraction structurée des commandes et livraisons requiert un PDF natif."],
                  "requires_review": True}
        result.update(page_count=extraction["page_count"], requires_review=True)

    def persist(db):
        db.add(ExtractionResult(document_id=job.document_id, extraction_method=method,
                                extracted_text=extracted_text, extracted_fields=fields,
                                warnings=fields.get("warnings", [])))

    return result, persist


def _heartbeat(sessions, job, lease_seconds, done, lease_lost):
    while not done.wait(lease_seconds / 3):
        try:
            with sessions() as db:
                jobs.renew_lease(db, job.id, job.worker_id, job.lease_token, lease_seconds=lease_seconds)
        except Exception:
            lease_lost.set()
            logger.warning("Renouvellement indisponible pour le job %s.", job.id)
            return


def _report_failure(sessions, job, error, *, retryable):
    try:
        with sessions() as db:
            jobs.fail_job(db, job.id, job.worker_id, job.lease_token, error=error, retryable=retryable)
    except jobs.InvalidJobTransition:
        logger.info("Échec ignoré après perte du bail du job %s.", job.id)


def process_one(sessions, *, worker_id, upload_dir, stop=None, lease_seconds=60) -> bool:
    """Recover expired work and process at most one job. Return whether a job was claimed."""
    if stop is not None and stop.is_set():
        return False
    with sessions() as db:
        jobs.recover_expired_jobs(db)
        if stop is not None and stop.is_set():
            return False
        job = jobs.claim_job(db, worker_id, lease_seconds=lease_seconds)
    if job is None:
        return False

    done, lease_lost = Event(), Event()
    heartbeat = Thread(target=_heartbeat, args=(sessions, job, lease_seconds, done, lease_lost), daemon=True)
    heartbeat.start()
    failure = None
    try:
        result, persist = _prepare(sessions, job, upload_dir)
    except (InvalidDocument, FileNotFoundError) as error:
        failure = (str(error), False)
    except Exception:
        failure = ("Échec technique de l'extraction.", True)
    finally:
        done.set()
        heartbeat.join(timeout=lease_seconds)
    if heartbeat.is_alive() or lease_lost.is_set():
        # The reservation expires naturally. A delayed result must never be published.
        return True
    if failure is not None:
        message, retryable = failure
        _report_failure(sessions, job, message, retryable=retryable)
        return True

    try:
        with sessions() as db:
            jobs.complete_job(db, job.id, worker_id, job.lease_token, result=result, persist=persist)
    except jobs.InvalidJobTransition:
        logger.info("Résultat ignoré après perte du bail du job %s.", job.id)
    except (RetryableInvoiceConflict, DBAPIError):
        _report_failure(sessions, job, "Persistance indisponible ou concurrente.", retryable=True)
    except ValueError:
        _report_failure(sessions, job, "Persistance refusée par les règles documentaires.", retryable=False)
    except Exception:
        _report_failure(sessions, job, "Échec technique de la persistance.", retryable=True)
    return True


def run_worker(sessions, *, worker_id, upload_dir, stop, lease_seconds=60, poll_seconds=1.0):
    """Process sequentially. Shutdown drains the current job and stops claiming new ones."""
    from backend.app.security.heartbeat import beat

    while not stop.is_set():
        beat(sessions, "worker", worker_id.split("-")[0] + "-" + str(os.getpid()))
        try:
            if process_one(sessions, worker_id=worker_id, upload_dir=upload_dir, stop=stop,
                           lease_seconds=lease_seconds):
                continue
        except SQLAlchemyError:
            logger.warning("Base temporairement indisponible pour le worker.")
        stop.wait(poll_seconds)


def _preload_ocr_model():
    """Le premier document n'attend pas le chargement du modèle de repli (mesuré : 26 s)."""
    if settings.DOCUMENT_ENGINE != "p7" or ocr_engine_service.policy() == "tesseract" \
            or os.environ.get("OCR_PRELOAD", "1") != "1":
        return

    def load():
        try:
            ocr_service.get_ocr_reader()
        except Exception:
            logger.warning("Préchargement du modèle OCR impossible : il sera chargé au premier besoin.")

    Thread(target=load, daemon=True).start()


def main():
    parser = argparse.ArgumentParser(description="Worker local d'ingestion VeriFlow X")
    parser.add_argument("--lease-seconds", type=int, default=60)
    args = parser.parse_args()
    if not 1 <= args.lease_seconds <= 2**31 - 1:
        parser.error("--lease-seconds doit être compris entre 1 et 2147483647.")
    stop = Event()

    def stop_claiming(_signal, _frame):
        stop.set()

    signal.signal(signal.SIGINT, stop_claiming)
    signal.signal(signal.SIGTERM, stop_claiming)
    _preload_ocr_model()
    run_worker(SessionLocal, worker_id=f"worker-{os.getpid()}-{uuid4().hex}",
               upload_dir=settings.UPLOAD_DIR or DEFAULT_UPLOAD_DIR, stop=stop, lease_seconds=args.lease_seconds)


if __name__ == "__main__":
    main()

