"""Conservative label-to-value associations over the existing page geometry."""

from collections import defaultdict
from decimal import Decimal
import re
from statistics import median

from backend.app.core import money
from backend.app.services.field_extraction_service import (
    AMOUNT_FIELDS, CURRENCY, FIELD_NAMES, INVOICE_LABEL, OTHER_REFERENCE, _valid_reference,
    parse_amount,
)
from backend.app.services.field_verification_service import (
    CURRENCY_CODES, currency_evidence, normalize_contextual_date, verify_invoice_fields,
)
from backend.app.services.line_item_extraction_service import (
    Row, Word, detect_header, extract_spatial_preview, group_rows, is_total_row, ocr_table_headers,
)
from backend.app.services.ocr_service import SPATIAL_READ_CONFIDENCE


def _label(expression):
    return re.compile(r"^(?:" + expression + r")(?=\s|:|$)\s*:?\s*", re.IGNORECASE)


LABELS = {
    "supplier": _label(r"fournisseur|[ée]metteur|vendeur|supplier|vendor|sold by|bill from|from"),
    "customer": _label(r"client|factur[ée] [àa]|customer|bill(?:ed)? to|sold to"),
    "invoice_number": INVOICE_LABEL,
    "invoice_date": _label(r"date de facture|date d['’][ée]mission|invoice date|issue date|date"),
    "due_date": _label(r"date d['’][ée]ch[ée]ance|[ée]ch[ée]ance|due date|payment due|due"),
    "delivery_date": _label(r"date de livraison|delivery date|ship date"),
    "order_date": _label(r"date de commande|purchase order date|order date"),
    "order_reference": _label(r"(?:purchase order|commande|p\.?o\.?)(?:\s+(?:no\.?|n°|number|ref))?\s*#?"),
    "delivery_reference": _label(r"(?:delivery note|bon de livraison)(?:\s+(?:no\.?|n°|number|ref))?\s*#?"),
    "admin_reference": _label(r"(?:n[°o]\s+(?:de\s+)?)?(?:vat (?:id|no\.?|number)|tax (?:id|no\.?|number)|"
                              r"tva intracommunautaire|siret|siren|ice|identifiant fiscal|customer (?:id|no\.?))"),
    "subtotal_ht": _label(r"sous[ -]?total(?:\s+ht)?|subtotal|total\s+ht"),
    "vat_amount": _label(r"montant\s+(?:de la )?tva|total\s+tva|(?:tva|vat|sales tax|tax)"
                         r"(?:\s*\(?\d{1,2}(?:[.,]\d+)?\s*%\)?)?"),
    "total_ttc": _label(r"net\s+[àa]\s+payer|total\s+ttc|grand\s+total|total\s+due|total amount|total|amount\s+due"),
}
REFERENCES = {"invoice_number", "order_reference", "delivery_reference", "admin_reference"}
DOCUMENT_DATES = {"invoice_date", "due_date", "delivery_date", "order_date"}
PARTIES = {"supplier", "customer"}
LEGAL_FORM = re.compile(r"\b(?:s[\W_]*a[\W_]*r[\W_]*l|s[\W_]*a[\W_]*s|s[\W_]*r[\W_]*l|"
                        r"ltd|limited|llc|inc|gmbh|corp|corporation|b[\W_]*v)\.?$", re.I)
ADDRESS_OR_CONTACT = re.compile(r"^\d+\s+\D|@|\b(?:rue|avenue|street|road|boulevard|tel|email)\b", re.I)
FOOTER = _label(r"iban|bic|bank details|coordonn[ée]es bancaires|page\s+\d+|terms and conditions")
ADJUSTMENTS = re.compile(r"\b(?:shipping|discount|remise|escompte|frais de port|arrondi|rounding)\b", re.I)
MONEY_UNIT = re.compile(r"(?:[€£$¥]|" + CURRENCY_CODES.pattern + r"|" + CURRENCY + ")")


def native_rows(page):
    words = [Word(*raw[:5]) for raw in page.get_text("words", sort=True)]
    return [[{"text": word.text, "confidence": None, "layout_box": [word.x0, word.y0, word.x1, word.y1],
              "polygon": [(word.x0, word.y0), (word.x1, word.y0), (word.x1, word.y1), (word.x0, word.y1)]}
             for word in row.words] for row in group_rows(words, page.number + 1)]


def _text(blocks):
    return " ".join(block["text"] for block in blocks)


def _cells(row, unit):
    groups = [[row[0]]]
    for i, block in enumerate(row[1:], 1):
        gap = block["layout_box"][0] - groups[-1][-1]["layout_box"][2]
        # A labelled field separated by whitespace can begin beside a different header block.
        if gap > .85 * unit or (gap > .4 * unit and _anchor(row[i:])):
            groups.append([block])
        else:
            groups[-1].append(block)
    return groups


def _anchor(blocks):
    text = _text(blocks)
    candidates = [(field, match) for field, pattern in LABELS.items() if (match := pattern.match(text))]
    if not candidates:
        return None
    field, match = max(candidates, key=lambda item: item[1].end())
    return field, match[0].strip(), text[match.end():].strip()


def _value(field, raw):
    raw = raw.strip()
    if not raw or len(raw) > 160:
        return None
    if field in REFERENCES:
        return raw if _valid_reference(raw) else None
    if field in DOCUMENT_DATES:
        return normalize_contextual_date(raw)[0]
    if field in AMOUNT_FIELDS:
        units = list(MONEY_UNIT.finditer(raw))
        if units:
            unit, *_ = units
            if len(units) != 1 or (unit.start() != 0 and unit.end() != len(raw)):
                return None
            raw = (raw[:unit.start()] + raw[unit.end():]).strip()
        amount = parse_amount(raw)
        return money.amount_text(amount)
    if (sum(char.isalpha() for char in raw) >= 3 and not re.match(r"^\d", raw)
            and not ADDRESS_OR_CONTACT.search(raw) and not OTHER_REFERENCE.search(raw)
            and not _anchor([{"text": raw}])
            and not re.search(r"[:@]|\b(?:siret|iban|tél|phone|address|adresse|client|customer)\b", raw, re.I)):
        return raw
    return None


def _neighbor(cells, rows, i, j, field, unit):
    anchor = cells[j]
    # The immediate cell on the right is a valid candidate only if the gap is small
    # enough to prove reading order. Monetary labels commonly use right alignment.
    if j + 1 < len(cells):
        following = cells[j + 1]
        gap = following[0]["layout_box"][0] - anchor[-1]["layout_box"][2]
        limit = 24 if field in AMOUNT_FIELDS else 3 if field in REFERENCES else 5
        if 0 <= gap <= limit * unit and not _anchor(following) and _value(field, _text(following)) is not None:
            if field in AMOUNT_FIELDS and any(
                not _anchor(cell) and _value(field, _text(cell)) is not None for cell in cells[j + 2:]
            ):
                return []
            return following
    if field in AMOUNT_FIELDS or i + 1 == len(rows):
        return []
    x, y, _, bottom = anchor[0]["layout_box"]
    aligned = [cell for cell in rows[i + 1]
               if abs(cell[0]["layout_box"][0] - x) <= unit
               and y < cell[0]["layout_box"][1] <= bottom + 1.25 * unit and not _anchor(cell)
               and not any(abs(other[0]["layout_box"][0] - x) < unit
                           for other in cells if other is not anchor and other is not cell)]
    return aligned[0] if len(aligned) == 1 else []


def _reliable(blocks):
    return all(block["confidence"] is None or block["confidence"] >= SPATIAL_READ_CONFIDENCE for block in blocks)


def _unlabelled_supplier(rows, evidence, unit, page_number):
    if any(item["field"] == "supplier" for item in evidence):
        return []
    buyers = [item for item in evidence if item["field"] == "customer" and item["value"]]
    if len(buyers) != 1 or not any(item["field"] == "invoice_number" and item["value"] for item in evidence):
        return []
    buyer = buyers[0]
    buyer_x, buyer_y, *_ = buyer["label_blocks"][0]["layout_box"]
    candidates = []
    for i, row in enumerate(rows):
        for cell in row:
            x, y, _, bottom = cell[0]["layout_box"]
            name = _text(cell)
            if (y > buyer_y and abs(x - buyer_x) < 3 * unit) or abs(y - buyer_y) > 12 * unit:
                continue
            if name.casefold() == buyer["value"].casefold() or not LEGAL_FORM.search(name):
                continue
            contacts = [other for later in rows[i + 1:i + 4] for other in later
                        if abs(other[0]["layout_box"][0] - x) < unit
                        and y < other[0]["layout_box"][1] <= bottom + 4 * unit
                        and ADDRESS_OR_CONTACT.search(_text(other))]
            if contacts and not _anchor(cell) and _reliable([*cell, *contacts[0]]):
                candidates.append({"page": page_number, "field": "supplier", "label": None, "raw": name,
                                   "value": _value("supplier", name), "label_blocks": [], "value_blocks": cell,
                                   "context_blocks": contacts[0], "basis": "separate_company_with_contact"})
    return candidates


def _page_associations(page):
    rows = page["layout_rows"]
    if not rows:
        return [], [], []
    unit = median(block["layout_box"][3] - block["layout_box"][1] for row in rows for block in row)
    all_cells = [_cells(row, max(1, unit)) for row in rows]
    page_number = page["page_number"]
    geometry = [Row(page_number, [Word(*block["layout_box"], block["text"]) for block in row]) for row in rows]
    ocr_headers = (ocr_table_headers(geometry, {i for i, row in enumerate(rows) if _reliable(row)})
                   if page["method"] == "easyocr" else None)
    header_seen, columns, in_footer = False, None, False
    table_rows, zones, evidence, header_cells = [], [], [], []
    for i, (row, cells) in enumerate(zip(rows, all_cells, strict=True)):
        top = row[0]["layout_box"][1]
        below_header = top >= page["layout_height"] * .44
        row_text = _text(row)
        if below_header and FOOTER.match(row_text):
            in_footer = True
        if in_footer:
            zones.append("footer")
            continue
        anchors = [(j, anchor) for j, cell in enumerate(cells) if (anchor := _anchor(cell))]
        header = detect_header(geometry[i]) if ocr_headers is None else ocr_headers.get(i)
        if header:
            header_seen, columns = True, header
            table_rows.append(row)
            zones.append("table")
            continue
        if columns and is_total_row(geometry[i], columns):
            columns = None
        if columns:
            table_rows.append(row)
            zones.append("table")
            continue
        if not header_seen and not below_header:
            header_cells.append(cells)
        zone = "header" if not below_header else "body"
        for j, (field, label, inline) in anchors:
            totals = field in AMOUNT_FIELDS
            if totals != (header_seen or below_header):
                continue
            selected = cells[j] if inline else _neighbor(cells, all_cells, i, j, field, max(1, unit))
            raw = inline or _text(selected)
            supports = [*cells[j], *([] if inline else selected)]
            reliable = _reliable(supports)
            value = _value(field, raw) if reliable else None
            observation = {"page": page_number, "field": field, "label": label, "raw": raw,
                           "value": value, "label_blocks": cells[j], "value_blocks": selected}
            if field in DOCUMENT_DATES:
                observation["normalization"] = normalize_contextual_date(raw)[1] if reliable else "ocr_confidence"
            evidence.append(observation)
            zone = field
        zones.append(zone)
    return [*evidence, *_unlabelled_supplier(header_cells, evidence, max(1, unit), page_number)], table_rows, zones


def _financial_review(fields, text):
    printed = {name: fields[name] for name in AMOUNT_FIELDS}
    result = {"printed": printed, "status": "not_checkable", "calculated_total": None, "difference": None}
    if (any(value is None for value in printed.values()) or len(currency_evidence(text)) > 1
            or ADJUSTMENTS.search(text)):
        return result
    subtotal, tax, total = (Decimal(printed[name]) for name in AMOUNT_FIELDS)
    calculated = subtotal + tax
    difference = total - calculated
    return {**result, "status": "inconsistent" if difference else "consistent",
            "calculated_total": money.amount_text(calculated), "difference": money.amount_text(difference)}


def qualify_contextual_invoice(extraction):
    """Return an experimental invoice and its page and association evidence."""
    observations = defaultdict(list)
    page_zones, lines = {}, []
    for page in extraction["pages"]:
        evidence, table, zones = _page_associations(page)
        for entry in evidence:
            observations[entry["field"]].append(entry)
        page_zones[page["page_number"]] = zones
        if table and page["method"] == "easyocr":
            lines.extend(extract_spatial_preview(table, contextual=True, page_number=page["page_number"])["lines"])

    result = dict.fromkeys(FIELD_NAMES)
    normalized_labels = []
    date_evidence = None
    for field, candidates in observations.items():
        values = {entry["value"] for entry in candidates}
        if field in FIELD_NAMES and len(values) == 1 and None not in values:
            result[field] = values.pop()
            if field == "invoice_number":
                normalized_labels.append(f"Invoice No: {candidates[0]['raw']}")
            if field == "invoice_date":
                date_evidence = {key: candidates[0][key] for key in ("raw", "label", "page")}
    number = result["invoice_number"]
    if number and any(item["value"] and item["value"].casefold() == number.casefold()
                      for field in REFERENCES - {"invoice_number"} for item in observations.get(field, ())):
        result["invoice_number"] = None
    supplier, customer = (result[key] for key in ("supplier", "customer"))
    if supplier and customer and supplier.casefold() == customer.casefold():
        result["supplier"] = result["customer"] = None
    currencies = currency_evidence(extraction["text"])
    if len(currencies) == 1 and money.is_currency(currencies[0]):
        result["currency"] = currencies[0]
    financial = _financial_review(result, extraction["text"])
    result.update(requires_review=True, amounts_consistent=None, warnings=[
        "Analyse contextuelle expérimentale. Revue humaine requise.",
    ])
    if financial["status"] == "inconsistent":
        result["warnings"].append("Les montants imprimés ne concordent pas. Revue humaine requise.")
    result = verify_invoice_fields(result, extraction["text"], ocr_used=extraction["ocr_pages"] > 0,
                                   contextual_labels="\n".join(normalized_labels), contextual_date=date_evidence)
    return {"fields": result, "associations": dict(observations), "zones": page_zones, "ocr_lines": lines,
            "financial_review": financial}
