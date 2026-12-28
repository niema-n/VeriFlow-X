"""C1 : source des lignes de facture utilisées par le rapprochement B2 (lecture seule).

Règle de sélection :
1. Lignes A2 enregistrées pour la facture : elles sont la source, lues dans un instantané (facture, lignes,
   corrections). Le PDF est extrait de nouveau et comparé champ par champ ; une divergence, une extraction
   impossible, un instantané modifié pendant l'analyse ou un fichier modifié empêchent toute confirmation.
2. Aucune ligne enregistrée : extraction A1 courante, marquée comme provenance temporaire.
3. Dans les deux cas, les valeurs d'en-tête enregistrées (éventuellement corrigées par un humain) priment :
   devise et total HT. Elles ne sont jamais écrasées ; un désaccord est signalé, jamais résolu.
Aucune écriture : ni lignes, ni corrections, ni validation_status. Le moteur B2 reste indépendant de la base ;
ce module est l'adaptateur entre les données persistées et son contrat d'entrée.
"""

import hashlib
import json
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.invoice import Invoice
from backend.app.models.invoice_correction import InvoiceCorrection
from backend.app.models.invoice_item import InvoiceItem
from backend.app.schemas.invoice_correction import EDITABLE_FIELDS
from backend.app.services import line_item_extraction_service as a1
from backend.app.services import line_review_service, matching_history, matching_service
from backend.app.services import procurement_extraction_service as b1
from backend.app.services.invoice_line_item_service import COMPARED_FIELDS, DECIMAL_FIELDS


PERSISTED, TEMPORARY, REVIEWED = "persisted_a2", "a1_extraction_temporary", "human_line_review"
LIMITATION = ("Contrôle multi-factures : seules les autres factures dont le rapprochement a été enregistré sont "
              "déduites des quantités de la commande.")


def _text(value):
    return None if value is None else str(value)


# --- Instantané de la base ----------------------------------------------------------------------------------

def take_snapshot(db: Session, document_id: int) -> dict:
    """Facture, lignes A2 et corrections, copiées en valeurs simples, avec une empreinte de l'ensemble."""
    fresh = {"populate_existing": True}
    invoice = db.scalar(select(Invoice).where(Invoice.document_id == document_id).execution_options(**fresh))
    snapshot = {"invoice": None, "items": [], "corrections": []}
    if invoice is not None:
        snapshot["invoice"] = {"id": invoice.id, "document_id": invoice.document_id,
                               "validation_status": invoice.validation_status,
                               "requires_review": invoice.requires_review,
                               **{field: getattr(invoice, field) for field in EDITABLE_FIELDS}}
        items = db.scalars(select(InvoiceItem).where(InvoiceItem.invoice_id == invoice.id)
                           .order_by(InvoiceItem.line_number, InvoiceItem.id).execution_options(**fresh))
        snapshot["items"] = [{"id": item.id, **{f: getattr(item, f) for f in COMPARED_FIELDS},
                              "confidence": item.confidence, "extraction_version": item.extraction_version,
                              "source": item.source} for item in items]
        corrections = db.scalars(select(InvoiceCorrection).where(InvoiceCorrection.invoice_id == invoice.id)
                                 .order_by(InvoiceCorrection.id).execution_options(**fresh))
        snapshot["corrections"] = [{"id": c.id, "field_name": c.field_name, "old_value": c.old_value,
                                    "new_value": c.new_value, "corrected_at": _text(c.corrected_at)}
                                   for c in corrections]
    canonical = json.dumps(snapshot, default=str, sort_keys=True, ensure_ascii=False)
    snapshot["fingerprint"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return snapshot


def file_digests(paths) -> list[str]:
    digests = []
    for path in paths:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        digests.append(digest.hexdigest())
    return digests


# --- Adaptateur InvoiceItem → contrat de ligne du moteur ----------------------------------------------------

def item_to_line(item: dict, currency: str | None = None) -> dict:
    """Ligne persistée au format attendu par B2. Les nuls restent nuls ; le contrôle arithmétique est recalculé
    (il n'est pas stocké) et dégrade la confiance s'il n'est pas concluant."""
    quantity, price, discount, total = (item[f] for f in ("quantity", "unit_price", "discount_percent", "line_total"))
    if None in (quantity, price, total):
        arithmetic = "not_checkable"
    else:
        expected = a1.round_amount(quantity * price * (Decimal("100") - (discount or Decimal("0"))) / Decimal("100"),
                                   currency, total)
        arithmetic = "ok" if abs(total - expected) <= a1.line_tolerance(currency, total) else "mismatch"
    confidence = item["confidence"]
    if confidence is not None and arithmetic != "ok":
        confidence = "low" if arithmetic == "mismatch" else "medium"
    return {"id": item["id"], "provenance": PERSISTED, "line_number": item["line_number"],
            "reference": item["reference"], "description": item["description"], "quantity": _text(quantity),
            "unit": item["unit"], "unit_price": _text(price), "discount_percent": _text(discount),
            "line_total": _text(total), "vat_rate": _text(item["vat_rate"]), "vat_amount": _text(item["vat_amount"]),
            "confidence": confidence, "issues": ["arithmetic_mismatch"] if arithmetic == "mismatch" else [],
            "checks": {"arithmetic": {"status": arithmetic}}, "source": item["source"],
            "extraction_version": item["extraction_version"]}


def subtotal_check(lines, recorded_subtotal):
    totals = [Decimal(l["line_total"]) if l.get("line_total") is not None else None for l in lines]
    calculated = sum(totals, Decimal("0")) if totals and None not in totals else None
    if None in (calculated, recorded_subtotal):
        status = "not_checkable"
    else:
        status = "ok" if calculated == Decimal(recorded_subtotal) else "mismatch"
    return {"code": "subtotal_ht_vs_lines", "status": status, "calculated": _text(calculated),
            "document": _text(recorded_subtotal)}


def persisted_extraction(snapshot: dict, current: dict | None) -> dict:
    invoice = snapshot["invoice"]
    lines = [item_to_line(item, invoice["currency"]) for item in snapshot["items"]]
    check = subtotal_check(lines, invoice["subtotal_ht"])
    complete = all(l["confidence"] == "high" for l in lines) and check["status"] != "mismatch"
    currency = invoice["currency"] or (current or {}).get("currency")
    return {"status": "complete" if complete else "partial", "currency": currency, "lines": lines,
            "checks": [check], "message": None, "version": "A2-snapshot"}


def compare_with_current(items: list[dict], current: dict | None):
    """Lignes enregistrées / extraction courante : (identical | divergent | unavailable, différences)."""
    if current is None or current.get("status") == "abstained":
        return "unavailable", []
    saved = {item["line_number"]: item for item in items}
    fresh = {line["line_number"]: line for line in current.get("lines", [])}
    differences = []
    for number in sorted(set(saved) | set(fresh)):
        if number not in fresh or number not in saved:
            differences.append({"line_number": number, "field": "line",
                                "saved": "présente" if number in saved else "absente",
                                "current": "présente" if number in fresh else "absente"})
            continue
        for field in COMPARED_FIELDS[1:]:
            stored, extracted = saved[number][field], fresh[number].get(field)
            if field in DECIMAL_FIELDS:
                same = stored is None and extracted is None or (
                    None not in (stored, extracted) and Decimal(stored) == Decimal(extracted))
            else:
                same = stored == extracted
            if not same:
                differences.append({"line_number": number, "field": field, "saved": _text(stored),
                                    "current": _text(extracted)})
    return ("identical" if not differences else "divergent"), differences


# --- Entrée « facture » du moteur ---------------------------------------------------------------------------

def build_invoice_input(document_id, snapshot, current, order_reference, *, stable, files_unchanged,
                        current_error=False, reviewed=None):
    blocking, review, notes = [], [], [LIMITATION]
    invoice, items = snapshot["invoice"], snapshot["items"]
    if not stable:
        blocking.append("Facture, lignes ou corrections modifiées pendant l'analyse : instantané incohérent.")
    if not files_unchanged:
        blocking.append("Fichier d'un document modifié pendant l'analyse.")
    if reviewed is not None:  # une revue de lignes existe : elle seule fait foi, ou le rapprochement est bloqué
        provenance = REVIEWED
        consistency, differences = "not_compared", []
        lines = [item_to_line(item, invoice["currency"]) for item in reviewed["lines"] or []]
        if reviewed["blocking"]:
            blocking.append(reviewed["blocking"])
            extraction = {"status": "abstained", "currency": None, "lines": [], "checks": [],
                          "message": reviewed["blocking"]}
        else:
            extraction = {"status": "complete", "lines": lines, "message": None,
                          "currency": (invoice or {}).get("currency") or reviewed["currency"],
                          "checks": [subtotal_check(lines, (invoice or {}).get("subtotal_ht"))]}
            notes.append(f"Lignes validées par une personne ({reviewed['validated_by'] or 'mode local'}).")
    elif invoice is not None and items:
        provenance = PERSISTED
        extraction = persisted_extraction(snapshot, current)
        consistency, differences = compare_with_current(items, current)
        if consistency == "divergent":
            blocking.append("Lignes enregistrées différentes de l'extraction courante du PDF : divergence signalée, "
                            "jamais résolue automatiquement.")
        elif consistency == "unavailable":
            blocking.append("Extraction courante du PDF impossible : cohérence avec les lignes enregistrées non "
                            "vérifiable.")
        versions = sorted({str(i["extraction_version"]) for i in items})
        if versions != [a1.VERSION]:
            notes.append(f"Lignes enregistrées par la version {', '.join(versions)} ; extraction courante "
                         f"{a1.VERSION}.")
        if extraction["checks"][0]["status"] == "mismatch":
            review.append("Total HT enregistré différent de la somme des lignes enregistrées.")
        if current and invoice["currency"] and current.get("currency") and current["currency"] != invoice["currency"]:
            notes.append(f"Devise enregistrée {invoice['currency']} retenue (extraction courante : "
                         f"{current['currency']}).")
    else:
        provenance = TEMPORARY
        consistency, differences = "not_compared", []
        if current is None or current_error:
            extraction = {"status": "abstained", "currency": None, "lines": [], "checks": [],
                          "message": "Extraction A1 de la facture impossible."}
        else:
            extraction = {**current, "lines": [{**line, "provenance": TEMPORARY} for line in current["lines"]]}
        notes.append("Lignes issues d'une extraction A1 temporaire, non enregistrées (A2) : provenance provisoire.")
        if invoice is not None and extraction["status"] != "abstained":
            if invoice["currency"] and extraction.get("currency") != invoice["currency"]:
                notes.append(f"Devise enregistrée {invoice['currency']} retenue au lieu de "
                             f"{extraction.get('currency')} (valeur extraite).")
                extraction["currency"] = invoice["currency"]
            if subtotal_check(extraction["lines"], invoice["subtotal_ht"])["status"] == "mismatch":
                review.append("Total HT enregistré différent de la somme des lignes extraites.")
    if invoice is not None:
        if invoice["validation_status"] == "rejected":
            review.append("Facture rejetée : le rapprochement ne peut rien confirmer.")
        elif invoice["validation_status"] == "approved":
            notes.append("Facture déjà approuvée : statut inchangé ; ce rapprochement n'est pas une approbation.")
        if snapshot["corrections"]:
            notes.append("Corrections humaines prises en compte (valeurs enregistrées) : "
                         + ", ".join(sorted({c["field_name"] for c in snapshot["corrections"]})) + ".")
    source = {
        "provenance": provenance,
        "invoice_id": invoice["id"] if invoice else None,
        "validation_status": invoice["validation_status"] if invoice else None,
        "invoice_requires_review": invoice["requires_review"] if invoice else None,
        "saved_line_count": len(items),
        "corrections": snapshot["corrections"],
        "current_extraction": {"status": current.get("status") if current else None, "consistency": consistency,
                               "differences": differences},
        "snapshot": {"stable": stable, "fingerprint": snapshot["fingerprint"]},
        "files_unchanged": files_unchanged,
        "blocking": blocking, "review": review, "notes": notes,
    }
    return {"document_id": document_id, "extraction": extraction, "order_reference": order_reference,
            "source": source}


def _extract_invoice(path):
    return a1.extract_line_items(path)


def collect(db: Session, invoice, purchase_order, delivery_notes, extra_orders=(), unselected=()) -> dict:
    """Lecture des sources (partie lente, sans verrou) : entrées du moteur, sans historique.
    invoice, purchase_order : (document_id, chemin) ; delivery_notes, extra_orders : listes de tels couples."""
    invoice_id, invoice_path = invoice
    orders = [purchase_order, *extra_orders]
    paths = [invoice_path, *[path for _, path in orders], *[path for _, path in delivery_notes]]
    before = take_snapshot(db, invoice_id)
    reviewed = line_review_service.matching_lines(db, invoice_id)
    ids = [invoice_id, *[i for i, _ in orders], *[i for i, _ in delivery_notes]]
    declared = matching_history.declared_suppliers(db, ids)
    db.rollback()  # aucune transaction ouverte pendant les extractions
    digests_before = file_digests(paths)
    current, current_error = None, False
    try:
        current = _extract_invoice(invoice_path)
    except Exception:
        current_error = True
    order_reference = matching_service.read_invoice_order_reference(invoice_path)
    order_inputs = []
    for document_id, path in orders:
        extraction = matching_history.procurement(path, b1.PURCHASE_ORDER)
        order_inputs.append({"document_id": document_id, "extraction": extraction,
                             "supplier": extraction.get("supplier"), "declared_supplier": declared.get(document_id),
                             "cancelled": matching_history.document_marks(path)["cancelled"]})
    deliveries = []
    for document_id, path in delivery_notes:
        extraction = matching_history.procurement(path, b1.DELIVERY_NOTE)
        marks = matching_history.document_marks(path)
        deliveries.append({"document_id": document_id, "extraction": extraction,
                           "supplier": extraction.get("supplier"), "declared_supplier": declared.get(document_id),
                           "cancelled": marks["cancelled"], "kind": "return" if marks["return"] else "delivery"})
    marks = matching_history.document_marks(invoice_path)
    digests_after = file_digests(paths)
    after = take_snapshot(db, invoice_id)
    db.rollback()
    invoice_input = build_invoice_input(invoice_id, before, current, order_reference,
                                        stable=before["fingerprint"] == after["fingerprint"],
                                        files_unchanged=digests_before == digests_after,
                                        current_error=current_error, reviewed=reviewed)
    record = before["invoice"] or {}
    negative = record.get("total_ttc") is not None and Decimal(record["total_ttc"]) < 0
    invoice_input.update(
        supplier=record.get("supplier_name"), invoice_number=record.get("invoice_number"),
        kind="credit_note" if marks["credit_note"] or negative else "invoice", cancelled=marks["cancelled"],
        totals={k: _text(record.get(k)) for k in ("subtotal_ht", "vat_amount", "total_ttc")} if record else None)
    return {"invoice": invoice_input, "orders": order_inputs, "deliveries": deliveries,
            "unselected_deliveries": list(unselected)}


def evaluate(db: Session, inputs: dict, *, require_delivery: bool = False) -> dict:
    """Partie rapide : historique multi-factures et doublons lus maintenant, puis moteur pur."""
    invoice = inputs["invoice"]
    order_ids = [o["document_id"] for o in inputs["orders"]]
    history = matching_history.consumption(db, order_ids, invoice["document_id"])
    invoice = {**invoice, "duplicate_of": matching_history.duplicate_invoices(db, invoice)}
    orders = inputs["orders"]
    result = matching_service.match_documents(invoice, orders if len(orders) > 1 else orders[0], inputs["deliveries"],
                                              history=history, require_delivery=require_delivery,
                                              unselected_deliveries=inputs.get("unselected_deliveries", ()))
    result["history"] = [{"purchase_order_document_id": order_id, "article_key": key, "quantity": str(quantity)}
                         for (order_id, key), quantity in sorted(history.items())]
    return result


def preview_matching_from_sources(db: Session, invoice, purchase_order, delivery_notes, extra_orders=(),
                                  unselected=()) -> dict:
    result = evaluate(db, collect(db, invoice, purchase_order, delivery_notes, extra_orders, unselected))
    db.rollback()
    return result
