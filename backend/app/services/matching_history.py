"""Faits nécessaires au rapprochement au-delà du dossier sélectionné (lecture seule).

- quantités déjà facturées par d'autres factures sur les mêmes commandes (SM.05, SM.19) ;
- factures en double (même numéro, même fournisseur) ;
- mentions portées en titre d'un document : avoir, retour, annulation (SM.16) ;
- extraction des commandes et livraisons, mise en cache tant que le fichier ne change pas.
"""

import copy
import os
import re
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

import pymupdf
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models.document import Document
from backend.app.models.invoice import Invoice
from backend.app.models.matching_run import MatchingRun
from backend.app.services import line_item_extraction_service as a1
from backend.app.services import matching_service
from backend.app.services import procurement_extraction_service as b1


# Uniquement en tête de ligne d'un titre court : « avoir » est aussi un verbe courant dans les conditions de vente.
MARKS = {
    "credit_note": re.compile(r"^(facture d avoir|avoir( n| no| numero|$)|note de credit|credit note|credit memo)\b"),
    "return": re.compile(r"^(bon de retour|retour (de )?marchandises?|return note|goods return)\b"),
    "cancelled": re.compile(r"^(annulee?|document annule|facture annulee|commande annulee|bon annule|cancelled|"
                            r"void)$|^(facture|bon de commande|bon de livraison|invoice|purchase order)\b.{0,30}"
                            r"\b(annulee?|cancelled)$"),
}
MAX_TITLE = 60


def marks_from_lines(lines) -> dict:
    found = {name: False for name in MARKS}
    for line in lines:
        if len(line) > MAX_TITLE:
            continue
        text = a1.normalize(line)
        for name, pattern in MARKS.items():
            found[name] = found[name] or bool(pattern.search(text))
    return found


def document_marks(path: Path) -> dict:
    try:
        with pymupdf.open(path) as document:
            if document.page_count > a1.MAX_PAGES:
                return marks_from_lines([])
            lines = [line for page in document for line in page.get_text("text", sort=True).splitlines()]
    except Exception:
        return marks_from_lines([])
    return marks_from_lines([line.strip() for line in lines])


@lru_cache(maxsize=4096)
def _procurement(path: str, document_type: str, modified: int, size: int) -> dict:
    return b1.extract_procurement_document(Path(path), document_type)


def procurement(path: Path, document_type: str) -> dict:
    status = os.stat(path)
    return copy.deepcopy(_procurement(str(path), document_type, status.st_mtime_ns, status.st_size))


def declared_suppliers(db: Session, document_ids) -> dict:
    """Nom saisi à l'import : affichage seulement, jamais une preuve."""
    return dict(db.execute(select(Document.id, Document.supplier).where(Document.id.in_(document_ids))).all())


def latest_runs(db: Session):
    """Dernier enregistrement de chaque facture (un rapprochement validé ne peut pas être remplacé sans être
    d'abord annulé), sans le détail du résultat (volumineux)."""
    latest = select(func.max(MatchingRun.id)).group_by(MatchingRun.invoice_document_id)
    return db.execute(select(MatchingRun.invoice_document_id, MatchingRun.decision, MatchingRun.status,
                             MatchingRun.allocations).where(MatchingRun.id.in_(latest)))


def consumption(db: Session, order_ids, invoice_document_id: int) -> dict:
    """{(commande, article): quantité déjà facturée}. Comptent : les rapprochements approuvés des autres factures,
    et les rapprochements non décidés enregistrés AVANT le premier enregistrement de cette facture (ordre
    d'arrivée : deux factures ne se bloquent jamais l'une l'autre). Rejetés, annulés, bloqués : jamais."""
    orders = set(order_ids)
    first = db.scalar(select(func.min(MatchingRun.id)).where(MatchingRun.invoice_document_id == invoice_document_id))
    firsts = dict(db.execute(select(MatchingRun.invoice_document_id, func.min(MatchingRun.id))
                             .group_by(MatchingRun.invoice_document_id)).all())
    consumed: dict = {}
    for run in latest_runs(db):
        if run.invoice_document_id == invoice_document_id or run.decision in ("rejected", "cancelled"):
            continue
        if run.decision != "approved":
            if run.status in ("blocked", "not_matchable"):
                continue
            if first is not None and firsts[run.invoice_document_id] > first:
                continue
        for item in run.allocations or []:
            if item["purchase_order_document_id"] in orders:
                key = (item["purchase_order_document_id"], item["article_key"])
                consumed[key] = consumed.get(key, Decimal(0)) + Decimal(item["quantity"])
    return {key: value for key, value in consumed.items() if value > 0}


def duplicate_invoices(db: Session, invoice_input: dict) -> list[int]:
    number, supplier = invoice_input.get("invoice_number"), invoice_input.get("supplier")
    if not number or not supplier:
        return []
    rows = db.execute(select(Invoice.document_id, Invoice.supplier_name).where(
        func.lower(Invoice.invoice_number) == number.lower(), Invoice.document_id != invoice_input["document_id"],
        Invoice.validation_status != "rejected").order_by(Invoice.document_id)).all()
    own = matching_service.supplier_key(supplier)
    return [document_id for document_id, name in rows if matching_service.supplier_key(name) == own]
