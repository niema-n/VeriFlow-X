"""Extraction des lignes d'articles d'une facture PDF à texte natif (module A1, lecture seule).

Principe : aucune valeur n'est inventée. Le tableau est reconstruit à partir des coordonnées des mots
du texte natif (PyMuPDF), puis interprété par des règles explicites :

1. regroupement des mots en lignes visuelles (même ordonnée) ;
2. détection d'une ligne d'en-tête (désignation + montant + quantité ou prix unitaire) ;
3. affectation de chaque mot à la colonne dont il est le plus proche horizontalement (frontières médianes) ;
4. lecture des nombres en Decimal (formats français et anglais, ambiguïtés résolues par le reste du document
   ou signalées) ;
5. contrôles arithmétiques (quantité × prix unitaire × (1 − remise %) = montant HT, TVA, totaux) ;
6. indicateur de confiance par ligne fondé sur des règles, statut global complet / partiel / abstention.

Les continuations sans en-tête sont lues prudemment avec la géométrie précédente et restent à revoir.
Hors périmètre : nouveaux traitements OCR, tableaux sans ancrage identifiable, remises globales et texte pivoté.
"""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

import pymupdf

from backend.app.core import business_rules, money as currencies_reference
from backend.app.core.money import Reading, number_format, read_number, resolve  # noqa: F401  (réexportés)


METHOD = "pdf_native_layout"
VERSION = "A1.2-final"
MAX_PAGES = 50
CENT = Decimal("0.01")
HUNDRED = Decimal("100")

_ID = r"(?:ref(?:erence)?|referencia|code|codigo|cod|sku|no|nr|num(?:ero)?|number|nummer)"
_ITEM = r"(?:article|art|item|product|prod|produit|articulo|producto|artikel|material|stock|part)"
# « ref commande », « invoice no » ou « votre ref » ne désignent pas un article : sans mot d'article, ils sont refusés.
ITEM_REFERENCE = (rf"ref|reference|referencia|code|codigo|cod|sku(?: ?#)?|p ?n|{_ID}(?: (?:de l|de la|de|del|d))? {_ITEM}"
                  rf"|{_ITEM} ?{_ID}(?: (?:no|nr|number))?|المرجع")

COLUMN_PATTERNS = (  # ordre significatif : « prix unitaire » avant « unité », « montant tva » avant « montant »
    ("vat_amount", r"(montant|mt|total) (de la )?tva|tva montant|vat amount|tax amount|vat"
                   r" total|montant taxe|mwst betrag|cuota iva|importe iva|مبلغ الضريبة"),
    ("unit_price", r"p ?u( ht| hors taxes?)?|prix unit(aire)?( ht| hors taxes?)?|unit price( ht| excl vat| net)?"
                   r"|prix( ht)?|price|rate|einzelpreis|e preis|stuckpreis|preis|precio( unitario)?|p unitario"
                   r"|سعر الوحدة|ثمن الوحدة|السعر|unit cost|price each|prix unit(?:aire)? net|precio unit"
                   r"|unit price (?:excl(?:uding)?|net of) (?:vat|tax)|einzelpreis netto|preis je einheit"
                   r"|(?:(?:net|gross) )?(?:unit )?price(?: (?:net|gross))?(?: (?:ht|ttc))?"
                   r"|(?:p ?u|prix(?: unit(?:aire)?)?)(?: (?:net|brut))?(?: (?:ht|ttc|hors taxes?))?"
                   r"|precio(?: unit(?:ario)?)?(?: (?:neto|bruto))?|(?:netto|brutto)? ?(?:einzel|stuck)preis(?: (?:netto|brutto))?"),
    ("line_no", r"n ?o|#|ligne|line|pos|position|item no|no ligne|nr|num|linea|رقم"),
    ("reference", ITEM_REFERENCE),
    ("description", r"designation|description|libelle|article|produit|product|item|designation article"
                    r"|description article|prestation|service|beschreibung|bezeichnung|leistung|artikel"
                    r"|descripci[a-z]n|concepto|articulo|producto|الوصف|البيان|التعيين|الصنف"
                    r"|(?:item|product) description|description of goods(?: and services)?|details?|produit service"
                    r"|(?:libelle|designation|description) (?:de l |des |de |d )?(?:articles?|produits?|prestations?)"
                    r"|nature des prestations|artikel(?:bezeichnung|beschreibung)|descripcion del (?:articulo|producto)"),
    ("quantity", r"qte|qty|q ty|quantite|quantity|qt|nb|nombre|menge|anzahl|cantidad|cant|الكمية|العدد"
                 r"|(?:qte|quantite) facturee|(?:billed|invoiced) (?:qty|quantity)|cantidad facturada"),
    ("unit", r"unite|unit|u|uom|u o m|un|einheit|me|unidad|ud|الوحدة|unit of measure|unite de mesure"
             r"|mengeneinheit|unidad de medida"),
    ("discount", r"remise|rem|discount|disc|rabais|rabatt|descuento|dto|الخصم|line discount|remise ligne"
                 r"|discount rate"),
    ("vat_rate", r"tva|vat|tax|taux( de)?( tva)?|tax rate|vat rate|taux de tva|mwst( satz)?|ust|iva|tipo iva|الضريبة"
                 r"|tx tva|taux (?:de )?taxe|tipo de iva"),
    ("amount", r"montant( ht| net( ht)?| hors taxes?)?|total( ht| ligne| net( ht)?| hors taxes?)?|amount"
               r"( ht| excl vat| net)?|line total|total line|net amount|prix total( ht)?|mt ht|net|net ht"
               r"|betrag|gesamt(preis|betrag)?|summe|importe|importe total|المبلغ|الإجمالي|المجموع"
               r"|line amount|total price|extended (?:price|amount)|total amount|montant net ht|total ligne ht"
               r"|gesamtpreis netto|importe neto|(?:total|importe) linea|amount excl(?:uding)? (?:vat|tax)"
               r"|(?:(?:net|gross) )?(?:line )?(?:amount|total)(?: (?:net|gross))?(?: (?:ht|ttc))?"
               r"|montant(?: (?:net|brut))?(?: (?:ht|ttc))?|total(?: (?:net|brut))?(?: (?:ht|ttc))?"
               r"|importe(?: (?:neto|bruto))?|(?:netto|brutto)? ?(?:betrag|gesamtpreis)(?: (?:netto|brutto))?"),
)
NUMERIC_COLUMNS = ("quantity", "unit_price", "discount", "vat_rate", "vat_amount", "amount")
TOTAL_LABEL = re.compile(
    r"^(sous total|subtotal|sub total|total|net a payer|montant (ht|ttc|tva|total)|tva|vat|tax|amount due"
    r"|balance due|grand total|remise|discount|escompte|net ht|base ht|a payer"
    r"|zwischensumme|nettobetrag|summe|gesamtbetrag|gesamtsumme|rechnungsbetrag|zu zahlen|mwst|umsatzsteuer|rabatt"
    r"|base imponible|iva|cuota iva|importe total|descuento|المجموع|الإجمالي|المبلغ الاجمالي|المبلغ دون|الضريبة|ضريبة|الخصم)(\b|$)")
SUBTOTAL_LABEL = re.compile(
    r"^(sous total( ht)?|subtotal|sub total|total ht|montant ht|total hors taxes?|total excl vat|montant total ht|net ht"
    r"|base ht|total net ht|total net|net total|total net amount|gesamt netto|zwischensumme|nettobetrag|summe netto|netto gesamt|base imponible"
    r"|المجموع دون الرسوم|المبلغ دون الرسوم|المجموع الفرعي)$")
VAT_RATE_LABEL = re.compile(r"^(total )?(tva|vat|tax|mwst|ust|umsatzsteuer|iva|ضريبة القيمة المضافة|الضريبة)\b.*?(\d+(?:[.,]\d+)?) ?%")
VAT_TOTAL_LABEL = re.compile(r"^(total tva|montant tva|tva|vat|total vat|tax|total tax|montant total tva|mwst|umsatzsteuer"
                             r"|mwst betrag|iva|cuota iva|total iva|ضريبة القيمة المضافة|الضريبة على القيمة المضافة)$")
TTC_LABEL = re.compile(
    r"^(total ttc|montant ttc|net a payer|total a payer|a payer|amount due|total due|grand total"
    r"|total incl vat|total|balance due|total amount|montant total( ttc)?|gesamtbetrag|gesamtsumme"
    r"|rechnungsbetrag|gross total|total gross|gesamt brutto|zu zahlen|total factura|importe total|total a pagar|المبلغ الاجمالي|المجموع الكلي|الإجمالي)$")
GLOBAL_DISCOUNT_LABEL = re.compile(r"^(remise|discount|escompte|rabais|rabatt|descuento|الخصم)\b")

# Référentiel unique : codes ISO 4217 (hors codes qui sont aussi des mots) et écritures usuelles.
CURRENCY_CODES = {
    **{code: code for code in currencies_reference.MINOR_UNITS if code not in currencies_reference.KEYWORD_ONLY},
    **{mark: code for mark, code in currencies_reference.ALIASES.items() if mark.isalpha() and mark != "DT"}}
CURRENCY_SYMBOLS = {mark: code for mark, code in currencies_reference.ALIASES.items()
                    if len(mark) == 1 and not mark.isalpha()}
AMBIGUOUS_SYMBOLS = {"$", "¥"}
SYMBOLS = "".join(CURRENCY_SYMBOLS) + "".join(AMBIGUOUS_SYMBOLS)
UNIT_WORDS = {"kg", "g", "t", "l", "ml", "m", "m2", "m²", "m3", "m³", "cm", "mm", "km", "h", "heure", "heures",
              "j", "jour", "jours", "day", "days", "hr", "hrs", "hour", "hours", "pce", "pces", "pc", "pcs",
              "piece", "pieces", "pièce", "pièces", "u", "un", "unite", "unité", "unites", "unités", "unit",
              "units", "lot", "lots", "forfait", "box", "boite", "boîte", "carton", "cartons", "ea", "each",
              "mois", "month", "months", "an", "year"}
LOW_CONFIDENCE_ISSUES = {"arithmetic_mismatch", "ambiguous_number", "invalid_number", "missing_line_total",
                         "missing_description", "vat_amount_mismatch", "currency_conflict", "out_of_range",
                         "unexpected_text", "inferred_header"}


# Tirets typographiques des PDF (trait d'union conditionnel, signe moins U+2212…) ramenés à « - ».
DASHES = str.maketrans({c: "-" for c in "­‐‑‒–—−"})


def clean_word(text):
    return text.translate(DASHES).replace(" ", " ").replace(" ", " ").strip()


@dataclass
class Word:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str

    @property
    def xc(self):
        return (self.x0 + self.x1) / 2


@dataclass
class Row:
    page: int
    words: list
    y0: float = 0.0
    y1: float = 0.0

    def __post_init__(self):
        self.words.sort(key=lambda w: w.x0)
        self.y0 = min(w.y0 for w in self.words)
        self.y1 = max(w.y1 for w in self.words)

    @property
    def height(self):
        return self.y1 - self.y0

    @property
    def text(self):
        return " ".join(w.text for w in self.words)

    def groups(self):
        """Mots de chaque cellule (mêmes coupures que « cells »)."""
        gap = max(3.5, 0.45 * self.height)
        groups = [[self.words[0]]]
        for word in self.words[1:]:
            if word.x0 - groups[-1][-1].x1 > gap:
                groups.append([word])
            else:
                groups[-1].append(word)
        return groups

    def cells(self):
        """Groupes de mots séparés par un espacement nettement supérieur à une espace typographique."""
        gap = max(3.5, 0.45 * self.height)
        groups = [[self.words[0]]]
        for word in self.words[1:]:
            if word.x0 - groups[-1][-1].x1 > gap:
                groups.append([word])
            else:
                groups[-1].append(word)
        return [Word(g[0].x0, min(w.y0 for w in g), g[-1].x1, max(w.y1 for w in g), " ".join(w.text for w in g))
                for g in groups]

    def source(self):
        return {"page": self.page, "y": round(self.y0, 1), "text": self.text}


@dataclass
class Column:
    kind: str
    x0: float
    x1: float
    percent: bool = False
    currency: str | None = None


@dataclass
class Cell:
    raw: str = ""
    number: Reading | None = None
    currencies: set = field(default_factory=set)
    ambiguous_symbol: bool = False
    percent: bool = False
    extra: list = field(default_factory=list)


def normalize(text):
    text = text.replace("°", "o").replace("º", "o").replace(" ", " ").replace(" ", " ")
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()
    # Ponctuation de libellé retirée, mais pas les séparateurs décimaux (« 5,5 % » reste lisible).
    text = re.sub(r"(?<!\d)[.,]|[.,](?!\d)|[:;_'’/\\-]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


# --- Lecture des nombres ---------------------------------------------------------------------------------

def parse_cell(text):
    """Sépare devise, pourcentage, nombre et mots résiduels (unité, texte inattendu)."""
    cell = Cell(raw=text.strip())
    numbers = []
    for token in cell.raw.split():
        core = token
        while core and core[0] in SYMBOLS:
            if core[0] in AMBIGUOUS_SYMBOLS:
                cell.ambiguous_symbol = True
            else:
                cell.currencies.add(CURRENCY_SYMBOLS[core[0]])
            core = core[1:]
        while core and core[-1] in SYMBOLS + "%":
            if core[-1] == "%":
                cell.percent = True
            elif core[-1] in AMBIGUOUS_SYMBOLS:
                cell.ambiguous_symbol = True
            else:
                cell.currencies.add(CURRENCY_SYMBOLS[core[-1]])
            core = core[:-1]
        if not core:
            continue
        code = core.upper().rstrip(".")
        # Hors devises établies, un code doit être écrit en majuscules (« try », « top » sont des mots).
        if code in CURRENCY_CODES and (code in currencies_reference.EVERYWHERE or code in currencies_reference.ALIASES
                                       or core.rstrip(".") == code):
            cell.currencies.add(CURRENCY_CODES[code])
        elif re.fullmatch(r"[+-]?[\d.,'’\u066b\u066c]+", core):
            numbers.append(core)
        else:
            cell.extra.append(core)
    if numbers:
        cell.number = read_number(" ".join(numbers))
    return cell


# --- Mise en page ----------------------------------------------------------------------------------------

def group_rows(words, page):
    """Regroupe en lignes visuelles les mots dont le centre vertical est proche."""
    words = [Word(w.x0, w.y0, w.x1, w.y1, clean_word(w.text)) for w in words]
    words = sorted((w for w in words if w.text), key=lambda w: ((w.y0 + w.y1) / 2, w.x0))
    if not words:
        return []
    heights = sorted(w.y1 - w.y0 for w in words)
    tolerance = max(1.0, heights[len(heights) // 2] * 0.5)
    rows, current, center = [], [], None
    for word in words:
        middle = (word.y0 + word.y1) / 2
        if current and abs(middle - center) > tolerance:
            rows.append(Row(page, current))
            current = []
        current.append(word)
        center = sum((w.y0 + w.y1) / 2 for w in current) / len(current)
    rows.append(Row(page, current))
    return rows


def classify_header_cell(text):
    label = normalize(text)
    currency = None
    hint = re.search(r"\(([^)]*)\)", text)
    if hint:
        inner = hint.group(1).strip()
        currency = CURRENCY_SYMBOLS.get(inner) or CURRENCY_CODES.get(inner.upper())
        label = normalize(text[:hint.start()] + text[hint.end():])
    percent = "%" in label
    label = re.sub(r"\s+", " ", label.replace("%", " ")).strip()
    tokens = label.split()
    if tokens and tokens[-1].upper() in CURRENCY_CODES:
        currency = currency or CURRENCY_CODES[tokens[-1].upper()]
        label = " ".join(tokens[:-1])
    for kind, pattern in COLUMN_PATTERNS:
        if re.fullmatch(pattern, label):
            return kind, percent, currency
    # Un libell? compos? est un indice lexical : supprimer seulement les qualifiants, pas les r?les.
    tokens = [t for t in label.split() if t not in {'goods','billed','invoiced','ordered','supplied','des','de','the','of'}]
    simplified = ' '.join(tokens)
    if simplified != label:
        for kind, pattern in COLUMN_PATTERNS:
            if re.fullmatch(pattern, simplified):
                return kind, percent, currency
    return None, percent, currency


def _joined(words):
    return Word(words[0].x0, min(w.y0 for w in words), words[-1].x1, max(w.y1 for w in words),
                " ".join(w.text for w in words))


def _split(words, known):
    """Découpe une cellule inconnue en intitulés tous connus (le plus long d'abord) ; None si impossible."""
    for end in range(len(words), 0, -1):
        head = _joined(words[:end])
        if not known(head.text):
            continue
        if end == len(words):
            return [head]
        rest = _split(words[end:], known)
        if rest is not None:
            return [head, *rest]
    return None


def header_cells(row, classify):
    """Cellules d'un en-tête : des intitulés trop proches, lus comme un seul, sont séparés à une limite de mot."""
    found = []
    for group in row.groups():
        cell = _joined(group)
        if classify(cell.text)[0] is None and 1 < len(group) <= 8:
            found.extend(_split(group, lambda text: classify(text)[0] is not None) or [cell])
        else:
            found.append(cell)
    return found


def merge_header_rows(upper, lower):
    """Intitulés écrits sur deux lignes : chaque mot du bas rejoint la cellule du haut qu'il chevauche."""
    cells = [[cell] for cell in upper.cells()]
    for cell in lower.cells():
        over = next((c for c in cells if min(c[0].x1, cell.x1) - max(c[0].x0, cell.x0) > 0), None)
        if over is not None:
            over.append(cell)
        else:
            cells.append([cell])
    words = [Word(min(w.x0 for w in c), min(w.y0 for w in c), max(w.x1 for w in c), max(w.y0 for w in c) + upper.height,
                  " ".join(w.text for w in c)) for c in sorted(cells, key=lambda c: c[0].x0)]
    return Row(upper.page, [Word(w.x0, upper.y0, w.x1, upper.y1, w.text) for w in words])


_SECONDARY = re.compile(r"\b(?:ttc|gross|brut|bruto|brutto|incl)\b")


def distinct_columns(columns, labels):
    """Deux colonnes de même nature (brut et net, HT et TTC) : la brute est gardée à part, la nette sert au calcul."""
    for kind in ("unit_price", "amount"):
        same = [i for i, c in enumerate(columns) if c.kind == kind]
        if len(same) == 2:
            gross = [i for i in same if _SECONDARY.search(normalize(labels[i]))]
            if len(gross) == 1:
                columns[gross[0]].kind = f"{kind}_gross"
    return len({c.kind for c in columns}) == len(columns)


def detect_header(row):
    columns, labels = [], []
    for cell in header_cells(row, classify_header_cell):
        kind, percent, currency = classify_header_cell(cell.text)
        if kind is None:
            return None
        columns.append(Column(kind, cell.x0, cell.x1, percent, currency))
        labels.append(cell.text)
    if not distinct_columns(columns, labels):
        return None
    kinds = {c.kind for c in columns}
    if {"description", "amount"} <= kinds and kinds & {"quantity", "unit_price"} and len(kinds) >= 3:
        return columns
    return None


def _ocr_header_kinds(row):
    if len(row.text.split()) > 16:
        return []
    kinds = []
    for word in row.words:
        tokens = word.text.split()
        start = 0
        while start < len(tokens):
            for end in range(len(tokens), start, -1):
                kind, _, _ = classify_header_cell(" ".join(tokens[start:end]))
                if kind in {"description", "quantity", "unit_price", "amount"}:
                    kinds.append(kind)
                    start = end
                    break
            else:
                return []
    return kinds


def ocr_table_headers(rows, reliable_rows):
    """Recover merged OCR headings using measured numeric tracks, without dividing OCR boxes."""
    headers = {}
    for i, row in enumerate(rows):
        if i not in reliable_rows:
            continue
        if header := detect_header(row):
            headers[i] = header
            continue
        kinds = _ocr_header_kinds(row)
        if len(kinds) != 4 or kinds[0] != "description" or set(kinds[1:]) != {"quantity", "unit_price", "amount"}:
            continue
        tracks = []
        previous = row
        for j, item in enumerate(rows[i + 1:i + 7], i + 1):
            if item.y0 - previous.y1 > 3 * max(row.height, item.height):
                break
            previous = item
            if j not in reliable_rows or len(item.words) < 4:
                continue
            description, number_words = item.words[:-3], item.words[-3:]
            if not any(char.isalpha() for char in cell_text(description)):
                continue
            parsed = [parse_cell(word.text) for word in number_words]
            if any(not cell.number or not cell.number.valid or cell.extra or cell.percent for cell in parsed):
                continue
            fmt = number_format([cell.number for cell in parsed])
            values = {kind: resolve(cell.number, fmt).value for kind, cell in zip(kinds[1:], parsed, strict=True)}
            if (None in values.values() or values["quantity"] <= 0
                    or round_amount(values["quantity"] * values["unit_price"], None, values["amount"]) != values["amount"]):
                continue
            tracks.append((description[-1].x1, *((word.x0, word.x1) for word in number_words)))
        if len(tracks) < 2:
            continue
        description_edges, *numeric_tracks = zip(*tracks, strict=True)
        intervals = [(min(left for left, _ in track), max(right for _, right in track)) for track in numeric_tracks]
        right_edges = [[right for _, right in track] for track in numeric_tracks]
        if (any(max(edge) - min(edge) > row.height for edge in right_edges)
                or any(left - previous < .5 * row.height for (left, _), previous in
                       zip(intervals, [max(description_edges), *(right for _, right in intervals[:-1])], strict=True))):
            continue
        headers[i] = [Column("description", row.words[0].x0, max(description_edges)),
                      *(Column(kind, *limits) for kind, limits in zip(kinds[1:], intervals, strict=True))]
    return headers


def assign_words(row, columns, bounds=None):
    if bounds is None:
        bounds = [(left.x1 + right.x0) / 2 for left, right in zip(columns, columns[1:])]
    values = {c.kind: [] for c in columns}
    gap = max(3.5, 0.45 * row.height)
    previous_kind, previous_word = None, None
    for word in row.words:
        kind = columns[sum(word.xc > b for b in bounds)].kind
        # Désignation qui déborde : un mot sans chiffre, collé (espacement normal) au mot précédent de la
        # désignation, reste dans la désignation au lieu de polluer une colonne numérique.
        if (kind != "description" and previous_kind == "description" and not re.search(r"\d", word.text)
                and not is_value_token(word.text) and "%" not in word.text
                and word.x0 - previous_word.x1 <= gap):
            kind = "description"
        values[kind].append(word)
        previous_kind, previous_word = kind, word
    return values


def cell_text(words):
    return " ".join(word.text for word in words)


def assign(row, columns):
    """Chaque mot va à la colonne contenant son centre."""
    return {kind: cell_text(words) for kind, words in assign_words(row, columns).items()}


def recover_shifted_numbers(row, columns, original):
    """Try a narrower, right-shifted mapping only for a visibly merged numeric cell."""
    if (original.get("quantity") != [] or not original.get("amount") or original.get("discount")
            or not original.get("unit_price")):
        return original
    price = parse_cell(cell_text(original["unit_price"]))
    if price.number is None or price.number.valid:
        return original
    bounds = []
    movable = {"quantity", "unit_price", "vat_rate"}
    for left, right in zip(columns, columns[1:]):
        shift = (left.kind, right.kind) in {("quantity", "unit_price"), ("unit_price", "vat_rate")}
        bounds.append(right.x0 if shift else (left.x1 + right.x0) / 2)
    candidate = assign_words(row, columns, bounds)
    if any(candidate[kind] != words for kind, words in original.items() if kind not in movable):
        return original
    qty, unit, total = (parse_cell(cell_text(candidate[kind])) for kind in ("quantity", "unit_price", "amount"))
    if (qty.currencies or qty.ambiguous_symbol or qty.percent or qty.extra or unit.extra or total.extra
            or any(cell.number is None or not cell.number.valid for cell in (qty, unit, total))):
        return original
    if candidate.get("vat_rate") != original.get("vat_rate"):
        rate = parse_cell(cell_text(candidate["vat_rate"]))
        previous_rate = parse_cell(cell_text(original["vat_rate"]))
        if (rate.number != previous_rate.number or rate.extra or rate.currencies
                or rate.ambiguous_symbol or not rate.percent):
            return original
    # Printed values must agree. Never derive a value from the calculation.
    numbers = [cell.number for cell in (qty, unit, total)]
    fmt = number_format(numbers)
    quantity, unit_price, amount = (resolve(number, fmt).value for number in numbers)
    if None in (quantity, unit_price, amount) or quantity <= 0 or round_amount(quantity * unit_price, None, amount) != amount:
        return original
    return candidate


def line_source(item):
    first = item["row"]
    continuations = item.get("continuations", [])
    source = {"header_inference": [c.inference for c in item["columns"] if hasattr(c, "inference")][:1], "page": first.page, "rows": [row.source() for row in (first, *continuations)]}
    if "words" in item:  # Procurement also uses build_line, with its original source contract.
        words = {kind: list(value) for kind, value in item["words"].items() if value}
        for row in continuations:
            words.setdefault("description", []).extend(assign_words(row, item["columns"])["description"])
        source["cells"] = {
            kind: [{"text": word.text, "bbox": [round(value, 2) for value in
                     (word.x0, word.y0, word.x1, word.y1)]} for word in entries]
            for kind, entries in words.items()
        }
    return source


def is_value_token(token):
    core = token.strip(SYMBOLS)
    return not core or core.upper().rstrip(".") in CURRENCY_CODES or bool(re.fullmatch(r"[+-]?[\d.,]+", core))


def split_label_value(row):
    """Libellé à gauche, valeur à droite : les derniers mots numériques ou monétaires (jamais un « % »)."""
    words = [w.text for w in row.words]
    start = len(words)
    while start > 0 and is_value_token(words[start - 1]):
        start -= 1
    value = " ".join(words[start:])
    if not re.search(r"\d", value):
        return " ".join(words), ""
    return " ".join(words[:start]), value


_TOTAL_WORDS = frozenset((
    "total subtotal sub sous net netto gross brut bruto brutto grand ht ttc taxes tax vat tva excl incl amount montant due "
    "balance order invoice facture commande general global a payer to pay gesamt gesamtbetrag gesamtsumme summe "
    "zwischensumme importe neto factura pedido hors").split())
_TOTAL_CORE = frozenset("total subtotal summe zwischensumme gesamtbetrag gesamtsumme payer due".split())


def is_total_label(label):
    """Libellé fait uniquement de vocabulaire de totaux, dont au moins un mot qui annonce un total."""
    words = normalize(label).split()
    return bool(TOTAL_LABEL.match(" ".join(words))) or bool(
        words and set(words) <= _TOTAL_WORDS and set(words) & _TOTAL_CORE)


def is_total_row(row, columns):
    label, _ = split_label_value(row)
    values = assign(row, columns)
    quantity = values.get("quantity")
    # Un article porte une quantité chiffrée ET un prix ou un montant. Une valeur seule, même tombée sous la colonne
    # « quantité » quand les colonnes sont permutées, est celle du total.
    article = bool(quantity and quantity[:1].isdigit()
                   and any(re.search(r"\d", values.get(k) or "") for k in ("unit_price", "amount")))
    return is_total_label(label) and not article


# --- Interprétation --------------------------------------------------------------------------------------

def money(value):
    return None if value is None else str(value)


def places_for(currency, printed=None) -> int:
    """Décimales d'arrondi : celles de la devise ; devise inconnue : celles du montant imprimé (deux au moins)."""
    if currencies_reference.is_currency(currency):
        return currencies_reference.minor_units(currency)
    return max(2, currencies_reference.significant_decimals(printed)) if printed is not None else 2


def round_amount(value, currency=None, printed=None):
    return value.quantize(Decimal(1).scaleb(-places_for(currency, printed)), rounding=ROUND_HALF_UP)


def line_tolerance(currency=None, printed=None):
    if currencies_reference.is_currency(currency):
        return business_rules.tolerance("line_amount", currency)
    return business_rules.tolerance("line_amount", None) * Decimal(1).scaleb(2 - places_for(None, printed))


class Extraction:
    def __init__(self):
        self.lines, self.totals_rows, self.warnings, self.readings = [], [], [], []
        self.currencies, self.ambiguous_symbol = Counter(), False
        self.columns_seen = []

    def warn(self, message):
        if message not in self.warnings:
            self.warnings.append(message)

    def document_currency(self):
        known = {code for code in self.currencies if code}
        return next(iter(known)) if len(known) == 1 else None

    def cell(self, text):
        parsed = parse_cell(text)
        self.currencies.update(parsed.currencies)
        self.ambiguous_symbol |= parsed.ambiguous_symbol
        if parsed.number is not None:
            self.readings.append(parsed.number)
        return parsed

    def add_item(self, row, columns):
        words = recover_shifted_numbers(row, columns, assign_words(row, columns))
        values = {kind: cell_text(value) for kind, value in words.items()}
        cells = {kind: self.cell(values[kind]) if kind in NUMERIC_COLUMNS else values[kind]
                 for kind in values}
        self.lines.append({"row": row, "columns": columns, "cells": cells, "words": words})

    def scan(self, pages, *, ocr_headers=None):
        carry = None
        for page_number, rows in pages:
            columns, previous, in_table, totals = carry, None, carry is not None, False
            continuing = carry is not None
            skip = None
            for i, row in enumerate(rows):
                if i == skip:
                    continue
                header = detect_header(row) if ocr_headers is None else ocr_headers.get(i)
                if (header is None and ocr_headers is None and not in_table and i + 1 < len(rows)
                        and rows[i + 1].y0 - row.y1 <= 0.8 * row.height and not re.search(r"\d", row.text + rows[i + 1].text)):
                    header = detect_header(merge_header_rows(row, rows[i + 1]))
                    if header:
                        skip, row = i + 1, rows[i + 1]
                if header is None and ocr_headers is None and not in_table:
                    from backend.app.services.table_structure import infer_header
                    header = infer_header(row, rows[i+1:i+5], classify_header_cell, {'description','amount'})
                    if header:
                        self.warn('En-tête inféré par structure et valeurs : revue humaine requise.')
                if header:
                    continuing = False
                    columns, in_table, totals, previous = header, True, False, row
                    self.columns_seen = [c.kind for c in header]
                    for column in header:
                        if column.currency:
                            self.currencies[column.currency] += 1
                    continue
                if in_table and is_total_row(row, columns):
                    in_table, totals = False, True
                if in_table:
                    values = assign(row, columns)
                    if continuing:
                        printed = [parse_cell(values.get(k, '')) for k in ('quantity','unit_price','amount')]
                        if sum(p.number is not None for p in printed) < 2:
                            self.warn(f'Continuation sans ancrage numérique ignorée (page {row.page}).')
                            continue
                    # Une ligne d'article porte au moins un chiffre dans une colonne numérique, un numéro de
                    # ligne ou une référence : du texte qui déborde sur ces colonnes n'en est pas une.
                    numeric = any(re.search(r"\d", values.get(k) or "") for k in NUMERIC_COLUMNS) \
                        or re.fullmatch(r"\d{1,6}", values.get("line_no") or "") or values.get("reference")
                    identified = any(values.get(k) for k in ("description", "reference", "unit_price", "line_no")) or any(
                        values.get(k) for k in values if k.endswith("quantity"))
                    if numeric and identified:
                        self.add_item(row, columns)
                    elif numeric:   # un montant seul n'est pas une ligne d'article : signalé, jamais ajouté à vide
                        self.warn(f"Ligne sans désignation, référence ni quantité non retenue (page {row.page}) : "
                                  f"« {row.text[:80]} ».")
                    elif (self.lines and self.lines[-1]["row"].page == row.page and values.get("description")
                          and set(k for k, v in values.items() if v) == {"description"}
                          and previous is not None and row.y0 - previous.y1 <= 1.2 * max(row.height, 1.0)):
                        self.lines[-1].setdefault("continuations", []).append(row)
                    else:
                        self.warn(f"Texte ignoré dans le tableau (page {row.page}) : « {row.text[:80]} ».")
                    previous = row
                elif totals:
                    self.totals_rows.append(row)
            carry = columns if in_table else None
            if in_table:
                self.warn(f"Tableau sans ligne de totaux en fin de page {page_number} : continuation géométrique prudente, revue requise.")

    def build_line(self, index, item, fmt):
        cells, issues = item["cells"], []
        if any(hasattr(c, 'inference') for c in item['columns']):
            issues.append('inferred_header')
        by_kind = {c.kind: c for c in item["columns"]}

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

        quantity, unit_price, line_total = number("quantity"), number("unit_price"), number("amount")
        discount, vat_rate, vat_amount = number("discount"), number("vat_rate"), number("vat_amount")
        if quantity and discount is None:
            def candidates(kind):
                cell = cells.get(kind)
                reading = cell.number if isinstance(cell, Cell) else None
                return set((reading.candidates or {}).values()) if reading is not None and reading.value is None else set()

            prices, totals_ = candidates("unit_price") or {unit_price}, candidates("amount") or {line_total}
            if (unit_price is None or line_total is None) and None not in prices | totals_:
                fits = [(p, t) for p in prices for t in totals_ if quantity * p == t]
                if len(fits) == 1:
                    unit_price, line_total = fits[0]
                    issues[:] = [i for i in issues if i != "ambiguous_number"]
        unit = cells.get("unit") or None
        quantity_cell = cells.get("quantity")
        if isinstance(quantity_cell, Cell) and quantity_cell.extra:
            word = " ".join(quantity_cell.extra)
            if unit is None and word.casefold() in UNIT_WORDS:
                unit = word
            else:
                issues.append("unexpected_text")
        for kind in ("unit_price", "amount", "discount", "vat_rate", "vat_amount"):
            cell = cells.get(kind)
            if isinstance(cell, Cell) and cell.extra:
                issues.append("unexpected_text")
        if discount is not None and not (cells["discount"].percent or by_kind["discount"].percent):
            issues.append("discount_kind_unknown")
            discount = None
            discount_unknown = True
        else:
            discount_unknown = False
        if vat_rate is not None and not (cells["vat_rate"].percent or by_kind["vat_rate"].percent):
            issues.append("vat_rate_kind_unknown")
            vat_rate = None
        currencies = set()
        for kind in ("unit_price", "amount", "vat_amount"):
            cell = cells.get(kind)
            if isinstance(cell, Cell):
                currencies |= cell.currencies
        if len(currencies) > 1:
            issues.append("currency_conflict")
        # avoir : quantité négative admise quand le montant de la ligne l'est aussi
        if quantity is not None and (quantity == 0 or (quantity < 0 and not (line_total is not None and line_total < 0))):
            issues.append("out_of_range")
        for value in (discount, vat_rate):
            if value is not None and not (0 <= value <= HUNDRED):
                issues.append("out_of_range")

        description_parts = [cells.get("description") or ""]
        description_parts += [assign(r, item["columns"])["description"] for r in item.get("continuations", [])]
        description = " ".join(p for p in description_parts if p).strip() or None
        if description is None:
            issues.append("missing_description")
        if quantity is None and "words" in item:
            issues.append("missing_quantity")
        if line_total is None:
            issues.append("missing_line_total")

        raw_line_no = (cells.get("line_no") or "").strip()
        if raw_line_no:
            line_number = int(raw_line_no) if re.fullmatch(r"\d{1,6}", raw_line_no) else None
            line_number_source = "document" if line_number is not None else "sequence"
            if line_number is None:
                issues.append("invalid_line_number")
        else:
            line_number, line_number_source = None, "sequence"
        if line_number is None:
            line_number = index

        arithmetic = {"status": "not_checkable", "expected_line_total": None, "difference": None}
        if None not in (quantity, unit_price, line_total) and not discount_unknown:
            expected = quantity * unit_price
            if discount is not None:
                expected = expected * (HUNDRED - discount) / HUNDRED
            currency = self.document_currency()
            expected = round_amount(expected, currency, line_total)
            difference = line_total - expected
            ok = abs(difference) <= line_tolerance(currency, line_total)
            arithmetic = {"status": "ok" if ok else "mismatch", "expected_line_total": money(expected),
                          "difference": money(difference)}
            if not ok:
                issues.append("arithmetic_mismatch")
        else:
            missing = [n for n, v in (("quantity", quantity), ("unit_price", unit_price),
                                      ("line_total", line_total)) if v is None]
            arithmetic["reason"] = ("remise de nature inconnue" if discount_unknown
                                    else "valeurs absentes : " + ", ".join(missing))

        vat_calculated = (round_amount(line_total * vat_rate / HUNDRED, self.document_currency(), line_total)
                          if None not in (line_total, vat_rate) else None)
        vat_check = "not_checkable"
        if vat_calculated is not None and vat_amount is not None:
            vat_check = "ok" if abs(vat_amount - vat_calculated) <= line_tolerance(self.document_currency(), line_total) else "mismatch"
            if vat_check == "mismatch":
                issues.append("vat_amount_mismatch")
        if line_total is not None and line_total < 0:
            issues.append("negative_amount")

        issues = list(dict.fromkeys(issues))
        if set(issues) & (LOW_CONFIDENCE_ISSUES | {'inferred_header'}):
            confidence = "low"
        elif arithmetic["status"] == "ok" and not issues:
            confidence = "high"
        else:
            confidence = "medium"
        return {
            "line_number": line_number,
            "line_number_source": line_number_source,
            "reference": (cells.get("reference") or "").strip() or None,
            "description": description,
            "quantity": money(quantity),
            "unit": unit,
            "unit_price": money(unit_price),
            "discount_percent": money(discount),
            "line_total": money(line_total),
            "vat_rate": money(vat_rate),
            "vat_amount": money(vat_amount),
            "vat_amount_calculated": money(vat_calculated),
            "currency": next(iter(currencies)) if len(currencies) == 1 else None,
            "checks": {"arithmetic": arithmetic, "vat": vat_check},
            "confidence": confidence,
            "issues": issues,
            "source": line_source(item),
            "_values": {"line_total": line_total, "vat_rate": vat_rate},
        }

    def collect_totals(self):
        """Lecture des cellules de totaux avant la détermination du format numérique (leurs votes comptent)."""
        self.totals_cells = []
        for row in self.totals_rows:
            label, value = split_label_value(row)
            if label and value:
                label = re.sub(r"\s+", " ", normalize(label).replace("%", " % ")).strip()
                self.totals_cells.append((label, self.cell(value)))

    def read_totals(self, fmt):
        found = {"subtotal_ht": [], "vat_amount": [], "total_ttc": []}
        breakdown = {}
        for label_compact, value_cell in self.totals_cells:
            reading = resolve(value_cell.number, fmt) if value_cell.number else None
            value = reading.value if reading is not None and reading.valid else None
            rate = VAT_RATE_LABEL.match(label_compact)
            if GLOBAL_DISCOUNT_LABEL.match(label_compact):
                self.warn("Remise globale détectée : non prise en charge en A1, totaux à vérifier manuellement.")
                self.global_discount = True
            elif SUBTOTAL_LABEL.match(label_compact):
                found["subtotal_ht"].append(value)
            elif rate:
                rate_reading = resolve(read_number(rate.group(3)), fmt)
                key = rate_reading.value if rate_reading.valid else None
                breakdown.setdefault(key, []).append(value)
            elif VAT_TOTAL_LABEL.match(label_compact):
                found["vat_amount"].append(value)
            elif TTC_LABEL.match(label_compact):
                found["total_ttc"].append(value)
        totals = {}
        for key, values in found.items():
            distinct = set(values)
            if len(distinct) > 1 or None in distinct:
                self.warn(f"Total du document ambigu ou illisible : {key}.")
                totals[key] = None
            else:
                totals[key] = values[0] if values else None
        rates = {}
        for rate, values in breakdown.items():
            if rate is None or len(set(values)) != 1 or values[0] is None:
                self.warn("Ventilation de TVA du document ambiguë ou illisible.")
                continue
            rates[rate] = values[0]
        return totals, rates

    def result(self, page_count, pages_without_text):
        self.global_discount = False
        self.collect_totals()
        fmt = number_format(self.readings)
        if fmt == "mixed":
            self.warn("Formats numériques français et anglais mélangés : les nombres ambigus ne sont pas lus.")
        lines = [self.build_line(i + 1, item, fmt) for i, item in enumerate(self.lines)]
        totals, document_rates = self.read_totals(fmt)
        known = {c for c in self.currencies if c}
        if len(known) == 1:
            currency = next(iter(known))
        else:
            currency = None
            if len(known) > 1:
                self.warn("Plusieurs devises détectées (" + ", ".join(sorted(known)) + ") : devise non retenue.")
        if self.ambiguous_symbol and currency is None:
            self.warn("Symbole « $ » sans code de devise : devise non identifiable.")

        checks = []
        line_values = [l["_values"]["line_total"] for l in lines]
        computed_subtotal = sum(line_values, Decimal("0")) if lines and None not in line_values else None

        def compare(code, expected, found, tolerance=Decimal("0")):
            if expected is None or found is None:
                status = "not_checkable"
            else:
                status = "ok" if abs(expected - found) <= tolerance else "mismatch"
            checks.append({"code": code, "status": status, "calculated": money(expected), "document": money(found)})
            return status

        compare("subtotal_ht_vs_lines", computed_subtotal, totals["subtotal_ht"])
        rates_by_line = {}
        for line in lines:
            rate = line["_values"]["vat_rate"]
            rates_by_line.setdefault(rate, []).append(line["_values"]["line_total"])
        calculated_breakdown = {}
        if lines and None not in rates_by_line and all(None not in v for v in rates_by_line.values()):
            calculated_breakdown = {rate: round_amount(sum(values, Decimal("0")) * rate / HUNDRED, currency)
                                    for rate, values in rates_by_line.items()}
        for rate in sorted(set(calculated_breakdown) | set(document_rates)):
            tolerance = line_tolerance(currency) * max(1, len(rates_by_line.get(rate, [])))
            compare(f"vat_{rate}%", calculated_breakdown.get(rate), document_rates.get(rate), tolerance)
        document_vat = totals["vat_amount"]
        if document_vat is None and document_rates:
            document_vat = sum(document_rates.values(), Decimal("0"))
        calculated_vat = sum(calculated_breakdown.values(), Decimal("0")) if calculated_breakdown else None
        compare("vat_total_vs_lines", calculated_vat, document_vat,
                line_tolerance(currency) * max(1, len(lines)))
        document_ttc = (totals["subtotal_ht"] + document_vat
                        if None not in (totals["subtotal_ht"], document_vat) else None)
        compare("total_ttc_vs_subtotal_plus_vat", document_ttc, totals["total_ttc"])
        for check in checks:
            if check["status"] == "mismatch":
                self.warn(f"Contrôle en échec : {check['code']} (calculé {check['calculated']}, "
                          f"document {check['document']}).")

        if pages_without_text:
            self.warn("Pages sans texte natif ignorées (OCR non pris en charge en A1) : "
                      + ", ".join(map(str, pages_without_text)) + ".")
        for line in lines:
            line.pop("_values")
            if line["confidence"] != "high":
                self.warn(f"Ligne {line['line_number']} : confiance {line['confidence']} "
                          f"({', '.join(line['issues']) or 'contrôle arithmétique impossible'}).")
        subtotal_ok = checks[0]["status"] == "ok"
        complete = (lines and all(l["confidence"] == "high" for l in lines) and subtotal_ok
                    and not any(c["status"] == "mismatch" for c in checks) and not pages_without_text
                    and not self.global_discount)
        return {
            **base_result(page_count, "complete" if complete else "partial"),
            "number_format": fmt,
            "currency": currency,
            "columns": self.columns_seen,
            "lines": lines,
            "totals": {
                "lines_subtotal_calculated": money(computed_subtotal),
                "document_subtotal_ht": money(totals["subtotal_ht"]),
                "document_vat_amount": money(totals["vat_amount"]),
                "document_total_ttc": money(totals["total_ttc"]),
                "vat_breakdown_document": [{"rate": money(r), "amount": money(a)}
                                           for r, a in sorted(document_rates.items())],
                "vat_breakdown_calculated": [{"rate": money(r), "amount": money(a)}
                                             for r, a in sorted(calculated_breakdown.items())],
            },
            "checks": checks,
            "warnings": self.warnings,
            "requires_review": not complete or bool(self.warnings),
        }


def base_result(page_count, status, reason=None, message=None):
    return {"method": METHOD, "version": VERSION, "status": status, "abstention_reason": reason,
            "message": message, "page_count": page_count, "persisted": False}


def abstain(page_count, reason, message):
    return {**base_result(page_count, "abstained", reason, message), "number_format": None, "currency": None,
            "columns": [], "lines": [], "totals": None, "checks": [], "warnings": [message],
            "requires_review": True}


def extract_line_items_from_pages(pages, page_count=None):
    """pages : liste de (numéro de page, liste de Word). Fonction pure, sans accès fichier."""
    page_count = len(pages) if page_count is None else page_count
    with_text = [(number, group_rows(words, number)) for number, words in pages if words]
    without_text = [number for number, words in pages if not words]
    if not with_text:
        return abstain(page_count, "no_native_text",
                       "Aucun texte natif : document scanné ou image, OCR requis (non pris en charge en A1).")
    extraction = Extraction()
    extraction.scan(with_text)
    if not extraction.columns_seen:
        return abstain(page_count, "no_table_header",
                       "Aucun en-tête de tableau de lignes reconnu (désignation, quantité ou prix unitaire, "
                       "montant) : extraction non tentée.")
    if not extraction.lines:
        return abstain(page_count, "no_line_items", "En-tête reconnu mais aucune ligne d'article lisible.")
    return extraction.result(page_count, without_text)


def extract_line_items(file_path: Path) -> dict:
    with pymupdf.open(file_path) as document:
        page_count = document.page_count
        if page_count > MAX_PAGES:
            return abstain(page_count, "too_many_pages", f"Plus de {MAX_PAGES} pages : non pris en charge.")
        pages = [(index + 1, [Word(*w[:5]) for w in page.get_text("words", sort=True)])
                 for index, page in enumerate(document)]
    return extract_line_items_from_pages(pages, page_count)


def extract_spatial_preview(rows, *, contextual=False, page_number=1) -> dict:
    """Reconstruit un tableau OCR expérimental avec les boîtes réellement observées."""
    from backend.app.services.ocr_service import SPATIAL_READ_CONFIDENCE

    if contextual:
        geometry = [Row(page_number, [Word(*block["layout_box"], block["text"]) for block in row]) for row in rows]
        extraction = Extraction()
        reliable_rows = {i for i, row in enumerate(rows)
                         if all(block["confidence"] >= SPATIAL_READ_CONFIDENCE for block in row)}
        extraction.scan([(page_number, geometry)], ocr_headers=ocr_table_headers(geometry, reliable_rows))
        result = {"lines": extraction.result(1, [])["lines"] if extraction.lines else []}
    else:
        words = [Word(*block["layout_box"], block["text"]) for row in rows for block in row]
        result = extract_line_items_from_pages([(page_number, words)])
    origins = {}
    for row in rows:
        for block in row:
            box = tuple(round(axis, 2) for axis in block["layout_box"])
            origins[box] = block if box not in origins else None
    retained = []
    for line in result["lines"]:
        cells = line["source"]["cells"]
        supports = [origins.get(tuple(word["bbox"])) for words in cells.values() for word in words]
        if (line["confidence"] != "high" or not supports
                or any(not point or point["confidence"] < SPATIAL_READ_CONFIDENCE for point in supports)
                or not any(char.isalpha() for char in (line.get("description") or ""))):
            continue
        for words in cells.values():
            for word in words:
                origin = origins[tuple(word["bbox"])]
                word["polygon"] = origin["polygon"]
                word["ocr_confidence"] = origin["confidence"]
        retained.append(line)
    return {"lines": retained, "unfiltered_count": len(result["lines"]),
            "rejected_count": len(result["lines"]) - len(retained),
            "requires_review": True}
