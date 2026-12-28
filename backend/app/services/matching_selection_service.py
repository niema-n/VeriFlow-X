"""SM.02 : sélection automatique des documents d'une facture, uniquement sur preuve écrite (numéro de commande).

Jamais de choix sur une ressemblance : sans référence, avec plusieurs commandes portant le même numéro ou sans
commande correspondante, le moteur s'abstient et propose des candidats à une personne.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.document import Document
from backend.app.schemas.document import DocumentType
from backend.app.services import line_item_extraction_service as a1
from backend.app.services import matching_history, matching_service
from backend.app.services import procurement_extraction_service as b1


MAX_DELIVERIES, MAX_ORDERS, SUGGESTIONS = 50, 5, 3


def _procurement_documents(db: Session, path_of, document_type: str, unreadable: list) -> list:
    documents = db.execute(select(Document.id, Document.filename, Document.supplier)
                           .where(Document.document_type == document_type).order_by(Document.id)).all()
    found = []
    for document_id, filename, supplier in documents:
        path = path_of(filename)
        if path is None or path.suffix.lower() != ".pdf":
            unreadable.append(document_id)
            continue
        try:
            extraction = matching_history.procurement(path, document_type)
        except Exception:
            unreadable.append(document_id)
            continue
        found.append({"document_id": document_id, "path": path, "extraction": extraction, "supplier": supplier})
    return found


def outcome(status, reason, **values):
    return {"status": status, "reason": reason, "purchase_order_document_ids": [], "delivery_note_document_ids": [],
            "candidates": [], "missing_documents": [], "unreadable_document_ids": [], **values}


def deliveries_citing(db: Session, order_paths, path_of) -> list[int]:
    """Bons de livraison enregistrés qui citent le numéro d'une de ces commandes."""
    numbers = set()
    for path in order_paths:
        extraction = matching_history.procurement(path, b1.PURCHASE_ORDER)
        numbers.add(matching_service.ref_key(extraction.get("document_number")))
    numbers.discard(None)
    if not numbers:
        return []
    notes = _procurement_documents(db, path_of, DocumentType.DELIVERY_NOTE.value, [])
    return [n["document_id"] for n in notes
            if matching_service.ref_key(n["extraction"].get("purchase_order_reference")) in numbers]


def suggest(db: Session, invoice_path, path_of) -> dict:
    """path_of(nom stocké) → chemin lisible ou None. Résultat : selected | ambiguous | missing_order | abstained."""
    reference = matching_service.read_invoice_order_reference(invoice_path)
    unreadable: list = []
    orders = _procurement_documents(db, path_of, DocumentType.PURCHASE_ORDER.value, unreadable)
    wanted = {matching_service.ref_key(c) for c in reference["candidates"]}

    def view(order):
        return {"document_id": order["document_id"], "document_number": order["extraction"].get("document_number"),
                "supplier": order["extraction"].get("supplier") or order["supplier"]}

    if not wanted:
        lines = a1.extract_line_items(invoice_path).get("lines", [])
        references = {matching_service.ref_key(line.get("reference")) for line in lines} - {None}
        scored = sorted(((len(references & {matching_service.ref_key(l.get("reference"))
                                            for l in order["extraction"]["lines"]}), order) for order in orders),
                        key=lambda item: (-item[0], item[1]["document_id"]))
        candidates = [{**view(order), "common_references": common} for common, order in scored if common][:SUGGESTIONS]
        return outcome("abstained", "Aucun numéro de commande lu sur la facture : choisissez la commande.",
                       candidates=candidates, unreadable_document_ids=unreadable)
    matched = [o for o in orders if matching_service.ref_key(o["extraction"].get("document_number")) in wanted]
    numbers = [matching_service.ref_key(o["extraction"].get("document_number")) for o in matched]
    if not matched:
        return outcome("missing_order", "Aucun bon de commande enregistré ne porte le numéro cité : "
                       + ", ".join(reference["candidates"]) + ".", missing_documents=["purchase_order"],
                       unreadable_document_ids=unreadable)
    if len(set(numbers)) != len(numbers):
        return outcome("ambiguous", "Plusieurs bons de commande portent le même numéro : choisissez le bon.",
                       candidates=[view(o) for o in matched], unreadable_document_ids=unreadable)
    if len(matched) > MAX_ORDERS:
        return outcome("ambiguous", f"Plus de {MAX_ORDERS} commandes citées : sélection manuelle.",
                       candidates=[view(o) for o in matched], unreadable_document_ids=unreadable)
    notes = _procurement_documents(db, path_of, DocumentType.DELIVERY_NOTE.value, unreadable)
    deliveries = [n["document_id"] for n in notes
                  if matching_service.ref_key(n["extraction"].get("purchase_order_reference")) in set(numbers)]
    if len(deliveries) > MAX_DELIVERIES:
        return outcome("ambiguous", f"Plus de {MAX_DELIVERIES} bons de livraison : sélection manuelle.",
                       unreadable_document_ids=unreadable)
    missing = [] if deliveries else ["delivery_note"]
    if wanted - set(numbers):
        missing.append("purchase_order")
    return outcome("selected", "Documents reliés par le numéro de commande cité.",
                   purchase_order_document_ids=[o["document_id"] for o in matched],
                   delivery_note_document_ids=deliveries, candidates=[view(o) for o in matched],
                   missing_documents=missing, unreadable_document_ids=unreadable)
