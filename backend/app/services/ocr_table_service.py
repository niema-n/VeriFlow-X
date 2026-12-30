"""P7.B2 — lignes d'articles reconstruites depuis des mots OCR positionnés, et leur qualification.

La reconstruction est celle du module A1 (en-têtes, colonnes, continuations, contrôle quantité × prix − remise),
appliquée aux mots de la représentation commune. Une ligne n'est « qualifiée » que si tous ses mots sont lus avec
une confiance suffisante, que son arithmétique tombe juste et que la somme de toutes les lignes égale le sous-total
imprimé. Rien n'est enregistré : ce résultat est une proposition pour la revue humaine, jamais utilisée par le
rapprochement.
"""

from decimal import Decimal

from backend.app.services.document_representation import words_of
from backend.app.services.line_item_extraction_service import Extraction, group_rows

METHOD = "ocr_layout"
VERSION = "P7.2"
MIN_CONFIDENCE = 0.55


def _result(status, lines, reasons, page_count, *, extraction=None):
    return {"method": METHOD, "version": VERSION, "status": status, "page_count": page_count, "persisted": False,
            "abstention_reason": reasons[0] if status == "abstained" else None,
            "message": "Lignes non reconstruites : " + ", ".join(reasons) + "." if status == "abstained" else None,
            "lines": lines, "requires_review": True,
            "columns": extraction["columns"] if extraction else [],
            "currency": extraction["currency"] if extraction else None,
            "totals": extraction["totals"] if extraction else None,
            "checks": extraction["checks"] if extraction else [],
            "warnings": extraction["warnings"] if extraction else [],
            "qualification": {"status": status, "reasons": reasons,
                              "usable_for_matching": False}}


def preview_lines(pages, subtotal_ht=None):
    """pages : pages OCR de la représentation ; subtotal_ht : sous-total imprimé retenu par les contrôles."""
    rows = [(page["number"], group_rows(words_of(page), page["number"])) for page in pages if page["lines"]]
    scan = Extraction()
    scan.scan(rows)
    if not scan.columns_seen:
        return _result("abstained", [], ["no_table_header"], len(pages))
    if not scan.lines:
        return _result("abstained", [], ["no_line_items"], len(pages))
    extraction = scan.result(len(pages), [])
    scores = {(page["number"], tuple(token["box"])): token["conf"]
              for page in pages for line in page["lines"] for token in line}
    reasons, lines = [], extraction["lines"]
    for line in lines:
        cells = line["source"]["cells"].values()
        found = [scores.get((line["source"]["page"], tuple(word["bbox"]))) for words in cells for word in words]
        confidence = min((score for score in found if score is not None), default=None)
        line["ocr_confidence"] = confidence
        line["qualified"] = (line["confidence"] == "high" and confidence is not None and confidence >= MIN_CONFIDENCE
                             and line["line_total"] is not None)
    if not all(line["qualified"] for line in lines):
        reasons.append("unqualified_line")
    amounts = [line["line_total"] for line in lines]
    printed = subtotal_ht if subtotal_ht is not None else extraction["totals"]["document_subtotal_ht"]
    if printed is None:
        reasons.append("no_printed_subtotal")
    elif None in amounts or sum(map(Decimal, amounts)) != Decimal(printed):
        reasons.append("lines_sum_differs_from_subtotal")
    if reasons:
        for line in lines:  # la qualification est celle du tableau entier : une ligne manquée invalide l'ensemble
            line["qualified"] = False
    return _result("review_required" if reasons else "qualified", lines, reasons, len(pages), extraction=extraction)
