"""Read-only spatial invoice extraction for P1.4 ter."""

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
import re
from statistics import median

import cv2
import numpy as np
import pymupdf
from PIL import Image

from backend.app.services import line_item_extraction_service as table, ocr_service
from backend.app.services import document_layout_service as layout
from backend.app.services.document_file_service import load_document_image
from backend.app.services.field_extraction_service import AMOUNT_FIELDS, parse_amount
from backend.app.services.field_verification_service import CURRENCY_CODES, currency_evidence, verify_invoice_fields
from backend.app.services.hybrid_extraction_service import MIN_TEXT_LENGTH


@dataclass(frozen=True)
class Page:
    number: int
    width: float
    height: float
    source: str
    rows: list

    @property
    def text(self):
        return "\n".join(" ".join(block["text"] for block in row) for row in self.rows)

    def as_layout(self):
        return dict(page_number=self.number, method=self.source, layout_height=self.height,
                    layout_rows=self.rows, text=self.text)


def image_page(image, number):
    width, height = image.size
    gray = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
    scale = min(1, 1800 / max(width, height))
    if scale < 1:
        gray = cv2.resize(gray, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
    detections = ocr_service.get_ocr_reader().readtext(gray, detail=1, paragraph=False,
                                                      min_size=9, width_ths=.25, ycenter_ths=.4)
    rows = ocr_service.group_spatial_blocks(detections, scale=(gray.shape[1] / width, gray.shape[0] / height))
    return Page(number, width, height, "easyocr", rows)


def read_pages(path):
    if path.suffix.lower() != ".pdf":
        with load_document_image(path) as image:
            yield image_page(image, 1)
        return
    with pymupdf.open(path) as pdf:
        for native in pdf:
            text = native.get_text().strip()
            if text and (len(text) >= MIN_TEXT_LENGTH or not native.get_images()):
                yield Page(native.number + 1, native.rect.width, native.rect.height, "pymupdf",
                           layout.native_rows(native))
            else:
                scale = min(2, 1800 / max(native.rect.width, native.rect.height))
                pixmap = native.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
                with Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples) as image:
                    yield image_page(image, native.number + 1)


def reliable(blocks):
    return bool(blocks) and all(block["confidence"] is None
                                or block["confidence"] >= ocr_service.SPATIAL_READ_CONFIDENCE for block in blocks)


# Specific amount labels precede the shorter aliases. Gross subtotals and tax
# bases are kept distinct from the three fields used for corroboration.
AMOUNT_LABELS = {
    "subtotal_ht": r"sous[ -]?total(?:\s+h\.?t\.?)?|sub[ -]?total(?:\s+excl\.?\s+vat)?|"
                   r"(?:total|montant)\s+h\.?t\.?|total\s+(?:excl\.?\s+vat|hors taxes)",
    "vat_amount": r"(?:(?:total|montant(?:\s+de la)?)\s+)?(?:t\.?v\.?a\.?|vat|tax|sales tax)"
                  r"(?:\s*\(?\s*\d{1,2}(?:[.,]\d+)?\s*%\s*\)?)?",
    "total_ttc": r"net\s+[àa]\s+payer|grand\s+total|(?:amount|balance)\s+due|"
                 r"total(?:\s+(?:t\.?t\.?c\.?|amount|due|incl\.?\s+vat))?|montant\s+ttc",
}
ANCHORS = [(name, re.compile(rf"^(?:{pattern})(?=\s|:|[€£$]|$)\s*:?\s*", re.I))
           for name, pattern in AMOUNT_LABELS.items()]


def amount(raw):
    # Swiss thousands separators are supported only when grouping is explicit.
    raw = raw.replace("’", "'").replace("−", "-")
    unit = rf"(?:[€£$]|{CURRENCY_CODES.pattern})"
    raw = re.sub(rf"^{unit}\s*|\s*{unit}$", "", raw)
    if re.fullmatch(r"\d{1,3}(?:'\d{3})+(?:[.,]\d{1,2})?", raw):
        raw = raw.replace("'", " ")
    return parse_amount(raw)


def printed_totals(pages, headers):
    observations = {name: [] for name in AMOUNT_FIELDS}
    for page in pages:
        if not page.rows:
            continue
        unit = median(block["layout_box"][3] - block["layout_box"][1]
                      for row in page.rows for block in row)
        for index, row in enumerate(page.rows):
            if index in headers[page.number]:
                continue
            if (row[0]["layout_box"][1] >= .6 * page.height
                    and any(layout.FOOTER.match(block["text"]) for block in row)):
                break
            cells = layout._cells(row, max(1, unit))
            for i, cell in enumerate(cells):
                label = " ".join(block["text"] for block in cell)
                matches = [(field, match) for field, pattern in ANCHORS if (match := pattern.match(label))]
                if not matches:
                    continue
                field, match = max(matches, key=lambda pair: pair[1].end())
                tail = label[match.end():]
                # Reject headings, tax bases, and composite labels before looking across the row.
                if tail and not re.match(r"^[+-]?(?:\d|[€£$]|[A-Z]{3}\s+\d)", tail):
                    continue
                following = []
                for group in cells[i + 1:]:
                    value_text = " ".join(block["text"] for block in group)
                    if any(pattern.match(value_text) for _, pattern in ANCHORS):
                        break
                    if amount(value_text) is not None:
                        following.append(group)
                inline = amount(tail) if tail else None
                if inline is not None and not following:
                    selected = cell
                elif not tail and len(following) == 1:
                    selected = following[0]
                else:
                    selected = []
                # Layout headings and label-only notes carry no competing value.
                if not selected:
                    if tail or following:
                        observations[field].append(None)
                    continue
                raw = tail if inline is not None else " ".join(block["text"] for block in selected)
                observations[field].append(amount(raw) if reliable(cell + selected) else None)
    return {name: next(iter(found)) if len(found := set(values)) == 1 else None
            for name, values in observations.items()}


def geometry(page):
    rows = [table.Row(page.number, [table.Word(*block["layout_box"], block["text"]) for block in row])
            for row in page.rows]
    headers = table.ocr_table_headers(rows, {i for i, row in enumerate(page.rows) if reliable(row)})
    return rows, headers


# In a compact borderless layout the explicit multiplication, designation and
# isolated right-hand total provide evidence even when no header was printed.
COMPACT = re.compile(r"^(\d+(?:[.,]\d+)?)\s*×\s*(.+?)\s+(?:à|@)\s+(.+)$", re.I)


def compact_lines(page):
    for row in page.rows:
        if len(row) < 2 or not reliable(row):
            continue
        unit = median(block["layout_box"][3] - block["layout_box"][1] for block in row)
        if row[-1]["layout_box"][0] - row[-2]["layout_box"][2] < unit:
            continue
        left = " ".join(block["text"] for block in row[:-1])
        match = COMPACT.fullmatch(left)
        if not match:
            continue
        qty, price, total = amount(match[1]), amount(match[3]), amount(row[-1]["text"])
        if (None not in (qty, price, total) and qty > 0 and total >= 0
                and abs(table.round_cent(qty * price) - total) <= table.LINE_TOLERANCE):
            yield dict(description=match[2], quantity=str(qty), unit_price=str(price), line_total=str(total),
                       confidence="high", issues=[], source=dict(page=page.number, blocks=row))


def reconstruct(page, rows, headers):
    extraction = table.Extraction()
    extraction.scan([(page.number, rows)], ocr_headers=headers)
    lines = extraction.result(1, [])["lines"] if extraction.lines else []
    origins = {tuple(round(axis, 2) for axis in block["layout_box"]): block for row in page.rows for block in row}
    for line in lines:
        cells = line["source"]["cells"]
        supports = [origins.get(tuple(word["bbox"])) for words in cells.values() for word in words]
        if not line["description"] or not supports or None in supports:
            continue
        for words in cells.values():
            for word in words:
                block = origins[tuple(word["bbox"])]
                word.update(polygon=block["polygon"], ocr_confidence=block["confidence"])
        if not reliable([origins[tuple(word["bbox"])] for word in cells.get("description", [])]):
            continue
        for kind, field in (("quantity", "quantity"), ("unit_price", "unit_price"), ("amount", "line_total"),
                            ("discount", "discount_percent"), ("vat_rate", "vat_rate"), ("vat_amount", "vat_amount")):
            if not reliable([origins[tuple(word["bbox"])] for word in cells.get(kind, [])]):
                line[field] = None
        if (line["confidence"] != "high" or not reliable(supports)
                or line["line_total"] is not None and Decimal(line["line_total"]) < 0):
            line.update(line_total=None, vat_amount_calculated=None, confidence="medium")
            line["issues"].append("amount_withheld")
        yield line
    if not headers:
        yield from compact_lines(page)


def analyze(path: Path):
    pages = list(read_pages(path))
    geometry_by_page = {page.number: geometry(page) for page in pages}
    headers = {number: header for number, (_, header) in geometry_by_page.items()}
    text = "\n\n".join(page.text for page in pages)
    ocr_used = any(page.source == "easyocr" for page in pages)
    contextual = layout.qualify_contextual_invoice(
        dict(pages=[page.as_layout() for page in pages], text=text, ocr_pages=int(ocr_used)))
    fields = contextual["fields"]
    observations = printed_totals(pages, headers)
    subtotal, vat, total = (observations[key] for key in AMOUNT_FIELDS)
    currencies = currency_evidence(text)
    corroborated = (None not in (subtotal, vat, total) and min(subtotal, vat, total) >= 0
                    and subtotal + vat == total and len(currencies) <= 1)
    fields.update({key: str(value) if corroborated else None for key, value in observations.items()})
    confident_currencies = currency_evidence("\n".join(
        block["text"] for page in pages for row in page.rows for block in row if reliable([block])))
    fields["currency"] = (currencies[0] if currencies == confident_currencies and len(currencies) == 1
                          and currencies[0] not in {"$", "¥"} else None)
    previous_verification = fields["verification"]
    date_evidence = previous_verification["fields"]["invoice_date"]["evidence"]
    fields = verify_invoice_fields(fields, text, ocr_used=ocr_used,
                                   contextual_labels=(f"Invoice No: {fields['invoice_number']}"
                                                      if fields["invoice_number"] else ""),
                                   contextual_date=date_evidence if fields["invoice_date"] else None)
    for key, value in previous_verification["fields"].items():
        if value["status"] == "withheld" and fields[key] is None:
            fields["verification"]["fields"][key] = value
            if key not in fields["verification"]["withheld"]:
                fields["verification"]["withheld"].append(key)
    if not corroborated:
        for key, value in observations.items():
            if value is not None:
                fields["verification"]["fields"][key] = dict(
                    status="withheld", extracted=str(value), reasons=["printed_amounts_not_corroborated"])
                if key not in fields["verification"]["withheld"]:
                    fields["verification"]["withheld"].append(key)
    lines = [line for page in pages for line in reconstruct(page, *geometry_by_page[page.number])]
    return dict(fields=fields, lines=lines, pages=pages, printed_amounts=observations,
                amounts_corroborated=corroborated)


def extract(path):
    result = analyze(path)
    return result["fields"], result["lines"], [bool(page.rows) for page in result["pages"]]
