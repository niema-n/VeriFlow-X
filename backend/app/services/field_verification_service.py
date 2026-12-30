"""P1.5 — garde-fous sur les champs de facture extraits (fonction pure, sans base ni réseau).

Ce service ne lit ni n'extrait rien lui-même : il reçoit les champs produits par
field_extraction_service et le texte d'où ils viennent, et décide pour chaque champ
garde s'il peut être affirmé. Il ne corrige jamais une valeur : soit il la conserve, soit il la
retient (champ public à None, valeur brute conservée dans le bloc « verification »).

Chaque règle est justifiée par un cas mesuré au benchmark de Phase 0 (docs/v2/p15) :
  D1  date JJ/MM ou MM/JJ ambiguë sans indice fiable         -> 7 dates US inversées
  D2  date lue par OCR alors que le texte contient plusieurs dates
      (le mode paragraphe peut inverser libellé et valeur)    -> 1 date d'échéance prise pour la date
  C1  devise affirmée alors qu'une autre devise est présente  -> 4 devises EUR au lieu de NAD/ZAR/USD
  M1  montant lu par OCR non corroboré par HT + TVA = TTC     -> 6 TTC faux (symbole lu comme chiffre)
  M2  montant natif non corroboré : conservé mais « unverified »
      (3 TTC natifs isolés étaient justes : pas de retenue)
  J4  montant négatif (avoir non pris en charge : ni la base ni la correction humaine n'en acceptent)
      -> retenu, revue humaine ; date hors de la fenêtre plausible -> retenue ; total nul -> revue

Les avertissements ajoutés réutilisent le format existant « Champ ambigu ou invalide : <champ>. »,
que le parcours d'approbation sait lever après correction humaine du champ. Aucun état de
validation financière n'est lu ni modifié ici, et aucune approbation n'en découle.
"""
from __future__ import annotations

import copy
import re
import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation

from backend.app.core import money
from backend.app.services.field_extraction_service import (
    DATE_LABEL, MONTH_NAMES, US_ADDRESS, _parse_date, invoice_number_evidence,
)

VERSION = "P1.9-1"
AMOUNTS = ("subtotal_ht", "vat_amount", "total_ttc")
GUARDED = ("invoice_number", "invoice_date", "currency") + AMOUNTS
# Seul un caractère facilement confondu placé entre deux chiffres est visé.
OCR_CONFUSABLE_REFERENCE = re.compile(r"(?<=[0-9])[OIl](?=[0-9])")

# Un nombre/nombre/année : l'ordre jour-mois n'est connu que par une preuve.
NUMERIC_DATE = re.compile(r"(?<![\d/.-])(\d{1,2})([/.-])(\d{1,2})\2(\d{4})(?![\d/.-])")
ISO_DATE = re.compile(r"(?<![\d-])\d{4}-\d{2}-\d{2}(?![\d-])")


def _plain(name: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFD", name) if not unicodedata.combining(char))


MONTHS = {_plain(name): month for month, names in enumerate(MONTH_NAMES, 1) for name in names.split()}
DAY_MONTH_TEXT = re.compile(r"(\d{1,2})(st|nd|rd|th|er|\.)? (?:de )?([^\W\d_]+)\.?,? (?:del? )?(\d{4})")
MONTH_DAY_TEXT = re.compile(r"([^\W\d_]+)\.? (\d{1,2})(st|nd|rd|th)?,? (\d{4})")
# Marqueurs d'un document rédigé en français : la convention JJ/MM y est la norme.
FRENCH_MARKERS = re.compile(
    r"(?<!\w)(?:factur[ée]?s?|facturation|TVA|T\.T\.C\.?|TTC|fournisseur|net[ \t]+[àa][ \t]+payer|"
    r"date[ \t]+d['’]?[ée]mission|rechnung[a-zäöü]*|mwst|IVA|base[ \t]+imponible)(?!\w)",
    re.IGNORECASE,
)
# Référentiel unique (backend/app/core/money.py). Preuve écrite d'une devise : codes en majuscules et mots, puis
# symboles. « mad » ou « cad » en minuscules loin d'un montant sont des mots, pas des devises.
CURRENCY_CODES = re.compile(
    r"(?<![^\W\d_])(" + "|".join(sorted(money.EVERYWHERE))
    + r"|(?i:DHS?|DIRHAMS?)|درهم|د\.م\.?|د\.ت\.?|دج|د\.إ\.?|ر\.س\.?)(?![^\W\d_])"
)
CURRENCY_SYMBOLS = {**{mark: code for mark, code in money.ALIASES.items() if len(mark) == 1 and not mark.isalpha()},
                    "$": "$", "¥": "¥"}
ALIASES = money.ALIASES


MIN_PLAUSIBLE_YEAR = 2000


def is_plausible_date(value: date) -> bool:
    """Une date de facture vraisemblable : ni antérieure à 2000, ni au-delà de l'année prochaine."""
    return MIN_PLAUSIBLE_YEAR <= value.year <= date.today().year + 1


def _decimal(value) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _normalize(text: str) -> str:
    return (text or "").replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ").replace(" ", " ")


def currency_evidence(text: str) -> list[str]:
    """Codes établis, et symboles partagés que rien dans le document ne permet de trancher."""
    return money.currency_evidence(text, us_address=bool(US_ADDRESS.search(text)))


def _date_evidence(text: str) -> dict:
    dmy = mdy = False
    tokens = set()
    for match in NUMERIC_DATE.finditer(text):
        first, second = int(match.group(1)), int(match.group(3))
        tokens.add(match.group(0))
        if first > 12 and second <= 12:
            dmy = True
        elif second > 12 and first <= 12:
            mdy = True
    tokens |= set(ISO_DATE.findall(text))
    return {"dmy_proof": dmy, "mdy_proof": mdy, "distinct_dates": len(tokens),
            "french_markers": bool(FRENCH_MARKERS.search(text))}


def normalize_contextual_date(raw: str) -> tuple[str | None, str]:
    """Normalise une valeur localisée par géométrie, sans supposer une convention régionale."""
    token = " ".join(raw.casefold().split())
    token = "".join(char for char in unicodedata.normalize("NFD", token) if not unicodedata.combining(char))
    if ISO_DATE.fullmatch(token):
        year, month, day = map(int, token.split("-"))
        basis = "iso"
    elif match := NUMERIC_DATE.fullmatch(token):
        first, second, year = map(int, (match[1], match[3], match[4]))
        if first <= 12 and second <= 12 and first != second:
            return None, "ambiguous_day_month"
        day, month = (first, second) if second <= 12 else (second, first)
        basis = "unambiguous_numeric"
    else:
        if match := DAY_MONTH_TEXT.fullmatch(token):
            day, ordinal, month_name, year = match.groups()
        elif match := MONTH_DAY_TEXT.fullmatch(token):
            month_name, day, ordinal, year = match.groups()
        else:
            return None, "unsupported_date_format"
        day, year = int(day), int(year)
        month = MONTHS.get(month_name)
        if month is None:
            return None, "unknown_month"
        suffix = "th" if 11 <= day <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
        if ordinal and ordinal != suffix and ordinal != "." and not (day == 1 and ordinal == "er"):
            return None, "invalid_ordinal"
        basis = "named_month"
    try:
        return date(year, month, day).isoformat(), basis
    except ValueError:
        return None, "invalid_calendar_date"


def _check_date(value, text: str, ocr: bool, date_label_text=None) -> tuple[str, list[str], dict]:
    if value is None:
        return "absent", [], {}
    evidence = _date_evidence(text)
    raw_tokens = sorted({m.group(1) for m in DATE_LABEL.finditer(text if date_label_text is None else date_label_text)})
    evidence["raw_tokens"] = raw_tokens
    reasons = []
    numeric = [NUMERIC_DATE.fullmatch(token) for token in raw_tokens]
    ambiguous = any(m and int(m.group(1)) <= 12 and int(m.group(3)) <= 12 and m.group(1) != m.group(3)
                    for m in numeric)
    tokens = [m for m in numeric if m]
    if evidence["mdy_proof"] and evidence["dmy_proof"] and tokens:
        reasons.append("date_order_contradicted")  # le document mélange les deux conventions
    else:
        # Convention PROUVÉE par une date du document (jour > 12), ou JJ/MM par défaut pour un document français.
        order = "mdy" if evidence["mdy_proof"] else "dmy" if (evidence["dmy_proof"] or evidence["french_markers"]) else None
        if order is not None:
            if any(_parse_date(m.group(0), order) != value for m in tokens
                   if int(m.group(1)) <= 12 and int(m.group(3)) <= 12 and m.group(1) != m.group(3)):
                reasons.append("date_order_contradicted")  # la valeur extraite ne suit pas la convention prouvée
        elif ambiguous:
            reasons.append("ambiguous_day_month")
    if ocr and evidence["distinct_dates"] > 1:
        reasons.append("ocr_multiple_dates")
    return ("withheld" if reasons else "accepted"), reasons, evidence


def _check_currency(value, text: str) -> tuple[str, list[str], dict]:
    evidence = {"found": currency_evidence(text)}
    if value is None:
        reasons = []
        if any(not money.is_currency(c) for c in evidence["found"]):
            reasons = ["ambiguous_currency_symbol"]
        elif len(evidence["found"]) > 1:
            reasons = ["multiple_currencies"]
        return "absent", reasons, evidence
    if not money.is_currency(value):
        return "withheld", ["unsupported_currency"], evidence
    others = [c for c in evidence["found"] if c != value]
    if others:
        return "withheld", ["other_currency_present"], evidence
    return "accepted", [], evidence


def _spatial_reference(candidates, rows) -> bool:
    from backend.app.services.ocr_service import SPATIAL_READ_CONFIDENCE

    supported = True
    for item in candidates:
        if not all(1 <= item[key] <= len(rows) for key in ("label_line", "value_line")):
            supported = False
            continue
        label_row = rows[item["label_line"] - 1]
        value_row = rows[item["value_line"] - 1]
        # Conserve le polygone d'origine. La projection sert uniquement à vérifier l'alignement.
        item["label_blocks"] = label_row
        item["value_blocks"] = value_row
        if item["value"] is None:
            continue
        reference = re.compile(r"(?<![A-Za-z0-9/_.-])" + re.escape(item["value"]) + r"(?![A-Za-z0-9/_.-])")
        matches = [index for index, block in enumerate(value_row) if reference.search(block["text"])]
        if len(matches) != 1 or not label_row:
            supported = False
            continue
        index = matches[0]
        value = value_row[index]
        relevant = value_row[:index + 1] if value_row is label_row else [*label_row, value]
        if any(block["confidence"] < SPATIAL_READ_CONFIDENCE for block in relevant):
            supported = False
        if value_row is not label_row:
            left, top, right, bottom = label_row[0]["layout_box"]
            tolerance = .6 * (bottom - top)
            if not left - tolerance <= value["layout_box"][0] <= right + tolerance:
                supported = False
    return supported


def verify_invoice_fields(fields: dict, text: str, *, ocr_used: bool | None, ocr_rows=None,
                          contextual_labels=None, contextual_date=None, adjustment=Decimal("0")) -> dict:
    """Retourne une copie des champs avec les garde-fous appliqués et un bloc « verification ».

    ocr_used : True si une page au moins vient de l'OCR, False si tout est en texte natif,
    None si la provenance est inconnue (traitée prudemment comme de l'OCR).
    adjustment : frais moins remises IMPRIMÉS (P7) ; la corroboration reste une égalité exacte de valeurs lues.
    """
    result = copy.deepcopy(fields)
    text = _normalize(text)
    ocr = ocr_used is not False
    warnings = list(result.get("warnings") or [])
    report = {}

    number = result.get("invoice_number")
    matched_number, reason, candidates = invoice_number_evidence(
        text if contextual_labels is None else contextual_labels,
    )
    if contextual_labels is not None and number is not None:
        original, original_reason, _ = invoice_number_evidence(text)
        if ((original is not None and original != number)
                or original_reason in {"invoice_values_conflict", "invoice_reference_shared_with_other_label"}):
            reason = "invoice_values_conflict"
    if number is not None and number != matched_number:
        reason = reason or "invoice_value_not_supported"
    if number is not None and ocr and OCR_CONFUSABLE_REFERENCE.search(number):
        reason = reason or "ocr_confusable_character_in_number"
    if ocr_rows is not None and not _spatial_reference(candidates, ocr_rows):
        reason = reason or "ocr_reference_alignment_or_confidence"
    report["invoice_number"] = {
        "status": "absent" if number is None else "withheld" if reason else "accepted",
        "extracted": number,
        "reasons": [reason] if reason else [],
        "evidence": {"candidates": candidates},
    }

    date_value = result.get("invoice_date")
    if contextual_date is not None and date_value is not None:
        normalized, basis = normalize_contextual_date(contextual_date["raw"])
        evidence = {**contextual_date, "normalization": basis}
        status, reasons = ("accepted", []) if normalized == date_value else ("withheld", [basis])
    else:
        status, reasons, evidence = _check_date(date_value, text, ocr, contextual_labels)
    if status == "accepted" and date_value is not None:
        try:
            plausible = is_plausible_date(date.fromisoformat(str(date_value)))
        except ValueError:
            plausible = False
        if not plausible:
            status, reasons = "withheld", ["implausible_date"]
    report["invoice_date"] = {"status": status, "extracted": result.get("invoice_date"),
                              "reasons": reasons, "evidence": evidence}

    status, reasons, evidence = _check_currency(result.get("currency"), text)
    report["currency"] = {"status": status, "extracted": result.get("currency"),
                          "reasons": reasons, "evidence": evidence}

    values = {name: _decimal(result.get(name)) for name in AMOUNTS}
    negatives = {name for name, v in values.items() if v is not None and v < 0}
    corroborated = (not negatives and all(v is not None for v in values.values())
                    and (values["subtotal_ht"] + values["vat_amount"] == values["total_ttc"]
                         or bool(adjustment) and values["subtotal_ht"] + adjustment + values["vat_amount"]
                         == values["total_ttc"]))
    for name in AMOUNTS:
        if result.get(name) is None:
            status, reasons = "absent", []
        elif name in negatives:
            status, reasons = "withheld", ["negative_amount"]
        elif corroborated:
            status, reasons = "verified", []
        else:
            reason = "amounts_inconsistent" if all(v is not None for v in values.values()) else "not_corroborated"
            status, reasons = ("withheld", ["ocr_amount_" + reason]) if ocr else ("unverified", [reason])
        report[name] = {"status": status, "extracted": result.get(name), "reasons": reasons}

    withheld = [name for name in GUARDED if report[name]["status"] == "withheld"]
    for name in withheld:
        result[name] = None
        warnings.append(f"Champ ambigu ou invalide : {name}.")
    if any(name in withheld for name in AMOUNTS) or "currency" in withheld:
        # Une cohérence calculée sur des valeurs retenues ne peut plus être affirmée.
        result["amounts_consistent"] = None

    if values["total_ttc"] == 0 and not withheld:
        warnings.append("Total TTC nul : à vérifier avec le document.")
    result["warnings"] = list(dict.fromkeys(warnings))
    # Ne peut que rester ou devenir True : un garde-fou ne lève jamais une revue.
    result["requires_review"] = bool(result.get("requires_review")) or bool(result["warnings"])
    result["verification"] = {
        "version": VERSION,
        "text_source": "unknown" if ocr_used is None else ("ocr" if ocr_used else "native"),
        "withheld": withheld,
        "fields": report,
    }
    return result


def verify_extraction_fields(fields: dict, extraction: dict) -> dict:
    """Adaptateur pour les routes : provenance tirée de la réponse d'extraction hybride."""
    pages = extraction.get("ocr_pages")
    ocr_used = None if pages is None else pages > 0
    source_pages = extraction.get("pages") or []
    ocr_rows = source_pages[0].get("ocr_rows") if len(source_pages) == 1 else None
    return verify_invoice_fields(fields, extraction.get("text", ""), ocr_used=ocr_used, ocr_rows=ocr_rows)
