"""Extraction prudente de champs : aucune valeur n'est déduite des métadonnées."""

import re
from datetime import datetime
from decimal import Decimal

from backend.app.core import money


# Marque de devise, avant ou après un montant : référentiel unique (backend/app/core/money.py).
CURRENCY = r"(?:" + money.MARK.pattern + r")"
_LOOSE_NUMBER = r"[+-]?[0-9OoIl][0-9A-Za-z \t.,'’\u066b\u066c]*?"
_PRINTED_NUMBER = r"[+-]?\d(?:[\d.,'’\u066b\u066c \t]*\d)?"
MONEY = re.compile(r"(?<![\w.,])(" + _LOOSE_NUMBER + r")[ \t]*" + CURRENCY)
# Montant et sa marque : « USD 1,234.00 », « 1 234,00 CHF », « EUR 12,00 EUR ».
MARKED_AMOUNT = re.compile(
    r"(?<![\w.,])(?:" + CURRENCY + r"[ \t]*(" + _PRINTED_NUMBER + r")(?:[ \t]*" + CURRENCY + r")?"
    r"|(" + _LOOSE_NUMBER + r")[ \t]*" + CURRENCY + r")"
)
FIELD_NAMES = (
    "invoice_number", "invoice_date", "supplier", "customer",
    "subtotal_ht", "vat_amount", "total_ttc", "currency",
)
AMOUNT_FIELDS = ("subtotal_ht", "vat_amount", "total_ttc")
# Écarte un identifiant fiscal français seulement s'il est explicitement libellé.
VAT_REGISTRATION = re.compile(
    r"""(?<!\w)(?:n[°ºo."'’]\.?|num[ée]ro)[ \t]+(?:de[ \t]+)?tva[ \t]*:"""
    r"[ \t]*fr[a-z0-9]{2}[0-9]{9}(?![\w-])",
    re.IGNORECASE,
)
LABELS = re.compile(
    r"(?<!\w)(?:"
    r"(?P<subtotal_ht>(?:(?:sous|sub)[ -]?total(?![ \t]+T\.?T\.?C)(?:[ \t]+H\.?T\.?)?|"
    r"(?:total|montant)[ \t]+H\.?T\.?"
    # Allemand, espagnol.
    r"|nettobetrag|zwischensumme|(?:summe|gesamt)[ \t]*netto|base[ \t]+imponible"
    r"|(?:total|amount)[ \t]+(?:exclusive|excl(?:uding)?\.?(?:[ \t]+(?:vat|tax))?|before[ \t]+(?:vat|tax))))"
    r"|(?P<vat_amount>(?:(?:total[ \t]+|cuota[ \t]+(?:de[ \t]+)?)?IVA|(?:gesamt[ \t]+)?(?:MwSt|Mehrwertsteuer|Umsatzsteuer|USt)\.?(?![ \t]*-?[ \t]*id))"
    r"(?:[ \t]*\(?[ \t]*\d+(?:[.,]\d+)?[ \t]*%[ \t]*\)?)?"
    r"|(?:(?:montant|total)[ \t]+(?:de[ \t]+la[ \t]+)?)?"
    r"T\.?V\.?A\.?(?:[ \t]*(?:\([ \t]*\d+(?:[.,]\d+)?[ \t]*%[ \t]*\)|"
    r"\d+(?:[.,]\d+)?[ \t]*%))?"
    # Libellés anglo-saxons (P1.12) : « Sales Tax (7.5%) », « PA Sales Tax », « VAT », « GST ».
    r"|(?:(?-i:[A-Z]{2})[ \t]+)?(?:sales[ \t]+)?(?:tax|vat|gst)"
    r"(?![ \t]*(?:id\b|no\b|number|reg|code|identification|#))"
    r"(?:[ \t]*\([ \t]*\d+(?:[.,]\d+)?[ \t]*%[ \t]*\)|[ \t]+\d+(?:[.,]\d+)?[ \t]*%)?)"
    r"|(?P<total_ttc>(?:gesamtbetrag|bruttobetrag|rechnungsbetrag|zahlbetrag|zu[ \t]+zahlen|importe[ \t]+total"
    r"|total[ \t]+(?:factura|a[ \t]+pagar)|total(?:[ \t]+T\.?T\.?C\.?)?|"
    r"montant[ \t]+T\.?T\.?C\.?|net[ \t]+[àa][ \t]+payer"
    r"|(?:grand|invoice)[ \t]+total|total[ \t]+(?:amount[ \t]+)?(?:due|payable)|(?:amount|balance)[ \t]+due))"
    r")(?!\w)",
    re.IGNORECASE,
)
_MONTH_WORD = r"[^\W\d_]{3,12}"
DATE_VALUE = (r"(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/.-]\d{1,2}[/.-]\d{4}"
              r"|" + _MONTH_WORD + r"\.?[ \t]+\d{1,2}(?:st|nd|rd|th)?,?[ \t]+\d{4}"
              r"|\d{1,2}(?:st|nd|rd|th|er|\.)?[ \t]+(?:de[ \t]+)?" + _MONTH_WORD + r"\.?,?[ \t]+(?:del?[ \t]+)?\d{4})")
DATE_LABEL = re.compile(
    r"(?<!due[ \t])(?<!payment[ \t])\b(?:date[ \t]+(?:de[ \t]+(?:facture|facturation)|d['’]?[ée]mission|facture)"
    r"|invoice[ \t]+date|date|rechnungsdatum|ausstellungsdatum|datum"
    r"|fecha(?:[ \t]+(?:de[ \t]+)?(?:la[ \t]+)?(?:factura|emisi[óo]n|expedici[óo]n))?)"
    r"[ \t]*:?[ \t]*(?:\n[ \t]*)?(" + DATE_VALUE + r")(?![\w/.-])",
    re.IGNORECASE,
)
# Nature du service entre « facture » et son numéro (eau, électricité, télécommunications)
SERVICE = (r"(?:[ \t]+(?:d['’][ \t]*|de[ \t]+)?(?:eau|[ée]lectricit[ée]|gaz|t[ée]l[ée]phon(?:e|ique)|internet|mobile|fixe|"
           r"consommation|assainissement|abonnement))?")
INVOICE_LABEL = re.compile(
    r"^(?:facture" + SERVICE + r"[ \t]*(?:n[°ºo]\.?|num[ée]ro\b|#|:)"
    r"|num[ée]ro[ \t]+(?:de[ \t]+)?facture\b"
    r"|n\s*['\u2019]\s*facture\b"
    r"|rechnungs?[ \t]*-?[ \t]*(?:nr\b\.?|nummer\b|#|:)"
    r"|(?:n[úu]mero[ \t]+(?:de[ \t]+)?factura\b|factura[ \t]*(?:n[°ºo]\.?|n[úu]m(?:ero\b|\.)|#|:))"
    r"|invoice[ \t]*(?:no\b\.?|number\b|#|:))[ \t]*:?[ \t]*",
    re.IGNORECASE,
)
REFERENCE_VALUE = re.compile(r"[A-Z0-9](?:[A-Z0-9/_.-]{0,62}[A-Z0-9])?", re.IGNORECASE | re.ASCII)
OTHER_REFERENCE = re.compile(
    r"(?<!\S)(?:purchase order|p\.?o\.?|commande|bon de (?:commande|livraison)|delivery note|"
    r"(?:n[°ºo]\.?[ \t]+)?tva|vat|siret|siren|customer|client|iban|bic|tel(?:ephone)?|phone|"
    r"kundennummer|kunden-nr\.?|bestellnummer|ust-?idnr\.?|steuernummer|nif|cif|albar[áa]n|pedido)"
    r"(?:[ \t]+(?:n[°ºo]\.?|number|id|ref(?:erence)?))?[ \t]*(?:#|:)[ \t]*",
    re.IGNORECASE,
)
PARTY_LABEL = re.compile(
    r"(?im)^[ \t]*(?P<role>fournisseur|[ée]metteur|supplier|vendeur|"
    r"client|customer|factur[ée][ \t]+[àa]|"
    r"lieferant|verk[äa]ufer|rechnungssteller|proveedor|emisor|vendedor|"
    r"kunde|rechnungsempf[äa]nger|rechnung[ \t]+an|cliente|facturar[ \t]+a|comprador)"
    r"(?:[ \t]*:[ \t]*(?:\n[ \t]*)?|[ \t]*\n[ \t]*)(?P<value>[^\n]*)"
)


def parse_amount(value: str, currency: str | None = None, style: str = "unknown") -> Decimal | None:
    """Formats explicites uniquement ; « 0oo » et « 1,234 » restent ambigus sans convention prouvée."""
    return money.read_amount(value or "", currency, style)[0]


def _unique(candidates: list, field: str, warnings: list[str]):
    """Une contradiction ou une lecture invalide ne doit pas être masquée."""
    if not candidates:
        return None
    values = set(candidates)
    if None in values or len(values) != 1:
        warnings.append(f"Champ ambigu ou invalide : {field}.")
        return None
    return candidates[0]


CURRENCY_PREFIX = re.compile(r"^(?:" + CURRENCY + r"|R(?=[ \t]?\d))[ \t]*")


def _bare_amount(line: str, currency, style) -> Decimal | None:
    """Ligne sans marque reconnue en fin : « R 500 » ou nombre seul."""
    return parse_amount(CURRENCY_PREFIX.sub("", line.strip(), count=1), currency, style)


def _amount_values(segment: str, count: int, currency=None, style="unknown") -> list[Decimal | None]:
    lines = segment.strip(" \t:\r\n=").splitlines()
    values = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        matches = list(MARKED_AMOUNT.finditer(line))
        if matches:
            # Aucun nombre partiel : « 2 4S0 EUR » reste une erreur OCR.
            cursor = 0
            for match in matches:
                if line[cursor:match.start()].strip(" \t;:"):
                    return [None] * count
                values.append(parse_amount(match.group(1) or match.group(2), currency, style))
                cursor = match.end()
            if line[cursor:].strip(" \t;"):
                return [None] * count
        else:
            values.append(_bare_amount(line, currency, style))
        if len(values) >= count:
            break
    return values if len(values) == count else [None] * count


def _extract_amounts(text: str, warnings: list[str], currency=None) -> dict:
    text = VAT_REGISTRATION.sub(" ", text)
    style = money.document_number_style(text)
    candidates = {field: [] for field in AMOUNT_FIELDS}
    labels = list(LABELS.finditer(text))
    pending = []
    for index, label in enumerate(labels):
        end = labels[index + 1].start() if index + 1 < len(labels) else len(text)
        segment = text[label.end():end]
        pending.append(label.lastgroup)
        if not segment.strip(" \t:\r\n="):
            # Deux libellés sur des lignes différentes ne prouvent pas une
            # correspondance en colonnes : ne pas voler le montant suivant.
            if "\n" in segment or index == len(labels) - 1:
                for field in pending:
                    candidates[field].append(None)
                pending = []
            continue
        values = _amount_values(segment, len(pending), currency, style)
        for field, value in zip(pending, values):
            candidates[field].append(value)
        pending = []
    for field in pending:
        candidates[field].append(None)
    return {
        field: _unique(values, field, warnings)
        for field, values in candidates.items()
    }


US_STATES = ("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI "
             "SC SD TN TX UT VT VA WA WV WI WY").split()
US_ADDRESS = re.compile(r"(?<![A-Za-z])(?:" + "|".join(US_STATES) + r")[ \t]+\d{5}(?:-\d{4})?(?!\d)")
# Indices d'une convention jour/mois (français, allemand, espagnol).
FRENCH_CLUES = re.compile(r"€|\bEUR\b|\bMAD\b|\bTVA\b|\bTTC\b|\bfactur[ée]|\bMwSt\b|\brechnung|\bIVA\b", re.IGNORECASE)
MONTH_NAMES = (  # français, anglais, allemand, espagnol, arabe (usages oriental et maghrébin)
    "january jan janvier janv januar enero ene يناير",
    "february feb fevrier février fevr févr februar febrero فبراير",
    "march mar mars märz marz marzo مارس",
    "april apr avril avr abril abr أبريل ابريل إبريل",
    "may mai mayo مايو ماي",
    "june jun juin juni junio يونيو",
    "july jul juillet juil juli julio يوليو يوليوز",
    "august aug aout août agosto ago أغسطس اغسطس غشت",
    "september sept sep septembre septiembre سبتمبر شتنبر",
    "october oct octobre oktober okt octubre أكتوبر اكتوبر",
    "november nov novembre noviembre نوفمبر نونبر",
    "december dec decembre décembre dezember dez diciembre dic ديسمبر دجنبر")
MONTH_NUMBERS = {name: number for number, names in enumerate(MONTH_NAMES, 1) for name in names.split()}


def _date_order(text: str) -> str:
    """Convention des dates numériques : « mdy » seulement avec une preuve américaine (adresse US, USD) sans indice
    français ; sinon « dmy », l'ancien défaut. Le garde-fou P1.5 retient de toute façon une date ambiguë sans preuve."""
    american = bool(US_ADDRESS.search(text)) or bool(re.search(r"\bUSD\b", text))
    french = bool(FRENCH_CLUES.search(text))
    return "mdy" if american and not french else "dmy"


def _parse_date(value: str, order: str = "dmy") -> str | None:
    value = " ".join(value.split())
    named = (re.fullmatch(r"([^\W\d_]{3,12})\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})", value)
             or re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th|er|\.)? (?:de )?([^\W\d_]{3,12})\.?,? (?:del? )?(\d{4})", value))
    if named:
        a, b, year = named.groups()
        month_name, day = (a, b) if a.isalpha() else (b, a)
        month = MONTH_NUMBERS.get(month_name.casefold())
        if month is None:
            return None
        try:
            return datetime(int(year), month, int(day)).date().isoformat()
        except ValueError:
            return None
    numeric = re.fullmatch(r"(\d{1,2})([/.-])(\d{1,2})\2(\d{4})", value)
    if numeric:
        first, second, year = int(numeric[1]), int(numeric[3]), int(numeric[4])
        day, month = (second, first) if order == "mdy" and second > 12 or (order == "mdy" and first <= 12) else (first, second)
        try:
            return datetime(year, month, day).date().isoformat()
        except ValueError:
            return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date().isoformat()
    except ValueError:
        return None


def _valid_reference(value: str) -> bool:
    return bool(REFERENCE_VALUE.fullmatch(value) and any(char.isdigit() for char in value)
                and not re.fullmatch(DATE_VALUE, value))


def invoice_number_evidence(text: str) -> tuple[str | None, str | None, list[dict]]:
    """Associe un libellé explicite à une valeur complète et conserve ses lignes source."""
    lines = text.replace("\u00a0", " ").replace("\u202f", " ").splitlines()
    candidates = []
    other_values = set()
    for index, original in enumerate(lines):
        row = original.strip()
        for match in OTHER_REFERENCE.finditer(row):
            value = row[match.end():].split(maxsplit=1)
            if value and _valid_reference(value[0]):
                other_values.add(value[0].upper())
        label = INVOICE_LABEL.match(row)
        column = None
        if not label:
            column = re.search(r"\s{2,}(?=(?:invoice[ \t]*(?:no\b\.?|number\b|#)|facture" + SERVICE + r"[ \t]*(?:n[°ºo]\.?|#)))", row, re.IGNORECASE)
            label = INVOICE_LABEL.match(row[column.end():]) if column else None
        if not label:
            continue
        raw = row[(column.end() if column else 0) + label.end():]
        if column is not None:
            # Libellé en colonne : seule la première valeur, suivie d'une marge ou de la fin de ligne, est admise.
            tail = re.match(r"(\S+)(?:\s{2,}.*)?$", raw)
            raw = tail.group(1) if tail else raw
        value_line = index
        if not raw and index + 1 < len(lines):
            value_line = index + 1
            raw = lines[value_line].strip()
        # A following explicit reference label can delimit a same-line value.
        # A free-form suffix, date or second value leaves the association ambiguous.
        following = OTHER_REFERENCE.search(raw)
        value = raw[:following.start()].rstrip(" \t;|") if following and value_line == index else raw
        candidates.append({"label": label[0].strip(), "raw": raw[:160],
                           "label_line": index + 1, "value_line": value_line + 1,
                           "value": value if _valid_reference(value) else None})
    if not candidates:
        return None, "invoice_label_absent", []
    values = {item["value"] for item in candidates}
    if None in values:
        return None, "invoice_value_ambiguous_or_invalid", candidates
    if len(values) != 1:
        return None, "invoice_values_conflict", candidates
    value = values.pop()
    if value.upper() in other_values:
        return None, "invoice_reference_shared_with_other_label", candidates
    return value, None, candidates


LEGAL_FORM = re.compile(r"\b(?:Inc\.?|LLC|Ltd\.?|Limited|Corp\.?|Corporation|Co\.?|Company|GmbH|AG|S\.L\.?|S\.?A\.?R\.?L\.?|SAS|SA|PLC|Pty|B\.?V\.?)(?!\w)")


def _header_company(text: str) -> str | None:
    """Raison sociale en tête de document : première colonne d'une des trois premières lignes, avec une forme juridique
    explicite et un seul candidat. Sans forme juridique (« Greenleaf Office Supply »), on s'abstient."""
    lines = [line for line in text.splitlines() if line.strip()][:3]
    found = _block_company(text)
    found = [found] if found else []
    for line in lines:
        left = re.split(r"\s{2,}|\t", line.strip())[0].strip()
        glued = re.search(r"[a-z)][A-Z]{3,}", left)  # colonnes PDF collées : « (Pty) LtdCREDIT NOTE »
        if (LEGAL_FORM.search(left) and not re.search(r"[:@\d]{3,}|invoice|facture", left, re.IGNORECASE)
                and not NOT_A_NAME.search(left) and not glued and len(left) <= 80):
            found.append(left)
    return found[0] if len(set(found)) == 1 else None


NOT_A_NAME = re.compile(r"\b(?:rechnung|factura|invoice|facture|bill|ship|to|from|date|page|tax|vat|order|statement|credit|quote|receipt)\b", re.IGNORECASE)


def _block_company(text: str) -> str | None:
    """Bloc d'adresse d'en-tête : une première ligne de mots (sans chiffre ni mot de structure) suivie, dans les
    trois lignes suivantes, d'une rue (numéro en tête) puis d'un code postal américain. Sans ce bloc, on s'abstient."""
    lines = [line for line in text.splitlines() if line.strip()][:4]
    if len(lines) < 3:
        return None
    first = re.split(r"\s{2,}|\t", lines[0].strip())[0].strip()
    if not re.fullmatch(r"[A-Za-z][A-Za-z&.',-]*(?: [A-Za-z][A-Za-z&.',-]*){1,5}", first) or NOT_A_NAME.search(first):
        return None
    left = [re.split(r"\s{2,}|\t", line.strip())[0].strip() for line in lines[1:4]]
    street = any(re.match(r"\d{1,6}[ \t]+\S", part) for part in left)
    zip_line = any(US_ADDRESS.search(part) for part in left)
    return first if street and zip_line else None


def _extract_parties(text: str, warnings: list[str]) -> dict:
    candidates = {"supplier": [], "customer": []}
    for match in PARTY_LABEL.finditer(text):
        role = match.group("role").casefold()
        field = ("customer" if role in ("client", "customer", "cliente", "comprador") or role.startswith(("factur", "kunde", "rechnungsempf", "rechnung "))
                 else "supplier")
        value = match.group("value").strip()
        # Un rôle explicite et une seule valeur sur sa ligne sont nécessaires.
        # Ne pas confondre un numéro client, une adresse ou un autre libellé.
        if (
            not any(char.isalpha() for char in value)
            or LABELS.search(value)
            or len(value) > 200
            or re.search(r"[:@]|\b(?:siret|iban|t[ée]l|adresse|date|facture|"
                         r"client|fournisseur|n[°º]|num[ée]ro)\b", value, re.IGNORECASE)
            or not value
        ):
            value = None
        candidates[field].append(value)
    parties = {field: _unique(values, field, warnings) for field, values in candidates.items()}
    if parties["supplier"] is None and not candidates["supplier"]:
        parties["supplier"] = _header_company(text)
    return parties


def extract_invoice_fields(text: str) -> dict:
    """Valeurs absentes/ambiguës à None, montants JSON en chaînes décimales."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ").replace("\u202f", " ")
    text = text.translate(money.DIGITS)   # chiffres arabo-indiens et persans
    result = dict.fromkeys(FIELD_NAMES)
    warnings = []
    number, reason, _ = invoice_number_evidence(text)
    result["invoice_number"] = number
    if reason and reason != "invoice_label_absent":
        warnings.append("Champ ambigu ou invalide : invoice_number.")
    order = _date_order(text)
    dates = [_parse_date(match.group(1), order) for match in DATE_LABEL.finditer(text)]
    result["invoice_date"] = _unique(dates, "invoice_date", warnings)
    result.update(_extract_parties(text, warnings))

    # Un symbole partagé que rien ne tranche compte comme une lecture ambiguë : la devise n'est pas affirmée.
    currencies = [code if money.is_currency(code) else None
                  for code in money.currency_evidence(text, us_address=bool(US_ADDRESS.search(text)))]
    result["currency"] = _unique(currencies, "currency", warnings)

    amounts = _extract_amounts(text, warnings, result["currency"])
    result["amounts_consistent"] = None
    if all(value is not None for value in amounts.values()):
        # Aucune conversion flottante ni reconstitution d'un champ manquant.
        consistent = amounts["subtotal_ht"] + amounts["vat_amount"] == amounts["total_ttc"]
        if result["currency"] is not None:
            result["amounts_consistent"] = consistent
        if not consistent:
            warnings.append("Incohérence : HT + TVA différent du TTC.")
    if (amounts["subtotal_ht"] is not None and amounts["subtotal_ht"] == amounts["total_ttc"]
            and amounts["vat_amount"] not in (None, Decimal("0.00"))):
        # « Sub Total » égal au total alors qu'une TVA existe : ce sous-total est après TVA, pas un hors-taxe.
        amounts["subtotal_ht"] = None
        warnings.append("Champ ambigu ou invalide : subtotal_ht.")
    result.update({
        field: money.amount_text(value, result["currency"])
        for field, value in amounts.items()
    })

    for match in MONEY.finditer(text):
        if parse_amount(match.group(1), result["currency"], money.document_number_style(text)) is None:
            warnings.append(f"Montant potentiellement mal reconnu par OCR : {match.group().strip()}.")
    missing = [field for field in FIELD_NAMES if result[field] is None]
    if missing:
        warnings.append("Champs non détectés ou non fiables : " + ", ".join(missing) + ".")
    result["warnings"] = list(dict.fromkeys(warnings))
    result["requires_review"] = bool(warnings)
    return result
