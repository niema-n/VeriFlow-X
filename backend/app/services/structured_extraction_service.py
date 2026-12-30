"""P7.B1.4 — association spatiale libellé/valeur sur la représentation commune (fonctions pures).

Aucune règle ne dépend d'un fournisseur, d'un identifiant, d'un montant ou d'un gabarit. Un libellé peut se trouver
n'importe où sur une ligne ; sa valeur est cherchée à sa droite, puis en dessous dans la même colonne. Plusieurs
valeurs différentes pour un même champ, à force de libellé égale, donnent une abstention. Rien n'est calculé ici :
les valeurs sont celles imprimées, avec leur preuve (page, libellé, texte brut, boîtes, confiance OCR).
"""

import re
import unicodedata
from decimal import Decimal
from statistics import median

from backend.app.core import money
from backend.app.services.field_extraction_service import US_ADDRESS, DATE_VALUE, _date_order, _parse_date, _valid_reference
from backend.app.services.line_item_extraction_service import classify_header_cell, number_format, read_number, resolve

AMOUNTS = ("subtotal_ht", "vat_amount", "total_ttc")
PARTIES = ("supplier", "customer")
FIELDS = ("invoice_number", "invoice_date", "supplier", "customer", *AMOUNTS)

_NUMBER_WORD = r"(?:num(?:ero|ber)?\b\.?|n\s?(?:[°ºo*]|['\u2019])(?![a-z])\.?|ref(?:erence\b|\.)?|no\b\.?|#)"
# nature du service entre « facture » et son numéro (texte sans accents)
_SERVICE = (r"(?:\s+(?:d['’ ]?\s*|de\s+)?(?:eau|electricite|gaz|telephon(?:e|ique)|internet|mobile|fixe|consommation|"
            r"assainissement|abonnement))?")
_RATE = r"(?:\s*(?:a\s+)?\(?\s*\d{1,2}(?:[.,]\d+)?\s*%\s*\)?)?"


def _label(field, strength, expression):
    return field, strength, re.compile(r"(?<![a-z0-9])(?:" + expression + r")", re.IGNORECASE)


LABELS = [
    # Références et mentions qui ne sont pas des champs : elles délimitent les valeurs et évitent les confusions.
    _label("other", 3, r"(?:" + _NUMBER_WORD + r"|code)\s*(?:de\s+)?(?:client|commande|tva|siret|contrat|devis|bon)\b"),
    _label("other", 3, r"(?:client|customer)\s+(?:no\b\.?|number|id|code|ref(?:erence)?|#|n\s?[°ºo])"),
    _label("other", 3, r"(?:purchase\s+order|p\.?o\.?\s*(?:number|no\b\.?|#)|order\s*(?:no\b\.?|number|#)|"
                       r"commande\s*(?:n\s?[°ºo]|#)|delivery\s+note|bon\s+de\s+(?:commande|livraison))"),
    _label("other", 3, r"tva\s+intracom[a-z]*|(?:vat|tax)\s*(?:id\b|no\b\.?|number|reg(?:istration)?\b|code\b|#)"),
    _label("other", 3, r"(?:siret|siren|iban|bic|swift|rib)\b|(?:tel(?:ephone)?|phone|e-?mail|courriel)\s*:"),
    _label("other", 3, r"total\s+(?:des\s+)?(?:lignes|articles|items|quantites?|pages)\b"),
    _label("other", 3, r"(?:supplier|vendor|seller|fournisseur|vendeur|buyer|client|customer)\s+(?:inv\.?|invoice|ref(?:erence|\.)?|order|code|n\s?[°ºo])\s*(?:no\b\.?|#|number)?(?=\s*:)"),
    _label("other", 3, r"(?:original|against|related|corrected|facture\s+d['’ ]?\s*origine|sur\s+la)\s*(?:tax\s+)?(?:invoice|facture)"
                       r"(?:\s*(?:no\b\.?|number|ref(?:erence\b|\.)?|#|n\s?[°ºo]))?"),
    _label("other", 3, r"refer(?:s|ence)?\.?\s*(?:to\s+)?inv(?:oice\b|\.)?(?:\s*(?:no\b\.?|number|#))?"),
    _label("credit_number", 3, r"(?:credit\s+(?:note|memo)\s*(?:no\b\.?|number|ref(?:erence\b|\.)?|#)|cn\s*(?:no\b\.?|#)|"
                               r"(?:n\s?[°ºo*]\.?|numero)\s*(?:d['’ ]?\s*)?avoir|avoir\s*(?:n\s?[°ºo*]\.?|numero|#))"),
    _label("other_date", 3, r"date\s+(?:d['’ ]?\s*)?(?:echeance|de\s+paiement|de\s+livraison|de\s+commande|limite)\b"
                            r"|echeance\b|(?:due|delivery|ship(?:ping)?|order|payment)\s+date\b|due\s+by\b|valid\s+until\b"),

    _label("invoice_number", 3, r"(?:" + _NUMBER_WORD + r")\s*(?:de\s+(?:la\s+)?)?(?:facture|invoice)\b"),
    _label("invoice_number", 3, r"(?:facture|invoice)" + _SERVICE + r"\s*(?:" + _NUMBER_WORD + r"|id\b)"),
    _label("invoice_number", 3, r"inv\.?\s*(?:no\b\.?|#|number\b)"),
    _label("invoice_number", 2, r"(?:facture|invoice)\s*(?=:)"),

    _label("invoice_date", 3, r"date\s+(?:de\s+(?:la\s+)?)?(?:facture|facturation)\b|date\s+d['’ ]?\s*emission\b"
                              r"|emise?\s+le\b|(?:invoice|issue|billing)\s+date\b|date\s+of\s+(?:issue|invoice)\b"),
    _label("invoice_date", 1, r"date\b"),

    _label("supplier", 3, r"(?:fournisseur|emetteur|vendeur|supplier|vendor|seller|sold\s+by|bill\s+from)\b"),
    _label("supplier", 1, r"from\s*(?=:)"),
    _label("customer", 3, r"(?:nom\s+du\s+client|client|facturee?\s+a|adressee?\s+a|destinataire|acheteur|"
                          r"customer(?:\s+name)?|bill(?:ed)?\s+to|sold\s+to|invoice\s+to|buyer)(?![a-z])"),

    # « Sous total TTC » : ni un hors taxes, ni le total à payer (impayés et timbres s'ajoutent ensuite)
    _label("other", 3, r"sous[ -]?total\s+t\.?t\.?c\.?(?![a-z])"),
    _label("subtotal_ht", 3, r"(?:total|montant)\s+h\.?\s?t\.?(?![a-z])|(?:sous|sub)[ -]?total(?!\s+t\.?t\.?c)(?:\s+h\.?t\.?)?(?![a-z])"
                             r"|total\s+hors\s+taxes?\b|(?:net|base)\s+h\.?t\.?(?![a-z])"
                             r"|(?:total|amount)\s+(?:excl(?:uding|usive|\.)?(?:\s+(?:of\s+)?(?:vat|tax))?|"
                             r"before\s+(?:vat|tax))(?![a-z])"),
    _label("vat_amount", 3, r"(?:total|montant)\s+(?:de\s+(?:la\s+)?)?t\.?v\.?a\.?(?![a-z])" + _RATE +
                            r"|total\s+(?:vat|tax)\b" + _RATE),
    _label("vat_amount", 2, r"(?:t\.?v\.?a\.?(?![a-z])|sales\s+tax\b|vat\b|gst\b|tax\b(?!\s+invoice))" + _RATE),
    _label("total_ttc", 3, r"(?:total|montant)\s+t\.?t\.?c\.?(?![a-z])|grand\s+total\b|invoice\s+total\b"
                           r"|total\s+incl(?:uding|\.)?\s*(?:vat|tax)\b"),
    # « À payer » : c'est le TTC, sauf si un acompte, un paiement ou une retenue en a été déduit.
    _label("payable", 3, r"net\s+a\s+payer\b|total\s+a\s+payer\b|(?:net\s+)?(?:amount|balance)\s+(?:due|payable)\b"
                         r"|(?:invoice\s+)?total\s+(?:amount\s+)?(?:due|payable)\b"),
    _label("total_ttc", 1, r"montant\s+total\b|total(?:\s+amount)?\b"),

    # Allemand.
    _label("other", 3, r"(?:kunden|bestell|liefer(?:schein)?|steuer|auftrags)[- ]?(?:nummer|nr)\b\.?|ust[- ]?id(?:[- ]?nr)?\.?"),
    _label("other_date", 3, r"(?:fallig(?:keits)?(?:datum)?|zahlbar\s+bis|lieferdatum|leistungsdatum)\b"),
    _label("invoice_number", 3, r"rechnungs?\s*-?\s*(?:nr\b\.?|nummer\b|#)"),
    _label("invoice_date", 3, r"(?:rechnungs|ausstellungs)datum\b"),
    _label("invoice_date", 1, r"datum\b"),
    _label("supplier", 3, r"(?:lieferant|verkaufer|rechnungssteller)\b"),
    _label("customer", 3, r"(?:kunde|rechnungsempfanger|rechnung\s+an)(?![a-z])"),
    _label("subtotal_ht", 3, r"nettobetrag|zwischensumme|(?:summe|gesamt)\s*netto"),
    _label("vat_amount", 2, r"(?:gesamt\s+)?(?:mwst|mehrwertsteuer|umsatzsteuer|ust)\b\.?(?![- ]?id)" + _RATE),
    _label("total_ttc", 3, r"gesamtbetrag|bruttobetrag|rechnungsbetrag|(?:summe|gesamt)\s*brutto"),
    _label("payable", 3, r"zahlbetrag|zu\s+zahlen(?:der\s+betrag)?"),
    _label("discount", 3, r"(?:rabatt|skonto)\b" + _RATE),
    _label("fees", 3, r"versandkosten"),
    _label("deposit", 3, r"anzahlung"),
    # Espagnol.
    _label("other", 3, r"(?:n\s?[°ºo]\.?|numero|codigo)\s*(?:de\s+)?(?:cliente|pedido|albaran)\b|(?:nif|cif)\b"),
    _label("other_date", 3, r"(?:fecha\s+de\s+)?(?:vencimiento|entrega|pedido)\b"),
    _label("invoice_number", 3, r"(?:numero|num\.|n\s?[°ºo]\.?)\s*(?:de\s+)?factura\b|factura\s*(?:n\s?[°ºo]\.?|numero\b|num\.|#)"),
    _label("invoice_date", 3, r"fecha\s+(?:de\s+)?(?:la\s+)?(?:factura|emision|expedicion)\b"),
    _label("invoice_date", 1, r"fecha\b"),
    _label("supplier", 3, r"(?:proveedor|emisor|vendedor)\b"),
    _label("customer", 3, r"(?:cliente|facturar\s+a|comprador)(?![a-z])"),
    _label("subtotal_ht", 3, r"base\s+imponible"),
    _label("vat_amount", 3, r"(?:total|cuota)\s+(?:de\s+)?iva\b" + _RATE),
    _label("vat_amount", 2, r"iva\b" + _RATE),
    _label("total_ttc", 3, r"total\s+factura|importe\s+total"),
    _label("payable", 3, r"(?:total|importe)\s+a\s+pagar"),
    _label("discount", 3, r"descuento\b" + _RATE),
    _label("fees", 3, r"gastos\s+de\s+envio"),
    _label("deposit", 3, r"anticipo\b"),

    # Libellés arabes, sous leur forme pliée (sans hamza) : voir fold().
    _label("invoice_number", 3, r"رقم\s+الفاتورة|فاتورة\s+رقم"),
    _label("invoice_date", 3, r"تاريخ\s+(?:الفاتورة|الاصدار)"),
    _label("invoice_date", 1, r"التاريخ"),
    _label("other_date", 3, r"(?:اخر\s+اجل|تاريخ\s+الاستحقاق)"),
    _label("subtotal_ht", 3, r"(?:المبلغ|المجموع)\s+(?:دون|بدون|خارج)\s+(?:الرسوم|الضريبة)"),
    _label("vat_amount", 3, r"(?:مبلغ\s+)?الضريبة\s+على\s+القيمة\s+المضافة"),
    _label("total_ttc", 3, r"(?:المبلغ\s+الاجمالي|المجموع\s+مع\s+الرسوم|المجموع\s+الكلي)"),
    _label("payable", 3, r"(?:الواجب\s+اداوه|الصافي\s+للاداء|المبلغ\s+الواجب\s+اداوه)"),
    _label("supplier", 3, r"(?:المورد|البائع)"),
    _label("customer", 3, r"(?:الزبون|العميل)"),

    _label("other", 3, r"(?:montant\s+(?:des\s+)?)?impayes?\b(?:\s+t\.?t\.?c\.?)?|arrieres?\b"),
    # Taxes distinctes de la TVA (droits de timbre, taxes locales) : jamais confondues avec elle.
    _label("other_taxes", 2, r"(?:autres\s+taxes?|droits?\s+de\s+timbres?|taxes?(?=\s*[:\d]|\s{2,}|$))"),

    _label("discount", 3, r"(?:remise|escompte|rabais|discount)\b" + _RATE),
    _label("fees", 3, r"(?:frais(?:\s+de\s+(?:port|livraison|transport))?|port\b|shipping|freight|"
                      r"delivery\s+(?:fee|charge))(?![a-z])"),
    _label("deposit", 3, r"(?:acompte|deposit|amount\s+paid|deja\s+paye|(?:less\s*:?\s*)?withholding(?:\s+tax)?|"
                         r"retenue(?:\s+a\s+la\s+source|\s+de\s+garantie)?)(?![a-z])"),
]
# Libellés courants ou ambigus : ils ne valent qu'en début de colonne ou suivis de « : ».
MONEY_FIELDS = (*AMOUNTS, "payable", "discount", "fees", "deposit", "other_taxes")
NEEDS_POSITION = {("invoice_date", 1), ("total_ttc", 1), ("vat_amount", 2), ("supplier", 3), ("supplier", 1),
                  ("customer", 3), ("discount", 3), ("fees", 3), ("deposit", 3), ("other_taxes", 2)}
CREDIT_NOTE = re.compile(r"^(?:avoir\b(?!\s+(?:de|le|la|a)\b)|facture\s+d['’ ]?\s*avoir\b|note\s+de\s+credit\b|"
                         r"credit\s+(?:note|memo)\b|nota\s+de\s+credito\b|factura\s+rectificativa\b|gutschrift\b)", re.IGNORECASE)
EXEMPTION = re.compile(r"exonere|exoneration|tva\s+non\s+applicable|autoliquidation|reverse\s+charge|vat\s+exempt|"
                       r"tax\s+exempt|zero[- ]rated", re.IGNORECASE)
CURRENCY_MARK = re.compile(money.MARK.pattern + r"|(?<![A-Za-z])[Rr](?=\s?\d)")

# Qualificatif entre un libellé et son séparateur (« Fournisseur agréé : », « TVA collectée (20 %) ») : il appartient au
# libellé, pas à la valeur. Les mots qui changent le sens du libellé (échéance, livraison, commande…) n'en sont pas.
QUALIFIER = re.compile(r"(?:\s+(?!(?:echeance|limite|livraison|commande|paiement|reglement|validite|expedition|valeur|due|"
                       r"delivery|ship|shipping|order|payment|expiry|valid)\b)[a-z']{2,15}){1,2}(?=\s*[:(\u2014\u2013]|\s+-\s)")
QUALIFIABLE = {"supplier", "customer", "invoice_date", "subtotal_ht", "vat_amount", "total_ttc"}
# « N° F-0001 » seul dans sa colonne, sous un titre « Facture » : numéro de facture de dernier recours.
BARE_NUMBER = re.compile(r"n\s?[°ºo*]\.?\s*:?\s*((?=[a-z0-9/_.-]*\d)[a-z0-9][a-z0-9/_.-]{2,})", re.IGNORECASE)
TITLE = re.compile(r"(?:facture|invoice|note\s+de\s+facturation|rechnung|factura)\b", re.IGNORECASE)


# Chiffres arabes-indiens (et persans), séparateurs arabes : un caractère pour un caractère, positions conservées.
# Le séparateur décimal arabe (U+066B) est conservé : lui seul est sans ambiguïté (voir money.read_number).
ARABIC_DIGITS = {**money.DIGITS, 0x066C: " "}
_ARABIC_LETTER = re.compile(r"[\u0621-\u064a]")
_LATIN_LETTER = re.compile(r"[A-Za-z\u00c0-\u024f]")


def is_right_to_left(tokens):
    text = "".join(token["text"] for token in tokens)
    return len(_ARABIC_LETTER.findall(text)) > len(_LATIN_LETTER.findall(text))


def fold(text):
    """Accents retirés sans changer la longueur : les positions restent valables sur le texte d'origine."""
    return "".join(unicodedata.normalize("NFD", char)[0] for char in text)


class Line:
    def __init__(self, page, index, tokens):
        self.page, self.index, self.tokens = page, index, tokens
        unit = median(t["box"][3] - t["box"][1] for t in tokens)
        self.height = max(unit, 1.0)
        rtl = is_right_to_left(tokens)   # ligne arabe : lue de droite à gauche, le libellé précède la valeur
        if rtl:
            tokens = self.tokens = sorted(tokens, key=lambda item: -item["box"][2])
        text, spans, previous = "", [], None
        for item in tokens:
            if previous is not None:
                gap = previous["box"][0] - item["box"][2] if rtl else item["box"][0] - previous["box"][2]
                text += "  " if gap > 0.8 * self.height else " "
            word = item["text"].translate(ARABIC_DIGITS)
            spans.append((len(text), len(text) + len(word), item))
            text += word
            previous = item
        self.text, self.folded, self.spans = text, fold(text), spans
        self.top = min(t["box"][1] for t in tokens)
        self.bottom = max(t["box"][3] for t in tokens)

    def support(self, start, end):
        return [item for a, b, item in self.spans if a < end and b > start]

    def segments(self, start=0, end=None):
        """Groupes séparés par un saut de colonne : (début, fin, texte)."""
        end = len(self.text) if end is None else end
        found, cursor = [], start
        for part in re.split(r"( {2,})", self.text[start:end]):
            if part.strip():
                lead = len(part) - len(part.lstrip())
                found.append((cursor + lead, cursor + len(part.rstrip()), part.strip()))
            cursor += len(part)
        return found


def box_of(tokens):
    if not tokens:
        return None
    return [min(t["box"][0] for t in tokens), min(t["box"][1] for t in tokens),
            max(t["box"][2] for t in tokens), max(t["box"][3] for t in tokens)]


def confidence_of(tokens):
    scores = [t["conf"] for t in tokens if t["conf"] is not None]
    return min(scores) if scores else None


def is_column_header(line):
    """Ligne de titres d'un tableau : ses « Total HT » désignent des colonnes, pas des totaux."""
    kinds = [kind for kind, _, _ in (classify_header_cell(text) for _, _, text in line.segments()) if kind]
    distinct = set(kinds)
    return (len(distinct) >= 2 and "description" in distinct) or (
        len(distinct) >= 3 and bool(distinct & {"quantity", "unit_price"}))


def find_labels(line):
    matches = [(match.start(), match.end(), field, strength)
               for field, strength, pattern in LABELS for match in pattern.finditer(line.folded)]
    matches.sort(key=lambda item: (item[0], -(item[1] - item[0])))
    kept, end = [], 0
    for start, stop, field, strength in matches:
        if start < end:
            continue
        if (field in PARTIES and kept and kept[-1][2] in PARTIES
                and ":" in line.text[kept[-1][1]:start] and not line.text[kept[-1][1]:start].strip(" \t:-\u2013\u2014")):
            continue  # « Destinataire : Client Exemple » : le mot fait partie du nom, ce n'est pas un second libellé
        if field in QUALIFIABLE:
            extra = QUALIFIER.match(line.folded, stop)
            if extra and line.text[stop:extra.end()].islower():
                stop = extra.end()
        if (field, strength) in NEEDS_POSITION:
            before = line.text[:start]
            at_start = not before.strip(" |•-*") or before.endswith("  ")
            chained = field in PARTIES and any(item[2] in PARTIES for item in kept)
            colon = line.text[stop:].lstrip().startswith(":")
            if not (at_start or colon or chained):
                continue
        kept.append((start, stop, field, strength))
        end = stop
    return kept


# --- Lecture des valeurs ----------------------------------------------------------------------------------

def parse_money(text, number_style="unknown", currency=None):
    """Montant unique d'un segment (devise et taux retirés), ou None si autre chose s'y trouve."""
    rest = re.sub(r"\(\s*\d{1,2}(?:[.,]\d+)?\s*%\s*\)|\d{1,2}(?:[.,]\d+)?\s*%", " ", text)
    rest = fold(CURRENCY_MARK.sub(" ", rest)).strip(" \t:=|;")
    rest = " ".join(rest.split())
    negative = rest.startswith("(") and rest.endswith(")")
    if negative:
        rest = "-" + rest[1:-1].strip()
    rest = re.sub(r"^([+-])\s+", r"\1", rest).rstrip(".")
    if not rest or len(re.sub(r"\D", "", rest)) > 18:
        return None
    reading = read_number(rest)
    if not reading.valid:
        return None
    resolve(reading, number_style)
    if reading.value is None or money.significant_decimals(reading.value) > money.minor_units(currency):
        return None
    return money.amount_text(reading.value, currency)


def document_number_style(lines):
    readings = []
    for line in lines:
        for _, _, text in line.segments():
            cleaned = fold(CURRENCY_MARK.sub(" ", text)).strip(" :=|;%()")
            if re.fullmatch(r"-?\d[\d .,'’\u066b]*\d", cleaned):
                readings.append(read_number(cleaned))
    return number_format(readings)


def _reference(text):
    text = text.strip(" \t:#=|;,.")
    dated = re.match(r"^(\S+)\s+(?:du|en date du|dated|of|-)\s+.*\d{4}\b", text, re.IGNORECASE)
    if dated:
        text = dated.group(1)
    text = re.sub(r"(?<=[-/_])\s+|\s+(?=[-/_])", "", text)  # « FAC-2026- 001 » : espace ajouté par l'OCR
    if len(text) >= 2 and _valid_reference(text) and not re.fullmatch(r"\d+[.,]\d{2}", text):
        return text
    return None


def _date(text, order):
    text = text.strip(" \t:=|;,.")
    match = re.match(DATE_VALUE, text)
    if not match or re.search(DATE_VALUE, text[match.end():]) or re.match(r"[\w/]", text[match.end():]):
        return None
    return _parse_date(match.group(0), order)


def _party(text):
    text = text.strip(" \t:=|;,-–—")
    # « Cher(e)s Client(e)s » : une écriture inclusive n'est pas un nom ; une raison sociale ne commence pas par une ponctuation
    if (len(text) > 120 or sum(c.isalpha() for c in text) < 2 or text[:1].isdigit() or text[:1] in "()/.\\*+"
            or re.search(r"[:@]|#|\b(?:siret|iban|tel|phone|adresse|address|date|facture|invoice|inv|number)\b|\bno\.?$",
                         fold(text), re.I)):
        return None
    words = text.split()
    if words[0].isalpha() and words[0].islower() and (len(words) == 1 or words[1][:1].isupper()):
        return None  # qualificatif resté collé (« agréé Comptoir… ») ou seul : pas une raison sociale sûre
    return text


def _parse(field, text, order, style, currency=None):
    if field in ("invoice_number", "credit_number"):
        return _reference(text)
    if field == "invoice_date":
        return _date(text, order)
    if field in PARTIES:
        return _party(text)
    return parse_money(text, style, currency)


def _plausible(field, text):
    """Le texte ressemble-t-il à une valeur (illisible) de ce champ ? Un mot isolé comme « Total » n'en est pas une."""
    if field in PARTIES:
        return any(c.isalpha() for c in text)
    return any(c.isdigit() for c in text)


def _inline(line, field, label, next_start, currency=None):
    start, stop = label[0], label[1]
    segments = line.segments(stop, next_start)
    segments = [(a, b, t) for a, b, t in segments if t.strip(" :=|#.-–—")]
    if not segments:
        return None
    label_right = box_of(line.support(start, stop))[2]
    if field in MONEY_FIELDS:
        # un libellé arabe (ou tout texte sans chiffre) collé après le montant n'en fait pas partie
        numeric = [s for s in segments if any(c.isdigit() for c in s[2])]
        if numeric:
            segments = [s for s in segments if numeric[0][0] <= s[0] <= numeric[-1][0]]
            # « 116,30  *JJ+al3 » : le montant suivi d'un débris. Un SECOND montant sur la ligne reste une ambiguïté.
            if len(segments) > 1 and parse_money(" ".join(s[2] for s in segments), currency=currency) is None \
                    and parse_money(numeric[0][2].strip("*"), currency=currency) is not None \
                    and not any(re.search(r"\d[.,]\d{2}(?!\d)", s[2]) for s in segments[1:]):
                segments = [(numeric[0][0], numeric[0][1], numeric[0][2].strip("*"))]
        return segments[0][0], segments[-1][1], " ".join(t for _, _, t in segments)
    a, b, text = segments[0]
    if box_of(line.support(a, b))[0] - label_right > 25 * line.height:
        return None
    return a, b, text


def _below(lines, position, label):
    line = lines[position]
    head = box_of(line.support(label[0], label[1]))
    for candidate in lines[position + 1:position + 3]:
        if candidate.page != line.page or candidate.top - line.bottom > 2.2 * line.height:
            break
        labels = find_labels(candidate)
        aligned = []
        for a, b, text in candidate.segments():
            box = box_of(candidate.support(a, b))
            overlap = min(box[2], head[2]) - max(box[0], head[0])
            if overlap > 0 or abs(box[0] - head[0]) <= 1.5 * line.height:
                aligned.append((a, b, text))
        if not aligned:
            continue
        if len(aligned) != 1 or any(x[0] < aligned[0][1] and x[1] > aligned[0][0] for x in labels):
            return None
        return candidate, aligned[0]
    return None


def observe(pages):
    """Toutes les associations libellé/valeur lues, champ par champ, plus les signaux de document."""
    lines = []
    for page in pages:
        for tokens in page["lines"]:
            if tokens:
                lines.append(Line(page["number"], len(lines), tokens))
    text = "\n".join(line.text for line in lines)
    order, style = _date_order(text), document_number_style(lines)
    currency = money.document_currency(text, us_address=bool(US_ADDRESS.search(text)))
    observations, rates = [], set()
    headers = {line.index for line in lines if is_column_header(line)}
    credit_note = any(CREDIT_NOTE.match(fold(segment)) and len(segment) <= 40
                      for line in lines[:15] for _, _, segment in line.segments())

    for position, line in enumerate(lines):
        if line.index in headers:
            continue
        labels = find_labels(line)
        for number, label in enumerate(labels):
            start, stop, field, strength = label
            if field in ("other", "other_date"):
                if field == "other":
                    next_start = labels[number + 1][0] if number + 1 < len(labels) else len(line.text)
                    segments = line.segments(stop, next_start)
                    if segments and (value := _reference(segments[0][2])):
                        observations.append({"field": "other_reference", "strength": strength, "value": value})
                continue
            next_start = labels[number + 1][0] if number + 1 < len(labels) else len(line.text)
            rate = re.search(r"(\d{1,2}(?:[.,]\d+)?)\s*%", line.text[start:next_start])
            if field == "subtotal_ht" and rate and fold(line.text[start:stop]).lstrip().lower().startswith("base"):
                continue  # « Base HT 20 % » est la base d'un taux, pas le total HT du document
            if field == "vat_amount" and rate:
                rates.add(Decimal(rate.group(1).replace(",", ".")))
            found = _inline(line, field, label, next_start, currency)
            where, value_line, value_span = "inline", line, None
            value = None
            if found:
                value_span = (found[0], found[1])
                raw = found[2]
                value = _parse(field, raw, order, style, currency)
                if value is None and field not in MONEY_FIELDS:
                    value = _parse(field, raw.split("  ")[0], order, style)
            else:
                raw = ""
                below = _below(lines, position, label)
                if below:
                    value_line, (a, b, raw) = below
                    value_span, where = (a, b), "below"
                    value = _parse(field, raw, order, style, currency)
                    if value is None:
                        continue  # ce qui se trouve dessous n'est pas une valeur de ce champ
            if value is None and not _plausible(field, raw):
                continue
            support_label = line.support(start, stop)
            support_value = value_line.support(*value_span) if value_span else []
            observations.append({
                "field": field, "strength": strength, "value": value, "page": line.page,
                "label": line.text[start:stop].strip(), "raw": raw[:160], "where": where,
                "rate": rate.group(1).replace(",", ".") if rate else None,
                "label_box": box_of(support_label), "value_box": box_of(support_value),
                "confidence": confidence_of([*support_label, *support_value]),
                "value_confidence": confidence_of(support_value),
            })
    titled = any(TITLE.match(fold(segment)) and len(segment) <= 40
                 for line in lines[:8] for _, _, segment in line.segments())
    if titled and not credit_note and not any(item["field"] == "invoice_number" for item in observations):
        for line in lines[:25]:
            for start, end, segment in line.segments():
                found = BARE_NUMBER.fullmatch(fold(segment))
                value = _reference(segment[found.start(1):]) if found else None
                if value:
                    support = line.support(start, end)
                    observations.append({
                        "field": "invoice_number", "strength": 1, "value": value, "page": line.page,
                        "label": segment[:found.start(1)].strip(), "raw": value, "where": "inline", "rate": None,
                        "label_box": box_of(support[:1]), "value_box": box_of(support),
                        "confidence": confidence_of(support), "value_confidence": confidence_of(support)})
    return {"observations": observations, "rates": sorted(rates), "credit_note": credit_note,
            "exempt": bool(EXEMPTION.search(fold(text))), "number_style": style, "date_order": order,
            "currency": currency,
            "text": text, "lines": lines}


def select(observations, field):
    """(statut, valeur, preuve) : found, conflict, unreadable ou absent."""
    deducted = any(item["field"] == "deposit" for item in observations)
    wanted = {field, "payable"} if field == "total_ttc" and not deducted else {field}
    candidates = [item for item in observations if item["field"] in wanted]
    if not candidates:
        return "absent", None, []
    top = max(item["strength"] for item in candidates)
    candidates = [item for item in candidates if item["strength"] == top]
    values = {item["value"].casefold() if field in PARTIES and item["value"] else item["value"]
              for item in candidates}
    if len(values) > 1:
        return "conflict", None, candidates
    if None in values:
        return "unreadable", None, candidates
    return "found", candidates[0]["value"], candidates
