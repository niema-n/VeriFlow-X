"""B1 : extraction des bons de commande et des bons de livraison (PDF à texte natif, lecture seule).

Le moteur de tableaux A1 (line_item_extraction_service) sert de socle et n'est pas modifié :
lecture des mots et reconstruction des lignes, affectation aux colonnes (désignations débordantes comprises),
lecture des nombres en Decimal (formats français/anglais, ambiguïtés), cellules monétaires, votes de format,
lecture des totaux et calcul d'une ligne valorisée (build_line).

Ce module ajoute uniquement :
- le vocabulaire des quantités commandées, livrées et restant à livrer ;
- la règle d'en-tête propre à chaque type (un bon de livraison se lit sans colonne monétaire) ;
- la ligne de bon de livraison (quantités, jamais de prix ni de quantité commandée déduits) ;
- les champs de document (numéro, date, commande associée, fournisseur, références liées), lus uniquement
  sur des libellés explicites.
"""

import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pymupdf

from backend.app.services import line_item_extraction_service as a1
from backend.app.services.line_item_extraction_service import (
    Cell,
    Column,
    Extraction,
    Word,
    assign,
    group_rows,
    money,
    normalize,
    number_format,
    resolve,
    line_tolerance,
    round_amount,
    split_label_value,
)


METHOD = a1.METHOD
VERSION = "B1.2-final"
PURCHASE_ORDER, DELIVERY_NOTE = "purchase_order", "delivery_note"
SUPPORTED_TYPES = (PURCHASE_ORDER, DELIVERY_NOTE)

# Vocabulaire ajouté au socle A1 (testé avant lui) : quantités explicitement qualifiées et références.
EXTRA_COLUMN_PATTERNS = (
    ("backorder_quantity", r"((qte|qty|quantite|quantity) )?(reliquat|restant|restante|reste a livrer|a livrer"
                           r"|backorder|remaining|outstanding|balance)( qty| quantity)?"),
    ("delivered_quantity", r"(qte|qty|quantite|quantity) (livree|livrees|livre|expediee|recue|delivered|shipped"
                           r"|received)|(livree|livre|delivered|shipped|received)( qty| quantity)?"),
    ("ordered_quantity", r"(qte|qty|quantite|quantity) (commandee|commandees|commande|cdee|cde|ordered)"
                         r"|(commandee|ordered)( qty| quantity)?"),
    ("reference", r"ref(erence)? (fournisseur|article|produit|interne)|supplier ref(erence)?|item ref(erence)?"
                  r"|part number|article no|code"),
)
# Écart vertical maximal (en hauteur de ligne) pour rattacher une ligne de texte seul à la désignation
# précédente. Plus strict qu'en A1 : au-delà, la ligne est ignorée et le document n'est pas « complete ».
CONTINUATION_GAP = 0.25
QUANTITY_KINDS = ("quantity", "ordered_quantity", "delivered_quantity", "backorder_quantity")
NUMERIC_KINDS = tuple(dict.fromkeys(a1.NUMERIC_COLUMNS + QUANTITY_KINDS))
END_LABEL = re.compile(r"^(nombre de colis|nb colis|colis|poids( total)?|weight|packages|signature|recu par"
                       r"|received by|observations?|remarques?|notes?|total (quantite|qte|qty|quantity)"
                       r"|total articles|conditions)(\b|$)")
FR_WORDS = {"designation", "qte", "quantite", "libelle", "prix", "montant", "livree", "livrees", "commandee",
            "unite", "reliquat", "produit", "remise"}
EN_WORDS = {"description", "qty", "quantity", "price", "amount", "delivered", "ordered", "unit", "item",
            "backorder", "product", "shipped", "discount"}

NUMBER = r"\s*[:#]?\s*(?P<value>[A-Za-z0-9][A-Za-z0-9/_.\-]*)"
NO = r"(?:n\s*[°º]|(?:no|nr|num[ée]ro|number)\b\.?|#)"
PO_LABELS = (rf"bon\s+de\s+commande\s+{NO}", rf"commande\s+{NO}", rf"{NO}\s+(?:de\s+)?commande",
             rf"purchase\s+order\s+{NO}", rf"p\.?o\.?\s+{NO}", rf"order\s+{NO}")
PO_REFERENCE_LABELS = PO_LABELS + (r"r[ée]f(?:[ée]rence)?\.?\s+(?:de\s+)?commande", rf"votre\s+commande(?:\s+{NO})?",
                                   r"(?:po|order)\s+ref(?:erence)?\.?", r"customer\s+po")
DN_LABELS = (rf"bon\s+de\s+livraison\s+{NO}", rf"bl\s+{NO}", rf"{NO}\s+(?:de\s+)?(?:livraison|bl)",
             rf"delivery\s+note\s+{NO}", rf"delivery\s+{NO}", rf"packing\s+slip\s+{NO}")
INVOICE_LABELS = (rf"facture\s+{NO}", rf"{NO}\s+(?:de\s+)?facture", rf"invoice\s+{NO}")
DATE_VALUE = r"\s*:?\s*(?P<value>\d{4}-\d{2}-\d{2}|\d{1,2}[/.\-]\d{1,2}[/.\-]\d{4})(?![\d/.\-])"
DATE_LABELS = {
    PURCHASE_ORDER: (r"date\s+(?:de\s+(?:la\s+)?)?commande", r"order\s+date", r"p\.?o\.?\s+date"),
    DELIVERY_NOTE: (r"date\s+(?:de\s+)?livraison", r"delivery\s+date", r"date\s+of\s+delivery"),
}
GENERIC_DATE = re.compile(r"(?<![\w])date" + DATE_VALUE, re.IGNORECASE)
SUPPLIER = re.compile(r"^\s*(?:fournisseur|supplier|vendor|vendeur)\s*:\s*(?P<value>\S.{0,198})$", re.IGNORECASE)
TITLES = {
    PURCHASE_ORDER: re.compile(r"\b(bon de commande|purchase order)\b", re.IGNORECASE),
    DELIVERY_NOTE: re.compile(r"\b(bon de livraison|delivery note|packing slip|bordereau de livraison)\b",
                              re.IGNORECASE),
    "invoice": re.compile(r"^\s*(facture|invoice)\b", re.IGNORECASE),
}


def _labelled(labels, value=NUMBER):
    return re.compile(r"(?<![\w])(?:" + "|".join(labels) + r")" + value, re.IGNORECASE)


FIELD_PATTERNS = {
    PURCHASE_ORDER: {"document_number": _labelled(PO_LABELS), "invoice": _labelled(INVOICE_LABELS),
                     "delivery_note": _labelled(DN_LABELS)},
    DELIVERY_NOTE: {"document_number": _labelled(DN_LABELS), "purchase_order_reference": _labelled(PO_REFERENCE_LABELS),
                    "invoice": _labelled(INVOICE_LABELS)},
}


# --- En-tête ---------------------------------------------------------------------------------------------

def classify(text):
    label = normalize(re.sub(r"\([^)]*\)", " ", text)).replace("%", " ").strip()
    if "%" not in text:
        for kind, pattern in EXTRA_COLUMN_PATTERNS:
            if re.fullmatch(pattern, label):
                return kind, False, None
    return a1.classify_header_cell(text)


def detect_header(row, document_type):
    columns = []
    for cell in a1.header_cells(row, classify):
        kind, percent, currency = classify(cell.text)
        if kind is None or any(c.kind == kind for c in columns):
            return None
        columns.append(Column(kind, cell.x0, cell.x1, percent, currency))
    kinds = {c.kind for c in columns}
    if document_type == PURCHASE_ORDER:
        if kinds & {"delivered_quantity", "backorder_quantity"} or {"quantity", "ordered_quantity"} <= kinds:
            return None
        for column in columns:  # sur un bon de commande, la quantité est la quantité commandée
            if column.kind == "ordered_quantity":
                column.kind = "quantity"
        required = {"description", "quantity"}
    else:
        if {"quantity", "delivered_quantity"} <= kinds:
            return None  # deux colonnes « quantité » dont une non qualifiée : ambigu
        for column in columns:  # sur un bon de livraison, une quantité non qualifiée est la quantité livrée
            if column.kind == "quantity":
                column.kind = "delivered_quantity"
        required = {"description", "delivered_quantity"}
    return columns if required <= {c.kind for c in columns} else None


def header_language(row):
    words = set(normalize(row.text).split())
    fr, en = len(words & FR_WORDS), len(words & EN_WORDS)
    return "fr" if fr > en else "en" if en > fr else None


def parse_date(raw, language):
    """ISO ou jj/mm/aaaa ; une date jj/mm ↔ mm/jj indécidable n'est lue que sur un document en français."""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        parts = [int(p) for p in raw.split("-")]
        candidates = [(parts[0], parts[1], parts[2])]
    else:
        first, second, year = (int(p) for p in re.split(r"[/.\-]", raw))
        if first > 12 or language == "fr":
            candidates = [(year, second, first)]
        elif second > 12:
            candidates = [(year, first, second)]
        elif first == second:
            candidates = [(year, first, first)]
        else:
            return None, "ambiguous"
    try:
        return date(*candidates[0]).isoformat(), None
    except ValueError:
        return None, "invalid"


# --- Extraction ------------------------------------------------------------------------------------------

class ProcurementExtraction(Extraction):
    def __init__(self, document_type):
        super().__init__()
        self.document_type = document_type
        self.outside, self.language, self.ignored_rows = [], None, 0

    def add_item(self, row, columns):
        values = assign(row, columns)
        cells = {kind: self.cell(values[kind]) if kind in NUMERIC_KINDS else values[kind] for kind in values}
        self.lines.append({"row": row, "columns": columns, "cells": cells})

    def is_end(self, row, columns):
        label, _ = split_label_value(row)
        text = normalize(label)
        if not (a1.is_total_label(text) or END_LABEL.match(text)):
            return False
        values = assign(row, columns)
        # Le libellé d'un total peut tomber dans la zone d'une colonne quantité : seule une quantité chiffrée
        # accompagnée d'une désignation en fait une ligne d'article.
        quantity = any(re.search(r"\d", values.get(k) or "") for k in QUANTITY_KINDS)
        return not (quantity and values.get("description"))

    def scan(self, pages):
        carry = None
        for page_number, rows in pages:
            columns, previous, in_table, after = carry, None, carry is not None, False
            skip = None
            for index, row in enumerate(rows):
                if index == skip:
                    continue
                header = detect_header(row, self.document_type)
                if header is None and not in_table and index+1 < len(rows) and rows[index+1].y0-row.y1 <= .8*row.height and not re.search(r'\d',row.text+rows[index+1].text):
                    header = detect_header(a1.merge_header_rows(row,rows[index+1]),self.document_type)
                    if header:
                        skip = index + 1
                if header is None and not in_table:
                    from backend.app.services.table_structure import infer_header
                    required = {'description','quantity'} if self.document_type == PURCHASE_ORDER else {'description','delivered_quantity'}
                    def contextual_classify(text):
                        kind, percent, currency = classify(text)
                        if kind == 'quantity' and self.document_type == DELIVERY_NOTE:
                            kind = 'delivered_quantity'
                        if kind == 'ordered_quantity' and self.document_type == PURCHASE_ORDER:
                            kind = 'quantity'
                        return kind, percent, currency
                    header = infer_header(row,rows[index+1:index+5],contextual_classify,required)
                    if header: self.warn('En-tête inféré : revue requise.')
                if header:
                    columns, in_table, after, previous = header, True, False, row
                    self.columns_seen = [c.kind for c in header]
                    self.language = self.language or header_language(row)
                    for column in header:
                        if column.currency:
                            self.currencies[column.currency] += 1
                    continue
                if in_table and self.is_end(row, columns):
                    in_table, after = False, True
                if not in_table:
                    self.outside.append(row)
                    if after:
                        self.totals_rows.append(row)
                    continue
                values = assign(row, columns)
                item = any(re.search(r"\d", values.get(k) or "") for k in NUMERIC_KINDS) \
                    or re.fullmatch(r"\d{1,6}", values.get("line_no") or "")
                identified = any(values.get(k) for k in ("description", "reference", "unit_price", "line_no")
                                 ) or any(values.get(k) for k in QUANTITY_KINDS)
                if item and identified:
                    self.add_item(row, columns)
                elif item:   # un montant seul n'est pas une ligne d'article : signalé, jamais ajouté à vide
                    self.warn(f"Ligne sans désignation, référence ni quantité non retenue (page {row.page}) : "
                              f"« {row.text[:80]} ».")
                elif (self.lines and self.lines[-1]["row"].page == row.page and values.get("description")
                      and {k for k, v in values.items() if v} == {"description"}
                      and previous is not None and row.y0 - previous.y1 <= CONTINUATION_GAP * max(row.height, 1.0)):
                    # Interligne serré uniquement : sur un bon de livraison, une ligne sans quantité ne doit pas
                    # être fondue dans la désignation de l'article précédent.
                    self.lines[-1].setdefault("continuations", []).append(row)
                else:
                    self.ignored_rows += 1
                    self.warn(f"Texte ignoré dans le tableau (page {row.page}) : « {row.text[:80]} ».")
                previous = row
            carry = columns if in_table else None
            if in_table:
                self.warn(f"Tableau sans fin explicite en page {page_number} : continuation géométrique prudente, revue requise.")

    # Champs du document, uniquement sur libellé explicite.
    def document_fields(self):
        texts = [row.text for row in self.outside]
        found = {}
        for name, pattern in FIELD_PATTERNS[self.document_type].items():
            values = [m.group("value").rstrip(".,;") for text in texts for m in pattern.finditer(text)]
            found[name] = self.unique(name, [v for v in values if re.search(r"\d", v)])
        specific = re.compile(r"(?<![\w])(?:" + "|".join(DATE_LABELS[self.document_type]) + r")" + DATE_VALUE,
                              re.IGNORECASE)
        raw_dates = [m.group("value") for text in texts for m in specific.finditer(text)]
        if not raw_dates:  # « Date : … » seulement en l'absence de date qualifiée
            raw_dates = [m.group("value") for text in texts for m in GENERIC_DATE.finditer(text)]
        dates = []
        for raw in raw_dates:
            parsed, problem = parse_date(raw, self.language)
            if problem:
                self.warn(f"Date {'ambiguë (jj/mm ou mm/jj)' if problem == 'ambiguous' else 'invalide'} : {raw}.")
            dates.append(parsed)
        found["document_date"] = self.unique("document_date", dates)
        suppliers = [m.group("value").strip() for row in self.outside for cell in row.cells()
                     if (m := SUPPLIER.match(cell.text))]
        found["supplier"] = self.unique("supplier", suppliers)
        return found

    def unique(self, name, values):
        if not values:
            return None
        if None in values or len(set(values)) != 1:
            self.warn(f"Valeur ambiguë ou illisible pour {name} : {sorted(set(map(str, values)))}.")
            return None
        return values[0]

    def title_warning(self):
        texts = [row.text for row in self.outside]
        own = any(TITLES[self.document_type].search(t) for t in texts)
        others = [kind for kind, pattern in TITLES.items() if kind != self.document_type
                  and any(pattern.search(t) for t in texts)]
        if others and not own:
            self.warn(f"Le titre du document évoque « {others[0]} » et non « {self.document_type} » : "
                      "type de document à vérifier.")
            return True
        return False

    def delivery_line(self, index, item, fmt):
        cells, issues = item["cells"], []
        if any(hasattr(c, 'inference') for c in item['columns']):
            issues.append('inferred_header')

        def number(kind):
            cell = cells.get(kind)
            if not isinstance(cell, Cell) or not cell.raw:
                return None
            if cell.number is None or not cell.number.valid:
                issues.append("invalid_number")
                return None
            resolve(cell.number, fmt)
            if cell.number.value is None:
                issues.append("ambiguous_number")
            return cell.number.value

        delivered, ordered = number("delivered_quantity"), number("ordered_quantity")
        backorder, unit_price, line_total = number("backorder_quantity"), number("unit_price"), number("amount")
        unit = cells.get("unit") or None
        for kind in ("delivered_quantity", "ordered_quantity", "backorder_quantity", "unit_price", "amount"):
            cell = cells.get(kind)
            if isinstance(cell, Cell) and cell.extra:
                word = " ".join(cell.extra)
                if kind == "delivered_quantity" and unit is None and word.casefold() in a1.UNIT_WORDS:
                    unit = word
                else:
                    issues.append("unexpected_text")
        if delivered is None and "invalid_number" not in issues and "ambiguous_number" not in issues:
            issues.append("missing_quantity")
        for value in (delivered, ordered, backorder):
            if value is not None and value < 0:
                issues.append("out_of_range")
        parts = [cells.get("description") or ""] + [assign(r, item["columns"])["description"]
                                                    for r in item.get("continuations", [])]
        description = " ".join(p for p in parts if p).strip() or None
        if description is None:
            issues.append("missing_description")
        raw_line_no = (cells.get("line_no") or "").strip()
        line_number = int(raw_line_no) if re.fullmatch(r"\d{1,6}", raw_line_no) else None
        if raw_line_no and line_number is None:
            issues.append("invalid_line_number")
        checks = {"backorder": "not_checkable", "over_delivery": None, "arithmetic": "not_checkable"}
        if None not in (ordered, delivered, backorder):
            checks["backorder"] = "ok" if ordered - delivered == backorder else "mismatch"
            if checks["backorder"] == "mismatch":
                issues.append("quantity_mismatch")
        if None not in (ordered, delivered):
            checks["over_delivery"] = delivered > ordered  # fait métier signalé, pas une erreur d'extraction
        if None not in (delivered, unit_price, line_total):
            checks["arithmetic"] = "ok" if abs(line_total - round_amount(delivered * unit_price, None, line_total)) \
                <= line_tolerance(None, line_total) \
                else "mismatch"
            if checks["arithmetic"] == "mismatch":
                issues.append("arithmetic_mismatch")
        issues = list(dict.fromkeys(issues))
        # quantity_mismatch reste « medium » : un reliquat peut intégrer des livraisons antérieures.
        low = a1.LOW_CONFIDENCE_ISSUES | {"missing_quantity", "invalid_line_number", "inferred_header"}
        confidence = "low" if set(issues) & low else "high" if not issues else "medium"
        rows = [item["row"], *item.get("continuations", [])]
        return {
            "line_number": line_number if line_number is not None else index,
            "line_number_source": "document" if line_number is not None else "sequence",
            "reference": (cells.get("reference") or "").strip() or None,
            "description": description,
            "delivered_quantity": money(delivered),
            "ordered_quantity": money(ordered),
            "backorder_quantity": money(backorder),
            "unit": unit,
            "unit_price": money(unit_price),
            "line_total": money(line_total),
            "checks": checks,
            "confidence": confidence,
            "issues": issues,
            "source": {"page": item["row"].page, "rows": [r.source() for r in rows], "header_inference": [c.inference for c in item["columns"] if hasattr(c,"inference")][:1]},
        }

    def order_line(self, index, item, fmt):
        line = self.build_line(index, item, fmt)  # calcul A1 inchangé : quantité × PU × (1 − remise) = montant
        line.pop("_values")
        if "amount" not in {c.kind for c in item["columns"]}:
            # Bon de commande sans colonne montant : absence de colonne, pas montant manquant.
            line["issues"] = [i for i in line["issues"] if i != "missing_line_total"]
            line["checks"]["arithmetic"]["reason"] = "pas de colonne montant"
            line["confidence"] = "low" if set(line["issues"]) & a1.LOW_CONFIDENCE_ISSUES else "medium"
        return {("ordered_quantity" if key == "quantity" else key): value for key, value in line.items()}

    def result(self, page_count, pages_without_text):
        self.global_discount = False
        self.collect_totals()
        fmt = number_format(self.readings)
        if fmt == "mixed":
            self.warn("Formats numériques français et anglais mélangés : les nombres ambigus ne sont pas lus.")
        purchase = self.document_type == PURCHASE_ORDER
        builder = self.order_line if purchase else self.delivery_line
        lines = [builder(i + 1, item, fmt) for i, item in enumerate(self.lines)]
        fields = self.document_fields()
        wrong_title = self.title_warning()
        checks, totals = [], None
        known = {c for c in self.currencies if c}
        currency = next(iter(known)) if len(known) == 1 else None
        if len(known) > 1:
            self.warn("Plusieurs devises détectées (" + ", ".join(sorted(known)) + ") : devise non retenue.")
        if purchase:
            document_totals, _ = self.read_totals(fmt)
            values = [Decimal(l["line_total"]) if l["line_total"] is not None else None for l in lines]
            calculated = sum(values, Decimal("0")) if values and None not in values else None
            found = document_totals["subtotal_ht"]
            status = "not_checkable" if None in (calculated, found) else "ok" if calculated == found else "mismatch"
            checks.append({"code": "subtotal_ht_vs_lines", "status": status, "calculated": money(calculated),
                           "document": money(found)})
            totals = {"lines_subtotal_calculated": money(calculated), "document_subtotal_ht": money(found),
                      "document_total_ttc": money(document_totals["total_ttc"])}
            if status == "mismatch":
                self.warn(f"Contrôle en échec : subtotal_ht_vs_lines (calculé {money(calculated)}, "
                          f"document {money(found)}).")
        if fields["document_number"] is None:
            self.warn("Numéro du document non trouvé sur un libellé explicite.")
        if not purchase and fields.get("purchase_order_reference") is None:
            self.warn("Numéro de commande associé absent : rapprochement impossible sans saisie.")
        if pages_without_text:
            self.warn("Pages sans texte natif ignorées (OCR non pris en charge) : "
                      + ", ".join(map(str, pages_without_text)) + ".")
        for line in lines:
            if line["confidence"] != "high":
                self.warn(f"Ligne {line['line_number']} : confiance {line['confidence']} "
                          f"({', '.join(line['issues']) or 'contrôle impossible'}).")
        complete = (all(l["confidence"] == "high" for l in lines) and fields["document_number"] is not None
                    and not pages_without_text and not wrong_title and not self.global_discount
                    and not self.ignored_rows
                    and (checks[0]["status"] == "ok" if purchase else fields["purchase_order_reference"] is not None))
        status = "complete" if complete else "partial"
        related = {k: fields.get(k) for k in ("invoice", "delivery_note") if k in fields}
        return {
            **base(self.document_type, page_count, status),
            "document_number": fields["document_number"],
            "document_date": fields["document_date"],
            "purchase_order_reference": fields.get("purchase_order_reference"),
            "related_references": related,
            "supplier": fields["supplier"],
            "currency": currency,
            "number_format": fmt,
            "language": self.language,
            "columns": self.columns_seen,
            "lines": lines,
            "totals": totals,
            "checks": checks,
            "confidence": "high" if complete else "low" if any(l["confidence"] == "low" for l in lines) else "medium",
            "warnings": self.warnings,
            "requires_review": not complete or bool(self.warnings),
        }


def base(document_type, page_count, status, reason=None, message=None):
    return {"method": METHOD, "version": VERSION, "document_type": document_type, "status": status,
            "abstention_reason": reason, "message": message, "page_count": page_count, "persisted": False}


def abstain(document_type, page_count, reason, message):
    return {**base(document_type, page_count, "abstained", reason, message), "document_number": None,
            "document_date": None, "purchase_order_reference": None, "related_references": {}, "supplier": None,
            "currency": None, "number_format": None, "language": None, "columns": [], "lines": [], "totals": None,
            "checks": [], "confidence": "low", "warnings": [message], "requires_review": True}


def extract_procurement_from_pages(pages, document_type, page_count=None):
    """pages : liste de (numéro de page, liste de Word). Fonction pure, sans accès fichier."""
    if document_type not in SUPPORTED_TYPES:
        raise ValueError("Type de document non pris en charge par B1.")
    page_count = len(pages) if page_count is None else page_count
    with_text = [(number, group_rows(words, number)) for number, words in pages if words]
    without_text = [number for number, words in pages if not words]
    if not with_text:
        return abstain(document_type, page_count, "no_native_text",
                       "Aucun texte natif : document scanné ou image, OCR requis (non pris en charge).")
    extraction = ProcurementExtraction(document_type)
    extraction.scan(with_text)
    if not extraction.columns_seen:
        return abstain(document_type, page_count, "no_table_header",
                       "Aucun en-tête de tableau reconnu (désignation et quantité au minimum) : extraction non tentée.")
    if not extraction.lines:
        return abstain(document_type, page_count, "no_line_items", "En-tête reconnu mais aucune ligne lisible.")
    return extraction.result(page_count, without_text)


def extract_procurement_document(file_path: Path, document_type: str) -> dict:
    with pymupdf.open(file_path) as document:
        page_count = document.page_count
        if page_count > a1.MAX_PAGES:
            return abstain(document_type, page_count, "too_many_pages", f"Plus de {a1.MAX_PAGES} pages.")
        pages = [(index + 1, [Word(*w[:5]) for w in page.get_text("words", sort=True)])
                 for index, page in enumerate(document)]
    return extract_procurement_from_pages(pages, document_type, page_count)
