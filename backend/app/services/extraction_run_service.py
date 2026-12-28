"""P7.B19–B31 — exécutions d'extraction : enregistrement des métadonnées OCR et relecture sans nouvel OCR.

Tout est conservé dans extraction_results. Une « réextraction » (run_kind=reextraction) est un essai consultable :
elle ne modifie jamais la facture et n'est pas lue par l'approbation ni par l'export.
"""

import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.extraction_result import ExtractionResult
from backend.app.models.ingestion_job import IngestionJob
from backend.app.models.invoice import Invoice
from backend.app.models.invoice_correction import InvoiceCorrection
from backend.app.services import document_analysis_service, document_representation as representation
from backend.app.services.value_location import AMOUNTS, locate

ANALYSIS, REEXTRACTION = "analysis", "reextraction"
FIELDS = ("invoice_number", "invoice_date", "supplier", "customer", "subtotal_ht", "vat_amount", "total_ttc",
          "currency")
CORRECTION_NAMES = {"supplier_name": "supplier", "customer_name": "customer"}
STATE_LABELS = {"corrected": "Corrigé manuellement", "corroborated": "Extrait et corroboré", "extracted": "Extrait",
                "absent": "Non détecté", "ambiguous": "Ambigu", "invalid": "Détecté mais invalide", "unreliable": "Illisible ou non fiable",
                "not_applicable": "Non applicable (exonération mentionnée)"}
AMBIGUOUS = ("conflict", "disagree", "ambiguous", "multiple", "shared_with", "same_supplier")
INVALID = ("implausible", "invalid", "negative", "mismatch", "contradicted", "inconsistent", "unsupported")


class ReextractionBusy(ValueError):
    pass


def document_sha256(file_path: Path) -> str:
    with file_path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build_run(file_path: Path, *, extraction: dict, analysis: dict | None = None, duration_ms: int | None = None,
              wait_ms: int | None = None, requested_engine: str | None = None, error: str | None = None) -> dict:
    """Métadonnées d'une exécution. Ce qui n'a pas été mesuré reste nul : rien n'est reconstitué après coup."""
    meta = (analysis or {}).get("analysis") or {}
    traces = {page["page_number"]: page for page in extraction.get("pages") or []}
    pages = []
    for page in meta.get("representation") or []:
        trace = traces.get(page["number"], {})
        pages.append({
            "number": page["number"], "method": page["method"],
            "engine": trace.get("ocr_engine"), "engine_version": page.get("engine_version"),
            "engine_reason": trace.get("ocr_engine_reason"), "mean_score": page.get("mean_conf"),
            "preprocessing": page.get("transform") or {}, "timings": page.get("timings") or {},
            "lines": [[{"text": word["text"], "score": word["conf"], "area": representation.to_source(page, word["box"])}
                       for word in line] for line in page["lines"]],
        })
    if not pages:  # chaîne historique : ni mots ni coordonnées
        pages = [{"number": page["page_number"], "method": page.get("method"), "engine": page.get("ocr_engine"),
                  "engine_version": page.get("ocr_engine_version"), "engine_reason": page.get("ocr_engine_reason"),
                  "mean_score": None, "preprocessing": {}, "timings": {}, "lines": []}
                 for page in extraction.get("pages") or []]
    raw = "\n\n".join("\n".join(" ".join(word["text"] for word in line) for line in page["lines"])
                      for page in pages if page["lines"])
    return {
        "run_id": uuid.uuid4().hex, "document_sha256": document_sha256(file_path),
        "processed_at": meta.get("processed_at") or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "failed" if error else ("empty" if not (extraction.get("text") or "").strip() else "succeeded"),
        "error": error, "requested_engine": requested_engine,
        "pipeline_version": meta.get("pipeline_version"), "from_cache": meta.get("from_cache", False),
        "duration_ms": meta.get("duration_ms", duration_ms), "wait_ms": wait_ms, "timings": meta.get("timings") or {},
        "raw_text": raw if meta.get("representation") else extraction.get("text", ""),
        "normalized": bool(meta.get("representation")), "pages": pages,
        "attempts": meta.get("attempts") or [],
    }


def stored_extraction(db: Session, document_id: int) -> dict | None:
    """Dernière analyse enregistrée avec ses métadonnées, au format de /extract ; None pour l'historique ancien."""
    row = db.scalar(select(ExtractionResult).where(ExtractionResult.document_id == document_id,
                                                   ExtractionResult.run_kind == ANALYSIS,
                                                   ExtractionResult.ocr_run.is_not(None))
                    .order_by(ExtractionResult.id.desc()).limit(1))
    stored = (row.ocr_run or {}).get("pages") if row is not None else None
    # Sans les mots de chaque page (chaîne historique), le texte d'un document multipage ne peut pas être redécoupé.
    if not stored or (len(stored) > 1 and not all(page.get("lines") for page in stored)):
        return None
    pages = [{"page_number": page["number"], "method": page.get("method"),
              "text": "\n".join(" ".join(word["text"] for word in line) for line in page.get("lines") or [])}
             | ({"ocr_engine": page["engine"]} if page.get("engine") else {}) for page in row.ocr_run["pages"]]
    if len(pages) == 1:
        pages[0]["text"] = row.extracted_text or pages[0]["text"]
    return {"page_count": len(pages), "ocr_pages": sum(page["method"] != "pymupdf" for page in pages),
            "extraction_mode": row.extraction_method, "text": row.extracted_text or "", "pages": pages,
            "source": "persisted"}


STALE = timedelta(minutes=30)  # au-delà, une exécution « running » a été interrompue (redémarrage)


def start_reextraction(db: Session, document_id: int, file_path: Path, engine: str) -> ExtractionResult:
    """Vérifie que le moteur est applicable et réserve l'exécution ; l'OCR est lancé après la réponse."""
    document_analysis_service.check_engine(file_path, engine)
    running = db.scalars(select(ExtractionResult).where(ExtractionResult.document_id == document_id,
                                                        ExtractionResult.run_kind == REEXTRACTION))
    job = db.scalar(select(IngestionJob.status).where(IngestionJob.document_id == document_id)
                    .order_by(IngestionJob.id.desc()).limit(1))
    if job in ("pending", "running"):
        raise ReextractionBusy("Le document est en cours de traitement : attendez la fin avant de relire.")
    if any(run_status(row) == "running" for row in running):
        raise ReextractionBusy("Une réextraction est déjà en cours pour ce document.")
    row = ExtractionResult(document_id=document_id, run_kind=REEXTRACTION, extraction_method=engine,
                           extracted_text="", extracted_fields={}, warnings=[],
                           ocr_run={"status": "running", "requested_engine": engine, "pages": []})
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def run_status(row: ExtractionResult) -> str | None:
    status = (row.ocr_run or {}).get("status")
    if status != "running":
        return status
    created = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=timezone.utc)
    return "failed" if datetime.now(timezone.utc) - created > STALE else "running"


def finish_reextraction(bind, run_id: int, file_path: Path, engine: str) -> None:
    """Session propre : la requête d'origine est terminée. L'échec est lui aussi conservé."""
    error = None
    try:
        analysis = document_analysis_service.analyze(file_path, engine=engine)
        extraction, fields = analysis["extraction"], analysis["fields"]
    except Exception as failure:  # conservé avec l'exécution, sans détail technique exposé
        analysis, extraction, fields = None, {"text": "", "pages": []}, {"warnings": []}
        error = type(failure).__name__
    with Session(bind=bind) as db:
        row = db.get(ExtractionResult, run_id)
        row.extracted_text = extraction.get("text", "")
        row.extracted_fields, row.warnings = fields, fields.get("warnings", [])
        row.ocr_run = build_run(file_path, extraction=extraction, analysis=analysis, requested_engine=engine,
                                error=error)
        db.commit()


def field_state(entry: dict | None, value, correction, *, exempt: bool = False) -> str:
    if correction is not None:
        return "corrected"
    status = (entry or {}).get("status")
    reasons = " ".join((entry or {}).get("reasons") or [])
    if value is not None:
        if status == "verified":
            return "corroborated"
        return "unreliable" if status == "unverified" else "extracted"
    if status in (None, "absent") and not reasons:
        return "not_applicable" if exempt else "absent"
    if any(word in reasons for word in AMBIGUOUS):
        return "ambiguous"
    if any(word in reasons for word in INVALID):
        return "invalid"
    return "unreliable"


def read_values(stored: dict) -> dict:
    """Valeur lue sur le document pour chaque champ, qu'elle ait été retenue ou rejetée par les contrôles."""
    report = (stored.get("verification") or {}).get("fields") or {}
    return {name: (report.get(name) or {}).get("extracted") or stored.get(name) for name in FIELDS}


def totals_check(stored: dict) -> dict | None:
    """Recoupement HT + TVA = TTC sur les valeurs LUES ; le TTC attendu est un calcul, jamais une valeur retenue."""
    read = read_values(stored)
    try:
        ht, vat, ttc = (Decimal(str(read[name])) for name in AMOUNTS)
    except (InvalidOperation, TypeError):
        return None
    expected = ht + vat
    return {"subtotal_ht": str(ht), "vat_amount": str(vat), "total_ttc": str(ttc), "expected_total_ttc": str(expected),
            "gap": str(ttc - expected), "consistent": ttc == expected, "currency": read["currency"]}


def proof_for(name: str, evidence: dict | None, value: str | None, pages: list[dict]) -> dict | None:
    """Preuve imprimée enregistrée par l'analyse ; à défaut, valeur retrouvée dans les mots lus. Sinon rien."""
    areas = [a for a in ((evidence or {}).get("label_area"), (evidence or {}).get("value_area")) if a]
    if areas and evidence.get("page"):
        return {"kind": "printed", "page": evidence["page"], "areas": areas, "label": evidence.get("label"),
                "raw": evidence.get("raw"), "confidence": evidence.get("confidence")}
    found = locate(name, value, pages)
    if found is None:
        return None
    return {"kind": "located", "page": found["page"], "areas": [found["area"]], "label": None, "raw": found["raw"],
            "line": found["line"], "confidence": found["confidence"], "occurrences": found["occurrences"]}


def field_views(db: Session, row: ExtractionResult) -> list[dict]:
    stored = row.extracted_fields if isinstance(row.extracted_fields, dict) else {}
    report = (stored.get("verification") or {}).get("fields") or {}
    corrections = {}
    if row.run_kind == ANALYSIS:  # les corrections portent sur la facture, pas sur un essai de réextraction
        for item in db.scalars(select(InvoiceCorrection).join(Invoice, Invoice.id == InvoiceCorrection.invoice_id)
                               .where(Invoice.document_id == row.document_id).order_by(InvoiceCorrection.id)):
            corrections[CORRECTION_NAMES.get(item.field_name, item.field_name)] = item
    views = []
    read, pages = read_values(stored), (row.ocr_run or {}).get("pages") or []
    for name in FIELDS:
        entry, value, correction = report.get(name), stored.get(name), corrections.get(name)
        controls = stored.get("controls") or {}
        # « non applicable » : seulement la TVA, quand le document mentionne une exonération et n'imprime aucun taux
        state = field_state(entry, value, correction, exempt=name == "vat_amount"
                            and bool(controls.get("vat_exemption_mentioned")) and not controls.get("vat_rates"))
        evidence = (stored.get("evidence") or {}).get(name)
        reasons = (stored.get("explanations") or {}).get(name) or (entry or {}).get("reasons") or []
        views.append({
            "name": name, "state": state, "state_label": STATE_LABELS[state],
            "value": correction.new_value if correction is not None else value,
            "extracted_value": value, "reasons": [] if state in ("extracted", "corroborated") else reasons,
            "read_value": read[name], "proof": proof_for(name, evidence, read[name], pages),
            "evidence": evidence,
            "correction": None if correction is None else {
                "old": correction.old_value, "by": correction.corrected_by, "reason": correction.reason,
                "at": correction.corrected_at.isoformat()},
        })
    return views


def _processing_state(db: Session, document_id: int, has_run: bool) -> tuple[str, str | None]:
    job = db.scalar(select(IngestionJob).where(IngestionJob.document_id == document_id)
                    .order_by(IngestionJob.created_at.desc()).limit(1))
    status = getattr(job, "status", None)
    if status in ("pending", "running"):
        return "processing", "Traitement en cours."
    if status == "failed" and not has_run:
        return "failed", "Le traitement de ce document a échoué : aucun texte n'a été enregistré."
    return ("ready", None) if has_run else ("not_run", "Ce document n'a pas encore été analysé.")


def provenance(db: Session, document_id: int, run_id: int | None = None) -> dict | None:
    """Relecture pure de la base. None : l'exécution demandée n'appartient pas à ce document."""
    rows = list(db.scalars(select(ExtractionResult).where(ExtractionResult.document_id == document_id)
                           .order_by(ExtractionResult.id.desc())))
    texted = [row for row in rows if row.extracted_text is not None]
    if run_id is not None:
        current = next((row for row in texted if row.id == run_id), None)
        if current is None:
            return None
    else:
        current = next((row for row in texted if row.run_kind == ANALYSIS), None)
    state, message = _processing_state(db, document_id, current is not None)
    history = [{"id": row.id, "kind": row.run_kind, "created_at": row.created_at.isoformat(),
                "method": row.extraction_method, "status": run_status(row),
                "duration_ms": (row.ocr_run or {}).get("duration_ms")} for row in texted]
    result = {"document_id": document_id, "state": state, "message": message, "history": history, "run": None,
              "fields": [], "checks": None, "vat": None, "other_taxes": None, "references": []}
    if current is None:
        return result
    run = current.ocr_run or {}
    stored = current.extracted_fields if isinstance(current.extracted_fields, dict) else {}
    pages = run.get("pages") or [
        {"number": page.get("page_number"), "method": page.get("method"), "engine": page.get("ocr_engine"),
         "engine_reason": page.get("ocr_engine_reason"), "lines": []}
        for page in (stored.get("provenance") or {}).get("pages", [])]
    raw = run.get("raw_text", current.extracted_text)
    if state == "ready":
        if run_status(current) == "running":
            state, message = "processing", "Réextraction en cours ; l'analyse enregistrée reste inchangée."
        elif run_status(current) == "failed":
            state, message = "failed", "Cette réextraction a échoué ; l'analyse enregistrée est inchangée."
        elif not (raw or "").strip():
            state, message = "empty", "Aucun texte reconnu sur ce document."
    result["checks"] = totals_check(stored)
    result["vat"] = (stored.get("controls") or {}).get("vat_breakdown")
    result["other_taxes"] = (stored.get("controls") or {}).get("other_taxes")
    result["references"] = (stored.get("controls") or {}).get("references") or []
    result.update(state=state, message=message, fields=field_views(db, current), run={
        "id": current.id, "kind": current.run_kind, "created_at": current.created_at.isoformat(),
        "method": current.extraction_method, "metadata_available": bool(run),
        **{key: run.get(key) for key in ("run_id", "document_sha256", "processed_at", "status", "error",
                                         "pipeline_version", "duration_ms", "wait_ms", "from_cache",
                                         "requested_engine")}, "status": run_status(current),
        "attempts": run.get("attempts") or [],
        "timings": run.get("timings") or {}, "pages": pages, "raw_text": raw,
        "normalized_text": current.extracted_text if run.get("normalized") else None,
        "computed": ((stored.get("controls") or {}).get("lines_sum")),
        "warnings": current.warnings or [],
    })
    return result
