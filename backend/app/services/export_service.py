"""Export CSV et JSON des factures structurées (P1.14) : champs, statut de validation, provenance et anomalies.

Lecture seule. Le CSV neutralise les formules (OWASP « CSV injection ») : toute cellule TEXTE commençant par = + - @,
une tabulation ou un retour chariot est préfixée d'une apostrophe. Les montants et dates sont formatés par ce module
(jamais du texte libre) et ne sont pas modifiés.
"""

import csv
import io
import html
import zipfile
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core import money
from backend.app.models import Document, ExtractionResult, Invoice, InvoiceCorrection, InvoiceItem
from backend.app.schemas.invoice_correction import EDITABLE_FIELDS
from backend.app.services import anomaly_service
from backend.app.services.supplier_state import UNCONFIRMED_SUPPLIER  # noqa: F401  (réexporté)
from backend.app.services.invoice_correction_service import check_invoice_values
from backend.app.services.invoice_validation_service import unresolved_extraction_warnings

SCHEMA_VERSION = "veriflow-export-1"
STATUSES = ("pending", "approved", "rejected")
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")
CSV_COLUMNS = (
    "invoice_id", "document_id", "filename", "invoice_number", "invoice_date", "supplier", "customer", "subtotal_ht", "vat_amount",
    "total_ttc", "currency", "validation_status", "requires_review", "amounts_consistent", "extraction_method", "text_source",
    "ocr_engines", "withheld_fields", "warnings", "corrections_count", "corrected_fields", "extracted_at",
    "open_anomalies", "accepted_anomalies", "resolved_anomalies",
    "register_open", "register_closed",  # registre des anomalies (ajoutées en fin : colonnes existantes inchangées)
)


def safe_cell(value) -> str:
    """Texte sûr pour un tableur : préfixe d'apostrophe devant tout caractère déclencheur de formule."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(FORMULA_PREFIXES) else text




def _money(value, currency=None) -> str | None:
    return money.amount_text(value, currency)


def _provenance(fields: dict | None) -> dict:
    fields = fields or {}
    verification = fields.get("verification") or {}
    recorded = (fields.get("provenance") or {}).get("pages")
    engines = sorted({p.get("ocr_engine") or p.get("method") for p in recorded if p.get("method") != "pymupdf"}) if recorded else None
    return {"text_source": verification.get("text_source", "unknown"), "withheld_fields": verification.get("withheld", []),
            "ocr_engines": engines, "amounts_consistent": fields.get("amounts_consistent")}


INCONSISTENT_TOTALS = "Incohérence : HT + TVA différent du TTC."
_AMOUNTS = ("subtotal_ht", "vat_amount", "total_ttc")
_UNCERTAIN, _MISSING = "Champ ambigu ou invalide : ", "Champs non détectés ou non fiables : "


def _unvalidated_total(invoice: Invoice, fields: dict | None, corrections) -> str | None:
    """Total TTC lu sur le document mais non retenu. Jamais utilisé dans un calcul ni présenté comme validé."""
    if invoice.total_ttc is not None or any(c.field_name == "total_ttc" for c in corrections):
        return None
    read = (((fields or {}).get("verification") or {}).get("fields") or {}).get("total_ttc") or {}
    try:
        value = Decimal(str(read.get("extracted")))
    except InvalidOperation:
        return None
    return money.amount_text(value, invoice.currency) if value.is_finite() else None


def merge_root_causes(messages: list[str]) -> list[str]:
    """Un total incohérent explique à lui seul le rejet des trois montants : une seule alerte, pas cinq."""
    if INCONSISTENT_TOTALS not in messages:
        return messages
    kept = []
    for message in messages:
        if message in {f"{_UNCERTAIN}{name}." for name in _AMOUNTS}:
            continue
        if message.startswith(_MISSING):
            names = [n.strip() for n in message[len(_MISSING):].rstrip(".").split(",") if n.strip() not in _AMOUNTS]
            if not names:
                continue
            message = _MISSING + ", ".join(names) + "."
        kept.append(message)
    return kept


def supplier_confirmed(invoice: Invoice, corrections) -> bool:
    """Un humain a tranché le fournisseur, et la valeur retenue n'a pas changé depuis."""
    decided = [c for c in corrections if c.field_name == "supplier_name"]
    return bool(decided) and decided[-1].new_value == invoice.supplier_name


def _open_anomalies(db: Session, invoice: Invoice, extraction, corrected: bool) -> list[str]:
    """Anomalies encore ouvertes : après correction humaine, celles que la correction a levées disparaissent.

    « anomalies » reste l'historique de l'extraction ; les règles de levée sont celles de l'approbation."""
    accepted = {row.message for row in anomaly_service.in_force(db, invoice)}
    if not corrected:
        return [m for m in merge_root_causes(list((extraction.warnings if extraction else None) or []))
                if m not in accepted]
    remaining = unresolved_extraction_warnings(db, invoice)
    values = {name: getattr(invoice, name) for name in EDITABLE_FIELDS}
    if check_invoice_values(values).amounts_consistent is False:
        remaining.append("Incohérence : HT + TVA différent du TTC.")
    return [m for m in merge_root_causes(list(dict.fromkeys(remaining))) if m not in accepted]


def build_records(db: Session, *, status: str | None = None, limit: int = 1000,
                  document_ids: list[int] | None = None) -> list[dict]:
    if status is not None and status not in STATUSES:
        raise ValueError(f"statut inconnu : {status}")
    if not 1 <= limit <= 5000:
        raise ValueError("limit hors bornes")
    query = select(Invoice).order_by(Invoice.id).limit(limit)
    if document_ids is not None:  # une page de la liste : seules ses factures
        query = query.where(Invoice.document_id.in_(document_ids))
    if status:
        query = query.where(Invoice.validation_status == status)
    invoices = list(db.scalars(query))
    line_map: dict[int, list[dict]] = {}
    if invoices:
        for line in db.scalars(select(InvoiceItem).where(InvoiceItem.invoice_id.in_([i.id for i in invoices])).order_by(InvoiceItem.invoice_id, InvoiceItem.line_number)):
            line_map.setdefault(line.invoice_id, []).append({"line_number": line.line_number, "reference": line.reference,
                "description": line.description, "quantity": str(line.quantity) if line.quantity is not None else None,
                "unit": line.unit, "unit_price": str(line.unit_price) if line.unit_price is not None else None,
                "discount_percent": str(line.discount_percent) if line.discount_percent is not None else None,
                "vat_rate": str(line.vat_rate) if line.vat_rate is not None else None,
                "vat_amount": str(line.vat_amount) if line.vat_amount is not None else None, "line_total": str(line.line_total) if line.line_total is not None else None})
    records = []
    for invoice in invoices:
        document = db.get(Document, invoice.document_id)
        extraction = db.scalar(select(ExtractionResult).where(ExtractionResult.document_id == invoice.document_id,
                                       ExtractionResult.run_kind == "analysis")
                               .order_by(ExtractionResult.id.desc()).limit(1))
        corrections = db.scalars(select(InvoiceCorrection).where(InvoiceCorrection.invoice_id == invoice.id)
                                 .order_by(InvoiceCorrection.id)).all()
        provenance = _provenance(extraction.extracted_fields if extraction else None)
        active = _open_anomalies(db, invoice, extraction, bool(corrections))
        accepted = anomaly_service.in_force(db, invoice)
        raised = merge_root_causes(list((extraction.warnings if extraction else None) or []))
        records.append({
            "invoice_id": invoice.id, "document_id": invoice.document_id, "filename": document.filename if document else None,
            "items": line_map.get(invoice.id, []),
            "fields": {"invoice_number": invoice.invoice_number, "invoice_date": invoice.invoice_date.isoformat() if invoice.invoice_date else None,
                       "supplier": invoice.supplier_name, "customer": invoice.customer_name, "subtotal_ht": _money(invoice.subtotal_ht, invoice.currency),
                       "vat_amount": _money(invoice.vat_amount, invoice.currency),
                       "total_ttc": _money(invoice.total_ttc, invoice.currency), "currency": invoice.currency},
            "validation": {"status": invoice.validation_status, "requires_review": invoice.requires_review,
                           "supplier_confirmed": supplier_confirmed(invoice, corrections),
                           "human_corrections": [{"field": c.field_name, "old": c.old_value, "new": c.new_value, "reason": c.reason,
                                                  "by": c.corrected_by, "at": c.corrected_at.isoformat()} for c in corrections]},
            "provenance": {"extraction_method": extraction.extraction_method if extraction else None,
                           "extracted_fields": extraction.extracted_fields if extraction else None,
                           "extracted_at": extraction.created_at.isoformat() if extraction else None, **provenance,
                           "unvalidated_total": _unvalidated_total(
                               invoice, extraction.extracted_fields if extraction else None, corrections)},
            "anomalies": list((extraction.warnings if extraction else None) or []),
            "open_anomalies": active,
            "accepted_anomalies": [{"message": a.message, "reason": a.reason, "by": a.accepted_by,
                                    "at": a.accepted_at.isoformat()} for a in accepted],
            "resolved_anomalies": [m for m in raised
                                   if m not in active and m not in {a.message for a in accepted}],
        })
    return records


def to_json_document(records: list[dict]) -> dict:
    return {"schema_version": SCHEMA_VERSION, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "count": len(records), "invoices": records}


def to_xlsx(records: list[dict]) -> bytes:
    """XLSX OOXML minimal et sans dépendance, en deux feuilles factures/lignes."""
    invoice_rows = [["invoice_id", "document_id", "filename", "reference", "date", "supplier", "customer", "currency", "subtotal_ht", "vat", "total_ttc", "status", "requires_review"]]
    item_rows = [["invoice_id", "line_number", "reference", "description", "quantity", "unit", "unit_price", "discount_percent", "vat_rate", "vat_amount", "line_total"]]
    for record in records:
        fields, validation = record["fields"], record["validation"]
        invoice_rows.append([record["invoice_id"], record["document_id"], record["filename"], fields["invoice_number"], fields["invoice_date"], fields["supplier"], fields["customer"], fields["currency"], fields["subtotal_ht"], fields["vat_amount"], fields["total_ttc"], validation["status"], validation["requires_review"]])
        for item in record.get("items", []):
            item_rows.append([record["invoice_id"], *[item[k] for k in ("line_number", "reference", "description", "quantity", "unit", "unit_price", "discount_percent", "vat_rate", "vat_amount", "line_total")]])
    def sheet(rows):
        cols = "".join(f'<c r="{chr(65 + j)}1" t="inlineStr"><is><t>{html.escape(str(v))}</t></is></c>' for j, v in enumerate([]))
        out = []
        for ri, row in enumerate(rows, 1):
            cells = []
            for ci, value in enumerate(row):
                if value is None: value = ""
                ref = f'{chr(64 + ci)}{ri}'
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{html.escape(str(value))}</t></is></c>')
            out.append(f'<row r="{ri}">{"".join(cells)}</row>')
        return '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>' + "".join(out) + "</sheetData></worksheet>"
    mem = io.BytesIO()
    with zipfile.ZipFile(mem, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        zf.writestr("_rels/.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        zf.writestr("xl/workbook.xml", '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Factures" sheetId="1" r:id="rId1"/><sheet name="Lignes" sheetId="2" r:id="rId2"/></sheets></workbook>')
        zf.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/></Relationships>')
        zf.writestr("xl/worksheets/sheet1.xml", sheet(invoice_rows)); zf.writestr("xl/worksheets/sheet2.xml", sheet(item_rows))
    return mem.getvalue()


def _register_text(anomaly: dict) -> str:
    """« n° · gravité · statut · titre [responsable ; décision : justification] » pour une cellule de tableur."""
    decision = anomaly.get("decision") or {}
    notes = "; ".join(filter(None, [
        anomaly["assignee"] and f"responsable {anomaly['assignee']}",
        decision and f"{decision.get('actor') or 'automatique'} : {decision.get('reason') or ''}".strip()]))
    return (f"#{anomaly['id']} · {anomaly['severity']} · {anomaly['status']} · {anomaly['title']}"
            + (f" [{notes}]" if notes else ""))


def to_csv(records: list[dict]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)
    for r in records:
        f, v, p = r["fields"], r["validation"], r["provenance"]
        writer.writerow([
            r["invoice_id"], r["document_id"], safe_cell(r["filename"]), safe_cell(f["invoice_number"]), f["invoice_date"] or "",
            safe_cell(f["supplier"]), safe_cell(f["customer"]), f["subtotal_ht"] or "", f["vat_amount"] or "", f["total_ttc"] or "",
            safe_cell(f["currency"]), v["status"], v["requires_review"], "" if p["amounts_consistent"] is None else p["amounts_consistent"],
            safe_cell(p["extraction_method"]), safe_cell(p["text_source"]), safe_cell(";".join(p["ocr_engines"]) if p["ocr_engines"] else ""),
            safe_cell(";".join(p["withheld_fields"])), safe_cell(" | ".join(r["anomalies"])), len(v["human_corrections"]),
            safe_cell(";".join(sorted({c["field"] for c in v["human_corrections"]}))), p["extracted_at"] or "",
            safe_cell(" | ".join(r["open_anomalies"])),
            safe_cell(" | ".join(f'{a["message"]} [{a["reason"]} ; {a["by"] or ""}]' for a in r["accepted_anomalies"])),
            safe_cell(" | ".join(r["resolved_anomalies"])),
            safe_cell(" | ".join(_register_text(a) for a in r.get("register", []) if a["status"] in
                                 ("open", "in_progress"))),
            safe_cell(" | ".join(_register_text(a) for a in r.get("register", []) if a["status"] in
                                 ("resolved", "rejected"))),
        ])
    return "\ufeff" + buffer.getvalue()
