"""Indicateurs métier du tableau de bord, agrégés côté serveur (lecture seule).

Les règles d'anomalies sont CELLES du centre des anomalies (frontend/app/src/lib/analytics.ts) et des exports :
mêmes anomalies ouvertes, mêmes doublons. Un nombre fixe de requêtes, quel que soit le nombre de factures ; seules
les factures corrigées par un humain demandent la relecture des règles de levée.
La période porte sur la date d'import ; les devises ne sont jamais additionnées.
"""

import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core import money
from backend.app.models.document import Document
from backend.app.models.extraction_result import ExtractionResult
from backend.app.models.invoice import Invoice
from backend.app.models.invoice_correction import InvoiceCorrection
from backend.app.services import dashboard_sql
from backend.app.services import anomaly_service, matching_run_service
from backend.app.services.export_service import UNCONFIRMED_SUPPLIER, _money, _open_anomalies, _provenance, supplier_confirmed

FINANCIAL = re.compile(r"montant|total|tva|incoh", re.IGNORECASE)
MISSING_KEYS = ("invoice_number", "invoice_date", "supplier", "total_ttc", "currency")
LEGAL = re.compile(r"\b(sarl|sa|sas|ltd|llc|inc|gmbh|plc|pty|limited|co|company|ste|societe)\b")


def _minor(value: Decimal, currency: str) -> int:
    """Montant en plus petites unités de sa devise (contrat du tableau de bord ; « centimes » pour EUR et MAD)."""
    return int(money.round_money(value, currency).scaleb(money.minor_units(currency)))


@dataclass(frozen=True)
class Filters:
    date_from: date | None = None
    date_to: date | None = None
    supplier: str | None = None
    document_type: str | None = None
    currency: str | None = None
    status: str | None = None
    source: str | None = None
    offset_minutes: int = 0


def supplier_key(name: str) -> str:
    text = "".join(c for c in unicodedata.normalize("NFD", name) if not unicodedata.combining(c)).lower()
    text = LEGAL.sub(" ", re.sub(r"[^a-z0-9]+", " ", text))
    return " ".join(text.split())


def supplier_diverges(entered: str, read: str | None) -> bool:
    if not read:
        return False
    a, b = supplier_key(entered), supplier_key(read)
    return bool(a and b) and a != b and a not in b and b not in a


def local_day(moment: datetime, offset_minutes: int) -> date:
    moment = moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
    return (moment.astimezone(timezone.utc) - timedelta(minutes=offset_minutes)).date()


def load(db: Session) -> list[dict]:
    """Une entrée par document, avec sa facture et ses anomalies ouvertes (sans doublons : ils dépendent du périmètre)."""
    documents = db.execute(select(Document.id, Document.supplier, Document.document_type, Document.created_at)).all()
    invoices = {invoice.document_id: invoice for invoice in db.scalars(select(Invoice))}
    latest = select(func.max(ExtractionResult.id)).where(ExtractionResult.run_kind == "analysis") \
        .group_by(ExtractionResult.document_id)
    extractions = {row.document_id: row for row in db.execute(select(
        ExtractionResult.document_id, ExtractionResult.warnings, ExtractionResult.extracted_fields,
        ExtractionResult.created_at).where(ExtractionResult.id.in_(latest)))}
    history: dict[int, list] = {}
    for item in db.scalars(select(InvoiceCorrection).order_by(InvoiceCorrection.id)):
        history.setdefault(item.invoice_id, []).append(item)
    corrected = set(history)
    records = []
    for document in documents:
        record = {"id": document.id, "supplier": document.supplier, "type": document.document_type,
                  "created_at": document.created_at, "invoice": None, "anomalies": []}
        invoice = invoices.get(document.id)
        if invoice is None:
            if document.document_type == "invoice":
                record["anomalies"].append(("unanalysed", "low"))
        else:
            extraction = extractions.get(document.id)
            provenance = _provenance(extraction.extracted_fields if extraction else None)
            was_corrected = invoice.id in corrected
            open_ = _open_anomalies(db, invoice, extraction, was_corrected)
            values = {"invoice_number": invoice.invoice_number, "invoice_date": invoice.invoice_date,
                      "supplier": invoice.supplier_name, "total_ttc": _money(invoice.total_ttc, invoice.currency),
                      "currency": invoice.currency}
            for message in open_:
                record["anomalies"].append(("financial", "high") if FINANCIAL.search(message) else ("field", "medium"))
            if (not was_corrected and provenance["amounts_consistent"] is False
                    and not any(FINANCIAL.search(message) for message in
                                [*open_, *(a.message for a in anomaly_service.in_force(db, invoice))])):
                record["anomalies"].append(("financial", "high"))
            record["anomalies"] += [("field", "medium") for key in MISSING_KEYS
                                    if values[key] is None and key not in provenance["withheld_fields"]
                                    and not any(key in message for message in open_)]
            if supplier_diverges(document.supplier, invoice.supplier_name) \
                    and not supplier_confirmed(invoice, history.get(invoice.id, [])):
                record["anomalies"].append(("field", "medium"))
            record["invoice"] = {
                "number": invoice.invoice_number, "supplier": invoice.supplier_name,
                "total": None if invoice.total_ttc is None else Decimal(invoice.total_ttc),
                "currency": invoice.currency, "status": invoice.validation_status,
                "requires_review": bool(invoice.requires_review), "text_source": provenance["text_source"],
                "engines": provenance["ocr_engines"]}
        records.append(record)
    return records


def select_records(records: list[dict], filters: Filters, date_from: date | None, date_to: date | None) -> list[dict]:
    kept = []
    for record in records:
        day, invoice = local_day(record["created_at"], filters.offset_minutes), record["invoice"] or {}
        if ((date_from and day < date_from) or (date_to and day > date_to)
                or (filters.supplier and record["supplier"] != filters.supplier)
                or (filters.document_type and record["type"] != filters.document_type)
                or (filters.currency and invoice.get("currency") != filters.currency)
                or (filters.status and invoice.get("status") != filters.status)
                or (filters.source and invoice.get("text_source") != filters.source)):
            continue
        kept.append(record)
    return kept


def _tally(values) -> list[dict]:
    return [{"name": name, "value": value}
            for name, value in sorted(Counter(values).items(), key=lambda item: (-item[1], str(item[0])))]


def aggregate(records: list[dict]) -> dict:
    invoices = [(record, record["invoice"]) for record in records if record["invoice"]]
    anomalies = [(record["supplier"], kind, severity) for record in records for kind, severity in record["anomalies"]]
    groups = defaultdict(list)
    for record, invoice in invoices:
        if invoice["number"] and invoice["supplier"]:
            total = "" if invoice["total"] is None else money.amount_text(invoice["total"])
            groups[(invoice["supplier"].strip().lower(), invoice["number"].strip().lower(), total)].append(record)
    anomalies += [(record["supplier"], "duplicate", "high")
                  for group in groups.values() if len(group) > 1 for record in group]
    amounts = {"billed": defaultdict(Decimal), "approved": defaultdict(Decimal), "pending": defaultdict(Decimal)}
    without = 0
    for _, invoice in invoices:
        if invoice["total"] is None or not invoice["currency"]:
            without += 1
            continue
        amounts["billed"][invoice["currency"]] += invoice["total"]
        if invoice["status"] in ("approved", "pending"):
            amounts[invoice["status"]][invoice["currency"]] += invoice["total"]
    statuses = Counter(invoice["status"] for _, invoice in invoices)
    pending = [invoice for _, invoice in invoices if invoice["status"] == "pending"]
    return {
        "documents": len(records), "by_type": _tally(record["type"] for record in records),
        "invoices": len(invoices), "approved": statuses["approved"], "rejected": statuses["rejected"],
        "pending": statuses["pending"],
        "needs_correction": sum(invoice["requires_review"] for invoice in pending),
        "awaiting_approval": sum(not invoice["requires_review"] for invoice in pending),
        "anomalies": {
            "total": len(anomalies), "high": sum(severity == "high" for _, _, severity in anomalies),
            "duplicates": sum(kind == "duplicate" for _, kind, _ in anomalies),
            "financial": sum(kind == "financial" for _, kind, _ in anomalies),
            "by_kind": _tally(kind for _, kind, _ in anomalies),
            "by_severity": _tally(severity for _, _, severity in anomalies),
            "top_suppliers": _tally(supplier for supplier, _, _ in anomalies if supplier != UNCONFIRMED_SUPPLIER)[:5]},
        "amounts": {name: {currency: _minor(value, currency) for currency, value in sorted(by.items())}
                    for name, by in amounts.items()},
        "without_amount": without,
        "text_sources": _tally(invoice["text_source"] for _, invoice in invoices),
        "ocr_engines": _tally(" + ".join(invoice["engines"]) if invoice["engines"] else "non enregistré"
                              for _, invoice in invoices if invoice["text_source"] != "native"),
    }


def timeline(records: list[dict], filters: Filters, today: date) -> dict:
    """Série continue : par jour jusqu'à 62 jours, par mois au-delà. Montants en centimes, par devise."""
    days = [local_day(record["created_at"], filters.offset_minutes) for record in records]
    end = filters.date_to or today
    start = filters.date_from or min(days, default=end - timedelta(days=13))
    monthly = (end - start).days >= 62
    key = (lambda day: day.strftime("%Y-%m")) if monthly else (lambda day: day.isoformat())
    points: dict = {}
    for index in range(max(0, (end - start).days) + 1):
        points.setdefault(key(start + timedelta(days=index)), {"documents": 0, "amounts": defaultdict(Decimal)})
    for record, day in zip(records, days):
        point = points.get(key(day))
        if point is None:
            continue
        point["documents"] += 1
        invoice = record["invoice"]
        if invoice and invoice["total"] is not None and invoice["currency"]:
            point["amounts"][invoice["currency"]] += invoice["total"]
    return {"monthly": monthly, "points": [
        {"bucket": bucket, "documents": point["documents"],
         "amounts": {currency: _minor(value, currency) for currency, value in point["amounts"].items()}}
        for bucket, point in points.items()]}


def previous_period(filters: Filters) -> tuple[date | None, date | None]:
    """Période précédente de même durée ; nulle si la période courante n'est pas bornée."""
    if not (filters.date_from and filters.date_to and filters.date_from <= filters.date_to):
        return None, None
    length = (filters.date_to - filters.date_from).days + 1
    before_to = filters.date_from - timedelta(days=1)
    return before_to - timedelta(days=length - 1), before_to


def _comparison(before_from: date, before_to: date, older: dict) -> dict:
    return {"date_from": before_from, "date_to": before_to, "documents": older["documents"],
            "invoices": older["invoices"], "anomalies": older["anomalies"]["total"],
            "billed": older["amounts"]["billed"], "approved_amount": older["amounts"]["approved"],
            "pending_amount": older["amounts"]["pending"]}


def _ranked(counts: dict) -> list[dict]:
    return [{"name": name, "value": value}
            for name, value in sorted(counts.items(), key=lambda item: (-item[1], str(item[0]))) if value]


def _shape(raw: dict) -> dict:
    """Résultat SQL -> même forme que `aggregate`."""
    kinds = raw["kinds"]
    severities = {"high": kinds["financial"] + kinds["duplicate"], "medium": kinds["field"], "low": kinds["unanalysed"]}
    return {
        "documents": raw["documents"], "by_type": _ranked(raw["by_type"]), "invoices": raw["invoices"],
        "approved": raw["statuses"].get("approved", 0), "rejected": raw["statuses"].get("rejected", 0),
        "pending": raw["statuses"].get("pending", 0), "needs_correction": raw["needs_correction"],
        "awaiting_approval": raw["awaiting_approval"],
        "anomalies": {"total": sum(kinds.values()), "high": severities["high"], "duplicates": kinds["duplicate"],
                      "financial": kinds["financial"], "by_kind": _ranked(kinds), "by_severity": _ranked(severities),
                      "top_suppliers": raw["top_suppliers"]},
        "amounts": {name: dict(sorted(raw[name].items())) for name in ("billed", "approved", "pending")},
        "without_amount": raw["without_amount"], "text_sources": _ranked(raw["text_sources"]),
        "ocr_engines": _ranked(raw["ocr_engines"]),
        "matching": matching_run_service.shape(raw["matching"]["by_status"], raw["matching"]["total"],
                                               raw["matching"]["matched"], raw["matching"]["discrepancy"]),
    }


def timeline_of(daily: dict, filters: Filters, today: date) -> dict:
    """Comme `timeline`, à partir d'agrégats journaliers : {jour: (documents, {devise: centimes})}."""
    end = filters.date_to or today
    start = filters.date_from or min(daily, default=end - timedelta(days=13))
    monthly = (end - start).days >= 62
    key = (lambda day: day.strftime("%Y-%m")) if monthly else (lambda day: day.isoformat())
    points: dict = {}
    for index in range(max(0, (end - start).days) + 1):
        points.setdefault(key(start + timedelta(days=index)), [0, Counter()])
    for day, (documents, amounts) in daily.items():
        point = points.get(key(day))
        if point is not None:
            point[0] += documents
            point[1].update(amounts)
    return {"monthly": monthly, "points": [{"bucket": bucket, "documents": documents, "amounts": dict(amounts)}
                                           for bucket, (documents, amounts) in points.items()]}


def summary_sql(db: Session, filters: Filters) -> dict:
    now = datetime.now(timezone.utc)
    before_from, before_to = previous_period(filters)
    db.execute(dashboard_sql.SETTINGS)
    raw = db.execute(dashboard_sql.SUMMARY, {
        **dashboard_sql.SUMMARY_PARAMETERS, "offset": filters.offset_minutes, "supplier": filters.supplier,
        "document_type": filters.document_type, "currency": filters.currency, "status": filters.status,
        "source": filters.source, "date_from": filters.date_from, "date_to": filters.date_to,
        "previous_from": before_from, "previous_to": before_to}).scalar_one()
    daily = {date.fromisoformat(item["day"]): (item["documents"], item["amounts"]) for item in raw["daily"]}
    return {
        "generated_at": now, "options": {"suppliers": raw["suppliers"], "currencies": raw["currencies"]},
        **_shape(raw["current"]),
        "timeline": timeline_of(daily, filters, local_day(now, filters.offset_minutes)),
        "previous": _comparison(before_from, before_to, _shape(raw["previous"])) if raw["previous"] else None,
    }


def summary_python(db: Session, filters: Filters) -> dict:
    """Référence (et moteur sous SQLite) : lit les factures et applique les règles en Python."""
    records = load(db)
    now = datetime.now(timezone.utc)
    scoped = select_records(records, filters, filters.date_from, filters.date_to)
    previous = None
    before_from, before_to = previous_period(filters)
    if before_from:
        before = select_records(records, filters, before_from, before_to)
        if before:  # sans donnée sur la période précédente, aucune comparaison n'est affichée
            previous = _comparison(before_from, before_to, aggregate(before))
    return {
        "generated_at": now,
        "options": {"suppliers": sorted({record["supplier"] for record in records} - {UNCONFIRMED_SUPPLIER}),
                    "currencies": sorted({record["invoice"]["currency"] for record in records
                                          if record["invoice"] and record["invoice"]["currency"]})},
        **aggregate(scoped),
        "matching": matching_run_service.statistics(db, [record["id"] for record in scoped]),
        "timeline": timeline(scoped, filters, local_day(now, filters.offset_minutes)),
        "previous": previous,
    }


def summary(db: Session, filters: Filters) -> dict:
    return (summary_sql if db.get_bind().dialect.name == "postgresql" else summary_python)(db, filters)
