from ipaddress import ip_address
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.db.database import get_db
from pydantic import BaseModel, ConfigDict, Field

from backend.app.security import audit
from backend.app.services import export_service
from backend.app.security.deps import actor_name, client_ip, current_principal
from backend.app.schemas.invoice_correction import (
    InvoiceCorrectionRequest, InvoiceCorrectionResponse, SupplierResolutionRequest,
)
from backend.app.schemas.invoice_validation import InvoiceDecisionRequest, InvoiceDecisionResponse
from backend.app.services.invoice_correction_service import (
    InvoiceCorrectionConflict, InvoiceCorrectionInvalid, InvoiceNotFound, correct_invoice, correct_invoice_fields, resolve_supplier,
)
from backend.app.services import anomaly_service
from backend.app.services.invoice_validation_service import (
    InvoiceApprovalBlocked, InvoiceDecisionConflict, decide_invoice,
)


def _is_loopback(host: str) -> bool:
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def require_local_corrections(request: Request) -> None:
    hostname = request.url.hostname or ""
    local_host = hostname == "localhost" or _is_loopback(hostname)
    origin = request.headers.get("origin")
    try:
        same_origin = origin is None or (
            urlsplit(origin).scheme == request.url.scheme
            and urlsplit(origin).netloc.lower() == request.headers.get("host", "").lower()
        )
    except ValueError:
        same_origin = False
    if (
        settings.APP_ENV != "local"
        or not settings.ENABLE_LOCAL_INVOICE_CORRECTIONS
        or request.client is None
        or not _is_loopback(request.client.host)
        or not local_host
        or not same_origin
        or any(name in request.headers for name in ("forwarded", "x-forwarded-for", "x-forwarded-host"))
    ):
        raise HTTPException(404, "Route indisponible.")


router = APIRouter(
    prefix="/invoices", tags=["Corrections locales"],
    dependencies=[Depends(require_local_corrections)],
)


@router.get("", summary="Lister les factures structurées (flux de lecture de l'interface ; l'export téléchargeable est /exports, audité)")
def list_invoices(status: str | None = Query(None), limit: int = Query(1000, ge=1, le=5000), db: Session = Depends(get_db)):
    try:
        records = export_service.build_records(db, status=status, limit=limit)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return JSONResponse(export_service.to_json_document(records), headers={"Cache-Control": "no-store"})


@router.patch(
    "/{invoice_id}/correct", response_model=InvoiceCorrectionResponse,
    summary="Corriger une facture pending (développement local uniquement)",
    responses={404: {"description": "Facture absente ou route désactivée"},
               409: {"description": "Statut interdit ou modification concurrente"},
               422: {"description": "Correction invalide"},
               500: {"description": "Échec de la transaction"}},
)
def correct_invoice_endpoint(
    correction: InvoiceCorrectionRequest,
    http: Request,
    invoice_id: int = Path(..., gt=0, le=9223372036854775807),
    db: Session = Depends(get_db),
):
    who = current_principal(http)
    try:
        result = correct_invoice(db, invoice_id, correction, actor=actor_name(http))
        audit.record(db, "invoice.correct", "success", actor=who, resource_type="invoice", resource_id=invoice_id,
                     detail={"field": correction.field_name}, client_ip=client_ip(http))
        return result
    except InvoiceNotFound as error:
        raise HTTPException(404, str(error)) from None
    except InvoiceCorrectionConflict as error:
        audit.record(db, "invoice.correct", "conflict", actor=who, resource_type="invoice", resource_id=invoice_id, client_ip=client_ip(http))
        raise HTTPException(409, str(error)) from None
    except InvoiceCorrectionInvalid as error:
        raise HTTPException(422, str(error)) from None
    except ValueError:
        raise HTTPException(422, "Valeur de correction invalide.") from None
    except Exception:
        raise HTTPException(500, "Impossible d'enregistrer la correction.") from None


class BatchCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    changes: dict[str, str | None] = Field(min_length=1, max_length=8)
    expected: dict[str, str | None] = Field(default_factory=dict, max_length=8)
    reason: str = Field(min_length=1, max_length=2000)


@router.patch("/{invoice_id}/corrections", summary="Corriger plusieurs champs en une seule transaction")
def correct_invoice_fields_endpoint(body: BatchCorrection, http: Request,
                                    invoice_id: int = Path(..., gt=0, le=9223372036854775807),
                                    db: Session = Depends(get_db)):
    who = current_principal(http)
    try:
        items = [InvoiceCorrectionRequest(field_name=field, new_value=value, reason=body.reason,
                                          **({"expected_value": body.expected[field]} if field in body.expected else {}))
                 for field, value in body.changes.items()]
    except ValueError:
        raise HTTPException(422, "Valeur de correction invalide : aucune modification.") from None
    try:
        result = correct_invoice_fields(db, invoice_id, items, actor=actor_name(http))
        audit.record(db, "invoice.correct", "success", actor=who, resource_type="invoice", resource_id=invoice_id,
                     detail={"field": ",".join(result["changed"])}, client_ip=client_ip(http))
        return result
    except InvoiceNotFound as error:
        raise HTTPException(404, str(error)) from None
    except InvoiceCorrectionInvalid as error:
        raise HTTPException(422, str(error)) from None
    except InvoiceCorrectionConflict as error:
        audit.record(db, "invoice.correct", "conflict", actor=who, resource_type="invoice", resource_id=invoice_id,
                     client_ip=client_ip(http))
        raise HTTPException(409, str(error)) from None


@router.post("/{invoice_id}/supplier-resolution", response_model=InvoiceCorrectionResponse,
             summary="Trancher une divergence de fournisseur (motivé, historisé, audité)",
             responses={404: {"description": "Facture absente"}, 409: {"description": "Statut interdit ou valeur absente"}})
def resolve_supplier_endpoint(
    body: SupplierResolutionRequest,
    http: Request,
    invoice_id: int = Path(..., gt=0, le=9223372036854775807),
    db: Session = Depends(get_db),
):
    who = current_principal(http)
    try:
        result = resolve_supplier(db, invoice_id, body.choice, body.value, body.reason, actor=actor_name(http))
    except ValueError:
        raise HTTPException(422, "Nom de fournisseur invalide : aucune modification.") from None
    except InvoiceNotFound as error:
        raise HTTPException(404, str(error)) from None
    except InvoiceCorrectionConflict as error:
        audit.record(db, "invoice.correct", "conflict", actor=who, resource_type="invoice", resource_id=invoice_id,
                     client_ip=client_ip(http))
        raise HTTPException(409, str(error)) from None
    audit.record(db, "invoice.correct", "success", actor=who, resource_type="invoice", resource_id=invoice_id,
                 detail={"field": "supplier_name", "choice": body.choice}, client_ip=client_ip(http))
    return result


class Acceptance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=500)
    reason: str = Field(min_length=3, max_length=2000)


@router.post("/{invoice_id}/anomalies/accept", summary="Accepter une anomalie active (justifié, historisé, audité)",
             responses={403: {"description": "Séparation des tâches"}, 404: {"description": "Facture absente"},
                        409: {"description": "Anomalie inactive ou facture décidée"}})
def accept_anomaly_endpoint(body: Acceptance, http: Request,
                            invoice_id: int = Path(..., gt=0, le=9223372036854775807),
                            db: Session = Depends(get_db)):
    who = current_principal(http)
    try:
        result = anomaly_service.accept(db, invoice_id, body.message, body.reason, actor_name(http),
                                        settings.APPROVAL_FOUR_EYES)
    except anomaly_service.AcceptanceRefused as error:
        db.rollback()
        audit.record(db, "invoice.anomaly_accept", "blocked", actor=who, resource_type="invoice",
                     resource_id=invoice_id, client_ip=client_ip(http))
        raise HTTPException(error.status, str(error)) from None
    audit.record(db, "invoice.anomaly_accept", "success", actor=who, resource_type="invoice", resource_id=invoice_id,
                 client_ip=client_ip(http))
    return result


def _decide(db: Session, invoice_id: int, decision, request: InvoiceDecisionRequest, http: Request):
    who = current_principal(http)
    action = "invoice.approve" if decision == "approved" else "invoice.reject"
    try:
        result = decide_invoice(db, invoice_id, decision, request, actor=actor_name(http), four_eyes=settings.APPROVAL_FOUR_EYES)
        audit.record(db, action, "success", actor=who, resource_type="invoice", resource_id=invoice_id, client_ip=client_ip(http))
        return result
    except InvoiceNotFound as error:
        raise HTTPException(404, str(error)) from None
    except InvoiceDecisionConflict as error:
        audit.record(db, action, "conflict", actor=who, resource_type="invoice", resource_id=invoice_id, client_ip=client_ip(http))
        raise HTTPException(409, str(error)) from None
    except InvoiceApprovalBlocked as error:
        audit.record(db, action, "blocked", actor=who, resource_type="invoice", resource_id=invoice_id, client_ip=client_ip(http))
        raise HTTPException(422, str(error)) from None
    except Exception:
        raise HTTPException(500, "Impossible d'enregistrer la décision.") from None


DECISION_RESPONSES = {
    404: {"description": "Facture absente ou route désactivée"},
    409: {"description": "Décision déjà prise ou modification concurrente"},
    422: {"description": "Motif invalide ou approbation bloquée"},
    500: {"description": "Échec de la transaction"},
}


@router.post("/{invoice_id}/approve", response_model=InvoiceDecisionResponse,
             summary="Approuver une facture pending (local uniquement)", responses=DECISION_RESPONSES)
def approve_invoice(
    decision: InvoiceDecisionRequest,
    http: Request,
    invoice_id: int = Path(..., gt=0, le=9223372036854775807),
    db: Session = Depends(get_db),
):
    return _decide(db, invoice_id, "approved", decision, http)


@router.post("/{invoice_id}/reject", response_model=InvoiceDecisionResponse,
             summary="Rejeter une facture pending avec motif (local uniquement)", responses=DECISION_RESPONSES)
def reject_invoice(
    decision: InvoiceDecisionRequest,
    http: Request,
    invoice_id: int = Path(..., gt=0, le=9223372036854775807),
    db: Session = Depends(get_db),
):
    return _decide(db, invoice_id, "rejected", decision, http)
