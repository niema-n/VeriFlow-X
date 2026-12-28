
import logging
import time
from typing import Literal
from datetime import date
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, PlainTextResponse
from sqlalchemy.orm import Session

from sqlalchemy import select
from backend.app.core.config import settings
from backend.app.models.invoice import Invoice
from backend.app.services.invoice_persistence_service import save_invoice_extraction
from backend.app.db.database import get_db
from backend.app.schemas.document import DocumentCreate, DocumentResponse, DocumentType
from backend.app.services import capture_original_service, document_analysis_service, document_search_service, document_service, extraction_run_service
from backend.app.services.document_file_service import (
    DEFAULT_UPLOAD_DIR,
    MAX_FILE_SIZE,
    MEDIA_TYPES,
    InvalidDocument,
    UploadTooLarge,
    discard_upload,
    resolve_stored_file,
    store_upload,
    upload_extension,
)
from backend.app.services.field_extraction_service import extract_invoice_fields
from backend.app.services.field_verification_service import verify_extraction_fields
from backend.app.services.hybrid_extraction_service import extract_hybrid_document
from backend.app.services.line_item_extraction_service import extract_line_items
from backend.app.services.ocr_service import extract_document_ocr as extract_ocr
from backend.app.services.pdf_extraction_service import extract_pdf_text


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/documents", tags=["Documents"])
# Configurable par environnement ; à défaut, uploads/ du projet, indépendamment du répertoire courant.
UPLOAD_DIR = settings.UPLOAD_DIR or DEFAULT_UPLOAD_DIR


def _get_document(db: Session, document_id: int):
    document = document_service.get_document(db, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document introuvable.")
    return document


def _file_path(document) -> Path:
    try:
        return resolve_stored_file(UPLOAD_DIR, document.filename)
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None


def _p7_analysis(file_path: Path) -> dict:
    """Analyse P7 mémorisée par empreinte de fichier : la consulter à nouveau ne relance pas l'OCR."""
    return document_analysis_service.analyze_cached(file_path, UPLOAD_DIR / ".analyse")


def _extraction_response(document, extraction: dict) -> dict:
    return {
        "document_id": document.id,
        "filename": document.filename,
        "document_type": document.document_type,
        "supplier": document.supplier,
        "extraction": extraction,
    }


@router.post(
    "/upload",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Importer un PDF, JPG, JPEG ou PNG (10 Mo maximum)",
    responses={400: {"description": "Fichier vide, invalide ou format interdit"},
               413: {"description": "Fichier de plus de 10 Mo"},
               500: {"description": "Échec du stockage ou de l'enregistrement"}},
)
async def upload_document(
    file: UploadFile = File(..., description="PDF, JPG, JPEG ou PNG ; 10 Mo maximum."),
    document_type: DocumentType = Form(...),
    supplier: str = Form(..., max_length=200),
    db: Session = Depends(get_db),
):
    file_path = None
    try:
        upload_extension(file.filename)
        if not supplier.strip():
            raise HTTPException(422, "Le fournisseur est obligatoire.")

        file_path = await store_upload(file, UPLOAD_DIR)
        document_data = DocumentCreate(
            filename=file_path.name,
            document_type=document_type,
            supplier=supplier.strip(),
        )
        return await run_in_threadpool(document_service.create_document, db, document_data)
    except Exception as error:
        try:
            db.rollback()
        except Exception:
            logger.error("Échec de l'annulation de l'importation en base.")
        if file_path is not None:
            discard_upload(file_path)
        if isinstance(error, HTTPException):
            raise
        if isinstance(error, UploadTooLarge):
            raise HTTPException(413, str(error)) from None
        if isinstance(error, InvalidDocument):
            raise HTTPException(400, str(error)) from None
        # Ne pas transmettre les détails du pilote SQL, du stockage ou de l'OCR.
        raise HTTPException(500, "Impossible d'enregistrer le document.") from None
    finally:
        await file.close()


@router.post("/", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
def create_document(document: DocumentCreate, db: Session = Depends(get_db)):
    return document_service.create_document(db, document)


@router.get("/", response_model=list[DocumentResponse])
def list_documents(db: Session = Depends(get_db)):
    return document_service.list_documents(db)


@router.get("/search", summary="Liste paginée : recherche, filtres et tri exécutés par la base")
def search_documents(
    q: str = Query("", max_length=200), type: str = Query("", pattern="^(|invoice|purchase_order|delivery_note)$"),
    supplier: str = Query("", max_length=200), currency: str = Query("", pattern="^(|[A-Z]{3})$"),
    status: str = Query("", pattern="^(|pending|approved|rejected)$"), review: str = Query("", pattern="^(|0|1)$"),
    source: str = Query("", pattern="^(|native|ocr|mixed|unknown)$"), engine: str = Query("", max_length=40),
    anomalies: str = Query("", pattern="^(|0|1)$"), date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"), offset_minutes: int = Query(0, ge=-900, le=900),
    sort: str = Query("recent", pattern="^(recent|oldest|supplier|total|anomalies)$"),
    page: int = Query(1, ge=1, le=1_000_000), size: int = Query(10, ge=1, le=50), facets: bool = Query(True),
    db: Session = Depends(get_db),
):
    filters = {"q": q.strip(), "type": type, "supplier": supplier, "currency": currency, "status": status,
               "review": review, "source": source, "engine": engine, "anomalies": anomalies, "date_from": date_from,
               "date_to": date_to, "offset_minutes": offset_minutes}
    return document_search_service.search(db, filters, sort, page, size, facets)


@router.get("/{document_id}", response_model=DocumentResponse)
def get_document(document_id: int, db: Session = Depends(get_db)):
    return _get_document(db, document_id)


@router.get("/{document_id}/extract", summary="Extraction automatique PDF, JPG, JPEG et PNG")
def extract_document_hybrid(document_id: int, db: Session = Depends(get_db)):
    document = _get_document(db, document_id)
    file_path = _file_path(document)
    stored = extraction_run_service.stored_extraction(db, document.id)
    if stored is not None:  # déjà analysé : consulter ne relance aucun OCR (« /ocr » reste l'OCR forcé explicite)
        return _extraction_response(document, stored)
    try:
        result = extract_hybrid_document(file_path)
    except Exception:
        raise HTTPException(422, "Impossible d'extraire le contenu du document.") from None
    return _extraction_response(document, result)


@router.get("/{document_id}/fields", summary="Champs de facture depuis un PDF ou une image")
def get_document_fields(document_id: int, db: Session = Depends(get_db)):
    document = _get_document(db, document_id)
    file_path = _file_path(document)
    try:
        if settings.DOCUMENT_ENGINE == "p7":
            analysis = _p7_analysis(file_path)
            extraction, fields = analysis["extraction"], analysis["fields"]
        else:
            extraction = extract_hybrid_document(file_path)
            # P1.5 : garde-fous ajoutés après l'extraction, sans modifier l'extracteur.
            fields = verify_extraction_fields(extract_invoice_fields(extraction["text"]), extraction)
    except Exception:
        raise HTTPException(422, "Impossible d'extraire les champs du document.") from None
    response = _extraction_response(document, extraction)
    response["fields"] = fields
    return response


@router.get(
    "/{document_id}/line-items",
    summary="Prévisualiser les lignes d'articles d'une facture PDF à texte natif (lecture seule)",
    responses={415: {"description": "Document non PDF : OCR non pris en charge pour les lignes"},
               422: {"description": "Document non facture ou illisible"}},
)
def preview_invoice_line_items(document_id: int, db: Session = Depends(get_db)):
    # Lecture seule : aucune écriture en base, aucune modification d'une facture enregistrée.
    document = _get_document(db, document_id)
    if document.document_type != DocumentType.INVOICE.value:
        raise HTTPException(422, "Cette opération est réservée aux factures.")
    file_path = _file_path(document)
    is_pdf = file_path.suffix.lower() == ".pdf"
    if not is_pdf and settings.DOCUMENT_ENGINE != "p7":
        raise HTTPException(
            415, "L'extraction des lignes accepte uniquement les PDF à texte natif (OCR non pris en charge).")
    try:
        result = None
        if settings.DOCUMENT_ENGINE == "p7":
            analysis = _p7_analysis(file_path)
            if analysis["extraction"]["ocr_pages"]:
                result = analysis["table"]  # proposition OCR : jamais enregistrée ni rapprochée
        if result is None:
            result = extract_line_items(file_path)
    except Exception:
        logger.error("Échec de l'extraction des lignes du document %s.", document_id)
        raise HTTPException(422, "Impossible d'extraire les lignes du document.") from None
    return _extraction_response(document, result)


@router.get("/{document_id}/ocr", summary="OCR forcé sur PDF, JPG, JPEG et PNG")
def extract_document_ocr(document_id: int, db: Session = Depends(get_db)):
    document = _get_document(db, document_id)
    file_path = _file_path(document)
    try:
        result = extract_ocr(file_path)
    except Exception:
        raise HTTPException(422, "Impossible de traiter le document par OCR.") from None
    return _extraction_response(document, result)


@router.get(
    "/{document_id}/saved-fields",
    summary="Consulter les données financières enregistrées",
)
def get_saved_invoice_fields(
    document_id: int,
    db: Session = Depends(get_db),
):
    # Vérifier que le document existe
    document = _get_document(db, document_id)

    # Rechercher la facture enregistrée
    invoice = db.scalar(
        select(Invoice).where(
            Invoice.document_id == document_id
        )
    )

    if invoice is None:
        raise HTTPException(
            status_code=404,
            detail="Aucune analyse enregistrée pour cette facture.",
        )

    # Convertir Decimal en chaînes pour préserver
    # la précision des montants financiers.
    def amount(value):
        return str(value) if value is not None else None

    return {
        "document_id": document.id,
        "invoice_id": invoice.id,
        "invoice_number": invoice.invoice_number,
        "invoice_date": (
            invoice.invoice_date.isoformat()
            if invoice.invoice_date else None
        ),
        "supplier": invoice.supplier_name,
        "customer": invoice.customer_name,
        "subtotal_ht": amount(invoice.subtotal_ht),
        "vat_amount": amount(invoice.vat_amount),
        "total_ttc": amount(invoice.total_ttc),
        "currency": invoice.currency,
        "requires_review": invoice.requires_review,
        "validation_status": invoice.validation_status,
        "source": "postgresql",
    }


@router.post(
    "/{document_id}/analyze-and-save",
    summary="Analyser une facture et sauvegarder ses données",
)
def analyze_and_save_document(
    document_id: int,
    db: Session = Depends(get_db),
):
    # 1. Récupérer les métadonnées du document
    document = _get_document(db, document_id)

    # 2. Vérifier qu'il s'agit d'une facture
    if document.document_type != DocumentType.INVOICE.value:
        raise HTTPException(
            status_code=422,
            detail="Cette opération est réservée aux factures."
        )

    # 3. Récupérer le fichier de manière sécurisée
    file_path = _file_path(document)

    # 4. Extraire le texte (PDF numérique ou OCR)
    started = time.monotonic()
    analysis = None
    try:
        if settings.DOCUMENT_ENGINE == "p7":
            analysis = _p7_analysis(file_path)
            extraction = analysis["extraction"]
        else:
            extraction = extract_hybrid_document(file_path)
    except Exception:
        logger.exception(
            "Échec de l'extraction du document %s",
            document_id
        )
        raise HTTPException(
            status_code=422,
            detail="Impossible d'extraire le document."
        ) from None

    # 5. Extraire les champs financiers
    try:
        if analysis is not None:
            fields = analysis["fields"]
        else:
            fields = extract_invoice_fields(
                extraction.get("text", "")
            )
            # P1.5 : une valeur retenue est enregistrée à NULL, sa valeur brute reste
            # tracée dans extraction_results.extracted_fields["verification"].
            fields = verify_extraction_fields(fields, extraction)
    except Exception:
        logger.exception(
            "Échec de l'analyse du document %s",
            document_id
        )
        raise HTTPException(
            status_code=422,
            detail="Impossible d'analyser les champs financiers."
        ) from None

    run = extraction_run_service.build_run(
        file_path, extraction=extraction, analysis=analysis,
        duration_ms=round((time.monotonic() - started) * 1000))

    # 6. Enregistrer les données dans PostgreSQL
    try:
        invoice = save_invoice_extraction(
            db=db,
            document_id=document.id,
            extraction=extraction,
            fields=fields,
            ocr_run=run,
        )
    except ValueError as error:
        raise HTTPException(
            status_code=409,
            detail=str(error)
        ) from None
    except Exception:
        logger.exception(
            "Échec de la sauvegarde du document %s",
            document_id
        )
        raise HTTPException(
            status_code=500,
            detail="Impossible de sauvegarder les données."
        ) from None

    # 7. Retourner le résultat de la sauvegarde
    return {
        "message": "Données enregistrées avec succès",
        "document_id": document.id,
        "invoice_id": invoice.id,
        "invoice_number": invoice.invoice_number,
        "subtotal_ht": (
            str(invoice.subtotal_ht)
            if invoice.subtotal_ht is not None else None
        ),
        "vat_amount": (
            str(invoice.vat_amount)
            if invoice.vat_amount is not None else None
        ),
        "total_ttc": (
            str(invoice.total_ttc)
            if invoice.total_ttc is not None else None
        ),
        "currency": invoice.currency,
        "requires_review": invoice.requires_review,
        "validation_status": invoice.validation_status,
    }



@router.get("/{document_id}/text", summary="Texte natif des PDF uniquement (sans OCR)")
def get_document_text(document_id: int, db: Session = Depends(get_db)):
    document = _get_document(db, document_id)
    file_path = _file_path(document)
    if file_path.suffix.lower() != ".pdf":
        raise HTTPException(415, "La route /text accepte uniquement les PDF. Utilisez /extract ou /ocr.")
    try:
        result = extract_pdf_text(file_path)
    except Exception:
        raise HTTPException(422, "Impossible de lire ce PDF.") from None
    return _extraction_response(document, result)


@router.get("/{document_id}/download", summary="Télécharger un PDF, JPG, JPEG ou PNG")
def download_document(document_id: int, db: Session = Depends(get_db)):
    document = _get_document(db, document_id)
    file_path = _file_path(document)
    return FileResponse(
        path=file_path,
        media_type=MEDIA_TYPES[file_path.suffix.lower()],
        filename=document.filename,
    )


@router.post("/{document_id}/capture-original", status_code=201,
             summary="Conserver l'image d'origine d'une capture (une seule fois, jamais relue par l'OCR)")
async def keep_capture_original(
    document_id: int, request: Request, file: UploadFile = File(...), source: str = Form(..., max_length=10),
    corners: str | None = Form(None, max_length=400), full_resolution: bool = Form(False), db: Session = Depends(get_db),
):
    _get_document(db, document_id)
    if not await run_in_threadpool(capture_original_service.is_capture, db, document_id):
        raise HTTPException(409, "Ce document ne provient pas d'une capture.")
    if capture_original_service.read(UPLOAD_DIR, document_id) is not None:
        raise HTTPException(409, "L'original de ce document est déjà enregistré.")
    path = None
    try:
        points = capture_original_service.parse_corners(corners)
        path = await store_upload(file, UPLOAD_DIR / capture_original_service.FOLDER)
        principal = getattr(request.state, "principal", None)
        return await run_in_threadpool(
            capture_original_service.keep, UPLOAD_DIR, document_id, path, source=source, corners=points,
            full_resolution=full_resolution, recorded_by=getattr(principal, "username", None) or "?")
    except capture_original_service.AlreadyStored as error:
        raise HTTPException(409, str(error)) from None
    except UploadTooLarge as error:
        raise HTTPException(413, str(error)) from None
    except InvalidDocument as error:
        raise HTTPException(422, str(error)) from None
    finally:
        if path is not None and path.exists() and not path.stem.isdigit():
            discard_upload(path)


@router.get("/{document_id}/capture-provenance", summary="Provenance d'une capture : source, dimensions, coins")
def get_capture_provenance(document_id: int, db: Session = Depends(get_db)):
    _get_document(db, document_id)
    return {"document_id": document_id, "capture": capture_original_service.read(UPLOAD_DIR, document_id)}


@router.get("/{document_id}/capture-original", summary="Télécharger l'image d'origine d'une capture")
def get_capture_original(document_id: int, db: Session = Depends(get_db)):
    _get_document(db, document_id)
    record = capture_original_service.read(UPLOAD_DIR, document_id)
    path = record and capture_original_service.stored_file(UPLOAD_DIR, record)
    if not path:
        raise HTTPException(404, "Aucune image d'origine conservée pour ce document.")
    return FileResponse(path=path, media_type=MEDIA_TYPES[path.suffix.lower()], filename=f"original-{document_id}{path.suffix}")


@router.get("/{document_id}/text-provenance", summary="Texte, preuves et métadonnées enregistrés (aucun OCR)")
def get_text_provenance(document_id: int, run_id: int | None = None, db: Session = Depends(get_db)):
    _get_document(db, document_id)
    result = extraction_run_service.provenance(db, document_id, run_id)
    if result is None:
        raise HTTPException(404, "Exécution introuvable pour ce document.")
    return result


@router.get("/{document_id}/text-provenance/export", summary="Export TXT (UTF-8) du texte enregistré",
            response_class=PlainTextResponse)
def export_document_text(document_id: int, variant: Literal["raw", "normalized"] = "raw",
                         run_id: int | None = None, db: Session = Depends(get_db)):
    _get_document(db, document_id)
    result = extraction_run_service.provenance(db, document_id, run_id)
    run = (result or {}).get("run")
    text = (run or {}).get("raw_text" if variant == "raw" else "normalized_text")
    if not text:
        raise HTTPException(404, "Aucun texte enregistré pour cette variante.")
    name = f"document-{document_id}-execution-{run['id']}-{variant}.txt"
    return PlainTextResponse(text, media_type="text/plain; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/{document_id}/reextract", status_code=202,
             summary="Réextraction explicite avec un moteur OCR (asynchrone, facture inchangée)")
def reextract_document(document_id: int, engine: Literal["tesseract", "easyocr"], background: BackgroundTasks,
                       db: Session = Depends(get_db)):
    document = _get_document(db, document_id)
    if document.document_type != DocumentType.INVOICE.value:
        raise HTTPException(422, "Cette opération est réservée aux factures.")
    file_path = _file_path(document)
    try:
        row = extraction_run_service.start_reextraction(db, document.id, file_path, engine)
    except document_analysis_service.EngineNotApplicable as error:
        raise HTTPException(422, str(error)) from None
    except extraction_run_service.ReextractionBusy as error:
        raise HTTPException(409, str(error)) from None
    except Exception:
        db.rollback()
        logger.exception("Échec de la réextraction du document %s", document_id)
        raise HTTPException(500, "Impossible d'enregistrer la réextraction.") from None
    background.add_task(extraction_run_service.finish_reextraction, db.get_bind(), row.id, file_path, engine)
    return {"document_id": document.id, "run_id": row.id, "status": "running", "duration_ms": None,
            "invoice_modified": False}

