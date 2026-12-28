"""P7.B2.2 — saisie, correction et validation humaines des lignes d'une facture.

La revue part d'un instantané de la lecture (cellules et zones sur le document), qui reste intact. Les corrections
portent sur une copie et sont historisées cellule par cellule. Les contrôles financiers sont recalculés à chaque
lecture, contre le sous-total enregistré sur la facture. Seules des lignes validées ET toujours cohérentes sont
admissibles au rapprochement ; aucune réextraction ne touche cette table.
"""

import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.models.invoice import Invoice
from backend.app.models.line_review import LineReview, LineReviewEvent
from backend.app.services import document_analysis_service, document_representation as representation
from backend.app.services import line_item_extraction_service as a1

TEXT_FIELDS = {"description": 500, "reference": 100, "unit": 30}
NUMBER_FIELDS = {"quantity": Decimal("999999999"), "unit_price": Decimal("9999999999"),
                 "discount_percent": Decimal("100"), "line_total": Decimal("9999999999")}
FIELDS = (*TEXT_FIELDS, *NUMBER_FIELDS)
NUMBER = re.compile(r"\d{1,11}(\.\d{1,4})?")


class ReviewError(ValueError):
    status = 409


class ReviewNotFound(ReviewError):
    status = 404


class InvalidValue(ReviewError):
    status = 422


def _decimal(value):
    return None if value in (None, "") else Decimal(str(value))


def _clean(field: str, value) -> str | None:
    text = None if value is None else " ".join(str(value).split())
    if not text:
        return None
    if field in TEXT_FIELDS:
        if len(text) > TEXT_FIELDS[field] or not text.isprintable():
            raise InvalidValue("Texte trop long ou non imprimable.")
        return text
    text = text.replace(",", ".")
    if not NUMBER.fullmatch(text):
        raise InvalidValue("Nombre positif attendu (au plus quatre décimales).")
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise InvalidValue("Nombre illisible.") from None
    if number > NUMBER_FIELDS[field]:
        raise InvalidValue("Valeur hors limites.")
    return text


def _snapshot(analysis: dict) -> tuple[list, str | None, str | None]:
    table = analysis.get("table") or {}
    pages = {page["number"]: page for page in (analysis.get("analysis") or {}).get("representation") or []}
    lines = []
    for index, line in enumerate(table.get("lines") or [], start=1):
        source = line.get("source") or {}
        page = pages.get(source.get("page"))
        cells = {}
        for name, words in (source.get("cells") or {}).items():
            boxes = [word["bbox"] for word in words if word.get("bbox")]
            area = None
            if page and boxes:
                area = representation.to_source(page, [min(b[0] for b in boxes), min(b[1] for b in boxes),
                                                       max(b[2] for b in boxes), max(b[3] for b in boxes)])
            cells[name] = {"text": " ".join(word["text"] for word in words), "area": area}
        lines.append({"line_number": index, "page": source.get("page"), "cells": cells, "excluded": False,
                      "added": False, "ocr_confidence": line.get("ocr_confidence"),
                      **{field: None if line.get(field) is None else str(line[field]) for field in FIELDS}})
    return lines, table.get("currency"), table.get("method")


def get_review(db: Session, document_id: int) -> LineReview | None:
    return db.scalar(select(LineReview).where(LineReview.document_id == document_id))


def _require(db: Session, document_id: int) -> LineReview:
    review = get_review(db, document_id)
    if review is None:
        raise ReviewNotFound("Aucune revue des lignes pour ce document.")
    return review


def open_review(db: Session, document_id: int, file_path: Path, cache_dir: Path, actor: str | None) -> LineReview:
    """Crée la revue une seule fois ; l'appeler à nouveau rend la revue existante, corrections comprises."""
    existing = get_review(db, document_id)
    if existing is not None:
        return existing
    db.rollback()  # aucune transaction ouverte pendant la lecture du document
    lines, currency, method = _snapshot(document_analysis_service.analyze_cached(file_path, cache_dir))
    review = LineReview(document_id=document_id, original=lines, lines=lines, currency=currency, method=method)
    db.add(review)
    try:
        db.flush()
        db.add(LineReviewEvent(review_id=review.id, version=1, action="created", actor=actor,
                               new_value=f"{len(lines)} ligne(s) lue(s)"))
        db.commit()
    except IntegrityError:  # ouverture concurrente : la première gagne
        db.rollback()
        return _require(db, document_id)
    return review


def _store(db: Session, review: LineReview, expected_version: int, events: list[dict], **values):
    """Verrou optimiste : une version périmée est refusée, rien n'est écrasé."""
    result = db.execute(update(LineReview).where(LineReview.id == review.id, LineReview.version == expected_version)
                        .values(version=expected_version + 1, **values)
                        .execution_options(synchronize_session=False))
    if result.rowcount != 1:
        db.rollback()
        raise ReviewError("La revue a été modifiée entre-temps : rechargez-la.")
    for event in events:
        db.add(LineReviewEvent(review_id=review.id, version=expected_version + 1, **event))
    db.commit()
    db.expire_all()


def _draft(db: Session, document_id: int) -> LineReview:
    review = _require(db, document_id)
    if review.status != "draft":
        raise ReviewError("Revue validée : un validateur doit la rouvrir avant toute modification.")
    return review


def _line(lines: list, number: int) -> dict:
    line = next((item for item in lines if item["line_number"] == number), None)
    if line is None:
        raise ReviewNotFound("Ligne introuvable.")
    return line


def correct_line(db: Session, document_id: int, number: int, changes: dict, reason: str, expected_version: int,
                 actor: str | None):
    review = _draft(db, document_id)
    lines = [dict(item) for item in review.lines]
    line = _line(lines, number)
    events = []
    for field, value in changes.items():
        if field not in FIELDS and field != "excluded":
            raise InvalidValue("Champ de ligne inconnu.")
        new = bool(value) if field == "excluded" else _clean(field, value)
        if new != line.get(field):
            events.append({"action": "corrected", "actor": actor, "line_number": number, "field": field,
                           "old_value": None if line.get(field) is None else str(line[field]),
                           "new_value": None if new is None else str(new), "reason": reason})
            line[field] = new
    if not events:
        raise InvalidValue("Aucune valeur modifiée.")
    _store(db, review, expected_version, events, lines=lines)


def add_line(db: Session, document_id: int, values: dict, reason: str, expected_version: int, actor: str | None):
    """Ligne manquée par la lecture : saisie par une personne, sans preuve géométrique."""
    review = _draft(db, document_id)
    number = max((item["line_number"] for item in review.lines), default=0) + 1
    line = {"line_number": number, "page": None, "cells": {}, "excluded": False, "added": True,
            "ocr_confidence": None, **{field: _clean(field, values.get(field)) for field in FIELDS}}
    if not line["description"]:
        raise InvalidValue("La désignation est obligatoire.")
    _store(db, review, expected_version,
           [{"action": "added", "actor": actor, "line_number": number, "new_value": line["description"],
             "reason": reason}], lines=[*review.lines, line])


def line_check(line: dict, currency: str | None = None) -> str:
    quantity, price, total = (_decimal(line.get(f)) for f in ("quantity", "unit_price", "line_total"))
    if None in (quantity, price, total) or not line.get("description"):
        return "incomplete"
    discount = _decimal(line.get("discount_percent")) or Decimal("0")
    expected = a1.round_amount(quantity * price * (Decimal("100") - discount) / Decimal("100"), currency, total)
    return "ok" if abs(total - expected) <= a1.line_tolerance(currency, total) else "mismatch"


def controls(db: Session, review: LineReview) -> dict:
    invoice = db.scalar(select(Invoice).where(Invoice.document_id == review.document_id)
                        .execution_options(populate_existing=True))
    kept = [line for line in review.lines if not line["excluded"]]
    totals = [_decimal(line.get("line_total")) for line in kept]
    computed = None if not kept or None in totals else sum(totals)
    subtotal = None if invoice is None else invoice.subtotal_ht
    currency = (None if invoice is None else invoice.currency) or review.currency
    rounded = lambda value: a1.round_amount(value, currency, value)
    problems = []
    if not kept:
        problems.append("Aucune ligne retenue.")
    for line in kept:
        check = line_check(line, currency)
        if check != "ok":
            problems.append(f"Ligne {line['line_number']} : " + (
                "valeurs manquantes." if check == "incomplete" else "quantité × prix − remise ne donne pas le montant."))
    if invoice is None:
        problems.append("Facture non enregistrée : aucun sous-total à comparer.")
    elif invoice.validation_status == "rejected":
        problems.append("Facture rejetée.")
    if subtotal is None and invoice is not None:
        problems.append("Sous-total HT absent sur la facture : corrigez-le dans la revue des champs.")
    elif subtotal is not None and computed is not None and rounded(computed) != rounded(subtotal):
        problems.append(f"Somme des lignes {rounded(computed)} différente du sous-total {rounded(subtotal)}.")
    return {"computed_sum": None if computed is None else str(rounded(computed)),
            "invoice_subtotal": None if subtotal is None else str(rounded(subtotal)),
            "problems": problems, "admissible": not problems}


def validate(db: Session, document_id: int, expected_version: int, actor: str | None, four_eyes: bool):
    review = _draft(db, document_id)
    problems = controls(db, review)["problems"]
    if problems:
        raise ReviewError("Validation impossible : " + " ".join(problems[:3]))
    if actor and four_eyes and db.scalar(select(LineReviewEvent.id).where(
            LineReviewEvent.review_id == review.id, LineReviewEvent.actor == actor,
            LineReviewEvent.action.in_(("corrected", "added"))).limit(1)) is not None:
        raise ReviewError("Séparation des tâches : l'auteur d'une correction ne peut pas valider ces lignes.")
    _store(db, review, expected_version, [{"action": "validated", "actor": actor}], status="validated",
           validated_by=actor, validated_at=datetime.now(timezone.utc))


def reopen(db: Session, document_id: int, reason: str, expected_version: int, actor: str | None):
    review = _require(db, document_id)
    if review.status != "validated":
        raise ReviewError("La revue n'est pas validée.")
    _store(db, review, expected_version, [{"action": "reopened", "actor": actor, "reason": reason}], status="draft",
           validated_by=None, validated_at=None)


def view(db: Session, document_id: int) -> dict:
    review = get_review(db, document_id)
    if review is None:
        return {"document_id": document_id, "exists": False}
    originals = {line["line_number"]: line for line in review.original}
    invoice_currency = db.scalar(select(Invoice.currency).where(Invoice.document_id == document_id))
    lines = [{**line, "check": line_check(line, invoice_currency or review.currency),
              "original": {f: originals[line["line_number"]].get(f) for f in FIELDS}
              if line["line_number"] in originals else None} for line in review.lines]
    events = db.scalars(select(LineReviewEvent).where(LineReviewEvent.review_id == review.id)
                        .order_by(LineReviewEvent.id))
    return {"document_id": document_id, "exists": True, "status": review.status, "version": review.version,
            "currency": review.currency, "method": review.method, "validated_by": review.validated_by,
            "lines": lines, "controls": controls(db, review),
            "history": [{"version": e.version, "action": e.action, "actor": e.actor, "line_number": e.line_number,
                         "field": e.field, "old": e.old_value, "new": e.new_value, "reason": e.reason,
                         "at": e.created_at.isoformat()} for e in events]}


def matching_lines(db: Session, document_id: int) -> dict | None:
    """Pour le rapprochement : None (pas de revue) ; sinon lignes admissibles ou motif de blocage."""
    review = get_review(db, document_id)
    if review is None:
        return None
    if review.status != "validated":
        return {"lines": None, "blocking": "Revue des lignes en cours : lignes non validées, rapprochement bloqué."}
    if not controls(db, review)["admissible"]:
        return {"lines": None, "blocking": "Lignes validées devenues incohérentes avec la facture : rapprochement bloqué."}
    items = [{"id": line["line_number"], "line_number": line["line_number"], "confidence": "high",
              "extraction_version": "revue-humaine", "source": None, "vat_rate": None, "vat_amount": None,
              **{f: line.get(f) for f in TEXT_FIELDS},
              **{f: _decimal(line.get(f)) for f in NUMBER_FIELDS}}
             for line in review.lines if not line["excluded"]]
    return {"lines": items, "blocking": None, "currency": review.currency, "validated_by": review.validated_by}
