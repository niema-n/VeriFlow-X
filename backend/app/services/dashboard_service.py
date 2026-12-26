"""Agrégats du tableau de bord relatifs aux TRAITEMENTS (lecture seule).

Tout vient d'enregistrements réels : travaux, lots, métadonnées d'exécution OCR et événements. Ce qui n'est pas
enregistré est renvoyé nul (ou avec un effectif nul), jamais estimé. La « confiance » est le score du moteur OCR, la
« complétude » la part de champs renseignés ; aucune exactitude n'est mesurée en exploitation.
Les requêtes sont en nombre fixe, quel que soit le nombre de documents.
"""

from datetime import date, datetime, time, timedelta, timezone
from statistics import mean, median

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models.document import Document
from backend.app.models.extraction_result import ExtractionResult
from backend.app.models.ingestion_job import IngestionBatch, IngestionJob
from backend.app.models.invoice import Invoice
from backend.app.models.invoice_correction import InvoiceCorrection
from backend.app.models.invoice_validation_event import InvoiceValidationEvent
from backend.app.models.line_review import LineReview, LineReviewEvent
from backend.app.services import dashboard_sql
from backend.app.services.export_service import _provenance

FIELDS = ("invoice_number", "invoice_date", "supplier", "customer", "subtotal_ht", "vat_amount", "total_ttc",
          "currency")
ENGINES = ("tesseract", "easyocr")


def _p95(values: list) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, -(-95 * len(ordered) // 100) - 1))]  # rang le plus proche


def _durations(values: list) -> dict:
    return {"count": len(values), "mean_ms": round(mean(values)) if values else None,
            "median_ms": round(median(values)) if values else None, "p95_ms": _p95(values) if values else None}


def _engine_of(run: dict) -> str | None:
    """Moteur d'une exécution « pure » : toutes les pages lues par le même moteur OCR."""
    pages = run.get("pages") or []
    engines = {page.get("engine") for page in pages}
    return next(iter(engines)) if len(engines) == 1 and engines <= set(ENGINES) else None


def processing_python(db: Session, *, date_from: date | None = None, date_to: date | None = None,
               supplier: str | None = None, document_type: str | None = None, offset_minutes: int = 0,
               currency: str | None = None, status: str | None = None, source: str | None = None) -> dict:
    """Période appliquée à la date d'import, dans le fuseau du navigateur (offset_minutes = UTC - local).

    Devise, statut et source du texte sont des propriétés d'une FACTURE ENREGISTRÉE : durées, moteurs, complétude,
    confiance et événements sont restreints aux factures concernées. Les travaux, refus, taux de réussite et lots
    n'ont alors pas de sens (un traitement en échec ne produit ni devise ni statut) : ils sont renvoyés nuls."""
    shift = timedelta(minutes=offset_minutes)
    start = None if date_from is None else datetime.combine(date_from, time.min, timezone.utc) + shift
    end = None if date_to is None else datetime.combine(date_to, time.min, timezone.utc) + timedelta(days=1) + shift

    def within(column):
        return [clause for clause, bound in ((column >= start if start else None, start),
                                             (column < end if end else None, end)) if bound is not None]

    documents = select(Document.id).where(*within(Document.created_at))
    if supplier:
        documents = documents.where(Document.supplier == supplier)
    if document_type:
        documents = documents.where(Document.document_type == document_type)
    by_invoice = bool(currency or status or source)
    if currency or status:
        wanted = select(Invoice.document_id)
        if currency:
            wanted = wanted.where(Invoice.currency == currency)
        if status:
            wanted = wanted.where(Invoice.validation_status == status)
        documents = documents.where(Document.id.in_(wanted))
    ids = set(db.scalars(documents))
    latest_ids = select(func.max(ExtractionResult.id)).where(ExtractionResult.run_kind == "analysis") \
        .group_by(ExtractionResult.document_id)
    if source:  # même définition que les indicateurs métier : source de la dernière analyse enregistrée
        stored = db.execute(select(ExtractionResult.document_id, ExtractionResult.extracted_fields)
                            .where(ExtractionResult.id.in_(latest_ids)))
        ids &= {row.document_id for row in stored if _provenance(row.extracted_fields)["text_source"] == source}
    scoped = bool(supplier or document_type) or by_invoice

    # Travaux et fichiers refusés à la réception
    jobs = dict.fromkeys(("pending", "running", "succeeded", "failed"), 0)
    by_batch: dict = {}
    for job in db.execute(select(IngestionJob.batch_id, IngestionJob.document_id, IngestionJob.status)):
        if job.document_id in ids:
            jobs[job.status] += 1
        by_batch.setdefault(job.batch_id, []).append(job.status)
    batches, rejected = [], 0
    for batch in db.execute(select(IngestionBatch.id, IngestionBatch.created_at, IngestionBatch.manifest)
                            .where(*within(IngestionBatch.created_at)).order_by(IngestionBatch.created_at.desc())):
        refused = sum("error" in entry for entry in batch.manifest)
        rejected += refused
        if len(batches) < 5:
            states = by_batch.get(batch.id, [])
            batches.append({"id": str(batch.id), "created_at": batch.created_at, "total": len(batch.manifest),
                            "label": str(batch.manifest[0].get("name", ""))[:80] if batch.manifest else "",
                            "succeeded": states.count("succeeded"), "failed": states.count("failed") + refused,
                            "in_progress": states.count("pending") + states.count("running")})

    # Exécutions OCR, de la plus récente à la plus ancienne
    # Seules la dernière analyse de chaque document et les réextractions sont lues (les anciennes restent en base).
    rows = db.execute(select(ExtractionResult.document_id, ExtractionResult.run_kind, ExtractionResult.ocr_run,
                             ExtractionResult.extracted_fields, ExtractionResult.extraction_method)
                      .where(ExtractionResult.id.in_(latest_ids) | (ExtractionResult.run_kind == "reextraction"))
                      .order_by(ExtractionResult.id.desc())).all()
    invoices = set(db.scalars(select(Invoice.document_id)))
    latest, pure = {}, {}
    for row in rows:
        if row.document_id not in ids:
            continue
        run = row.ocr_run or {}
        if row.run_kind == "analysis" and row.document_id not in latest and row.document_id in invoices:
            latest[row.document_id] = (run, row.extracted_fields if isinstance(row.extracted_fields, dict) else {})
        engine = _engine_of(run)
        if engine and run.get("status") == "succeeded" and run.get("duration_ms") is not None:
            scores = [page["mean_score"] for page in run["pages"] if page.get("mean_score") is not None]
            pure.setdefault((row.document_id, engine),
                            (run["duration_ms"], mean(scores) if scores else None))

    durations = [run["duration_ms"] for run, _ in latest.values() if run.get("duration_ms") is not None]
    present = [sum(fields.get(name) is not None for name in FIELDS) for _, fields in latest.values()]
    scores = [page["mean_score"] for run, _ in latest.values() for page in run.get("pages") or []
              if page.get("mean_score") is not None]
    both = {document for document, engine in pure if engine == ENGINES[0]} \
        & {document for document, engine in pure if engine == ENGINES[1]}

    def engine_stats(engine, only=None):
        kept = [value for (document, name), value in pure.items()
                if name == engine and (only is None or document in only)]
        measured = [score for _, score in kept if score is not None]
        return {"documents": len(kept), "median_ms": round(median(d for d, _ in kept)) if kept else None,
                "mean_score": round(mean(measured), 3) if measured else None}

    # Événements récents (sans nom d'auteur : le journal d'audit les réserve à l'auditeur)
    numbers = dict(db.execute(select(Invoice.id, Invoice.document_id)).all())
    events = [{"at": at, "kind": "import", "document_id": document, "detail": None} for document, at in db.execute(
        select(Document.id, Document.created_at).order_by(Document.created_at.desc()).limit(200)) if document in ids]
    events += [{"at": at, "kind": status, "document_id": numbers.get(invoice), "detail": None}
               for invoice, status, at in db.execute(select(
                   InvoiceValidationEvent.invoice_id, InvoiceValidationEvent.new_status,
                   InvoiceValidationEvent.decided_at).order_by(InvoiceValidationEvent.id.desc()).limit(50))]
    events += [{"at": at, "kind": "correction", "document_id": numbers.get(invoice), "detail": field}
               for invoice, field, at in db.execute(select(
                   InvoiceCorrection.invoice_id, InvoiceCorrection.field_name, InvoiceCorrection.corrected_at)
                   .order_by(InvoiceCorrection.id.desc()).limit(50))]
    events += [{"at": at, "kind": f"lines_{action}", "document_id": document, "detail": None}
               for document, action, at in db.execute(select(
                   LineReview.document_id, LineReviewEvent.action, LineReviewEvent.created_at)
                   .join(LineReview, LineReview.id == LineReviewEvent.review_id)
                   .where(LineReviewEvent.action.in_(("corrected", "added", "validated")))
                   .order_by(LineReviewEvent.id.desc()).limit(50))]
    events = [event for event in events if event["document_id"] in ids]
    for event in events:
        if event["at"].tzinfo is None:
            event["at"] = event["at"].replace(tzinfo=timezone.utc)
    events.sort(key=lambda event: event["at"], reverse=True)

    finished = jobs["succeeded"] + jobs["failed"] + (0 if scoped else rejected)
    if by_invoice:
        jobs, batches, finished = None, [], 0
    return {
        "generated_at": datetime.now(timezone.utc),
        "documents_in_scope": len(ids),
        "jobs": jobs,
        "rejected_at_intake": None if scoped else rejected,
        "success_rate": round(jobs["succeeded"] / finished, 4) if jobs and finished else None,
        "finished": finished,
        "batches": batches,
        "durations": _durations(durations),
        "engines": [{"engine": engine, **engine_stats(engine), "comparable": engine_stats(engine, both)}
                    for engine in ENGINES],
        "comparable_documents": len(both),
        "completeness": {"invoices": len(present), "complete": sum(value == len(FIELDS) for value in present),
                         "partial": sum(0 < value < len(FIELDS) for value in present),
                         "empty": sum(value == 0 for value in present),
                         "mean_ratio": round(mean(present) / len(FIELDS), 4) if present else None},
        "confidence": {"pages": len(scores), "mean_score": round(mean(scores), 3) if scores else None},
        "lines_validated": sum(1 for document in db.scalars(select(LineReview.document_id).where(
            LineReview.status == "validated")) if document in ids),
        "events": events[:12],
    }


def processing_sql(db: Session, *, date_from: date | None = None, date_to: date | None = None,
                   supplier: str | None = None, document_type: str | None = None, offset_minutes: int = 0,
                   currency: str | None = None, status: str | None = None, source: str | None = None) -> dict:
    """Mêmes chiffres que `processing_python`, agrégés par PostgreSQL."""
    shift = timedelta(minutes=offset_minutes)
    start = None if date_from is None else datetime.combine(date_from, time.min, timezone.utc) + shift
    end = None if date_to is None else datetime.combine(date_to, time.min, timezone.utc) + timedelta(days=1) + shift
    db.execute(dashboard_sql.SETTINGS)
    raw = db.execute(dashboard_sql.PROCESSING, {
        "start": start, "end": end, "supplier": supplier, "document_type": document_type, "currency": currency,
        "status": status, "source": source}).scalar_one()
    by_invoice = bool(currency or status or source)
    scoped = bool(supplier or document_type) or by_invoice
    jobs = {**dict.fromkeys(("pending", "running", "succeeded", "failed"), 0), **raw["jobs"]}
    finished = jobs["succeeded"] + jobs["failed"] + (0 if scoped else raw["rejected"])
    if by_invoice:
        jobs, finished = None, 0
    rounded = lambda value, digits=None: None if value is None else round(float(value), digits)
    found = {item["engine"]: item for item in raw["engines"]}

    def engine_stats(engine, prefix=""):
        item = found.get(engine, {})
        return {"documents": item.get(f"{prefix}documents", 0), "median_ms": rounded(item.get(f"{prefix}median")),
                "mean_score": rounded(item.get(f"{prefix}score"), 3)}

    durations, complete, confidence = raw["durations"], raw["completeness"], raw["confidence"]
    moment = lambda value: datetime.fromisoformat(value)
    return {
        "generated_at": datetime.now(timezone.utc),
        "documents_in_scope": raw["documents_in_scope"],
        "jobs": jobs,
        "rejected_at_intake": None if scoped else raw["rejected"],
        "success_rate": round(jobs["succeeded"] / finished, 4) if jobs and finished else None,
        "finished": finished,
        "batches": [] if by_invoice else [{**item, "created_at": moment(item["created_at"])} for item in raw["batches"]],
        "durations": {"count": durations["count"], "mean_ms": rounded(durations["mean"]),
                      "median_ms": rounded(durations["median"]), "p95_ms": rounded(durations["p95"])},
        "engines": [{"engine": engine, **engine_stats(engine), "comparable": engine_stats(engine, "common_")}
                    for engine in ENGINES],
        "comparable_documents": raw["comparable"],
        "completeness": {**{key: complete[key] for key in ("invoices", "complete", "partial", "empty")},
                         "mean_ratio": None if complete["mean"] is None else round(float(complete["mean"]) / len(FIELDS), 4)},
        "confidence": {"pages": confidence["pages"], "mean_score": rounded(confidence["mean"], 3)},
        "lines_validated": raw["lines_validated"],
        "events": [{**item, "at": moment(item["at"])} for item in raw["events"]],
    }


def processing(db: Session, **filters) -> dict:
    return (processing_sql if db.get_bind().dialect.name == "postgresql" else processing_python)(db, **filters)

