"""P7 — chaîne d'analyse d'une facture : représentation commune, OCR adaptatif, champs, contrôles, lignes.

Étapes : (1) texte natif PyMuPDF quand la page en porte, sinon Tesseract sur l'image préparée ; (2) association
spatiale des libellés et valeurs, complétée par l'extracteur textuel validé (un désaccord entre les deux donne une
abstention) ; (3) garde-fous P1.5 inchangés puis contrôles P7 ; (4) si la lecture OCR reste insuffisante, seconde
lecture par EasyOCR et fusion prudente (deux valeurs différentes : abstention). Rien n'est enregistré ici.
"""

import hashlib
import json
import logging
import math
import os
import re
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pymupdf
from PIL import Image, ImageOps

from backend.app.services import document_representation as representation
from backend.app.services import ocr_engine_service, party_blocks, reference_fields, region_reading, value_location, vat_breakdown_service
from backend.app.core import business_rules, money
from backend.app.services import structured_extraction_service as structured
from backend.app.services.document_file_service import (
    MAX_IMAGE_DIMENSION, MAX_IMAGE_PIXELS, InvalidDocument, check_image_size, load_document_image,
)
from backend.app.services.field_extraction_service import (
    DATE_LABEL, FIELD_NAMES, LEGAL_FORM, _date_order, _parse_date, extract_invoice_fields,
)
from backend.app.services.field_verification_service import (
    ALIASES, CURRENCY_CODES, CURRENCY_SYMBOLS, _date_evidence, verify_invoice_fields,
)
from backend.app.services.line_item_extraction_service import extract_line_items
from backend.app.services.ocr_table_service import preview_lines

PIPELINE_VERSION = "P7.8"
MIN_TEXT_LENGTH = 50
MAX_PAGES = 50
RENDER_DPI = 200
MIN_CONFIDENCE = 0.55          # date, montants, parties : seuil de lecture déjà retenu en P1
MIN_IDENTIFIER_CONFIDENCE = 0.80
CLEAN_PAGE = 0.90              # confiance moyenne d'une page « nette »
ANCHORED_CONFIDENCE = 0.85     # valeur lue et localisée dans la mise en page
# motifs d'abstention qui décrivent le document : une autre lecture ne les lève pas
DOCUMENT_REASONS = frozenset({"ocr_amount_amounts_inconsistent", "invoice_label_absent", "ocr_confusable_character_in_number",
                              "ocr_multiple_dates", "ambiguous_day_month", "unsupported_currency_present",
                              "ocr_single_currency_symbol"})
CONFIRM_CONFIDENCE = 0.75      # relecture ciblée d'un montant avant de renoncer à la seconde lecture complète
CONFUSABLE_TOTAL_MIN_CONFIDENCE = 0.60
AMOUNTS = structured.AMOUNTS
ARABIC_WORD = re.compile(r"[\u0621-\u064a]{3,}")
MIN_ARABIC_WORDS = 8
CONFUSABLE = re.compile(r"[OIl](?=\d)|(?<=\d)[OIl]")  # lettre confondable au contact d'un chiffre
logger = logging.getLogger(__name__)


def _layout_amount_matches(field, value, item, number_style, currency):
    """Une valeur partielle peut être retenue si libellé et montant imprimé sont liés par la géométrie."""
    if (not item or item.get("source") != "layout" or item.get("field") != field
            or not item.get("label") or item.get("value") is None):
        return False
    confidence = item.get("value_confidence")
    if confidence is None or confidence < ANCHORED_CONFIDENCE:
        return False
    parsed = structured.parse_money(item.get("raw", ""), number_style, currency)
    try:
        return parsed is not None and Decimal(parsed) == Decimal(str(value))
    except Exception:  # une valeur invalide ne constitue jamais une preuve
        return False


def _corroborated_confusable_total(seen, values, evidence, table, currency):
    """Corrige un O OCR en zéro seulement si les montants imprimés et les lignes donnent la même égalité."""
    if currency is None or seen.get("credit_note"):
        return None
    if any(item.get("field") in ("discount", "fees", "deposit") for item in seen["observations"]):
        return None
    subtotal, vat = values.get("subtotal_ht"), values.get("vat_amount")
    if subtotal is None or vat is None:
        return None
    if not all(_layout_amount_matches(name, values[name], evidence.get(name), seen["number_style"], currency)
               for name in ("subtotal_ht", "vat_amount")):
        return None
    lines = (table or {}).get("lines") or []
    if not lines or any(line.get("confidence") != "high" or line.get("ocr_confidence") is None
                        or line["ocr_confidence"] < 0.55 or line.get("line_total") is None for line in lines):
        return None
    line_sum = sum((Decimal(str(line["line_total"])) for line in lines), Decimal("0"))
    if line_sum != Decimal(str(subtotal)):
        return None
    rates = seen.get("rates", [])
    if len(rates) != 1 or money.round_money(Decimal(str(subtotal)) * rates[0] / 100, currency) != Decimal(str(vat)):
        return None
    candidates = [item for item in seen["observations"]
                  if item.get("field") == "total_ttc" and item.get("value") is None and item.get("raw")]
    if len(candidates) != 1:
        return None
    item = candidates[0]
    if item.get("strength", 0) < 3 or not item.get("label"):
        return None
    score = item.get("value_confidence")
    if score is None or score < CONFUSABLE_TOTAL_MIN_CONFIDENCE:
        return None
    raw = item["raw"]
    numeric = structured.CURRENCY_MARK.sub("", raw)
    numeric = re.sub(r"\s+", "", numeric).upper()
    places = money.minor_units(currency)
    if numeric.count("O") != 1 or re.search(r"[IL]", numeric):
        return None
    if not re.fullmatch(r"[0-9O]+(?:[.,][0-9O]+)*[.,][0-9]{%d}" % places, numeric):
        return None
    normalized = numeric.replace("O", "0")
    value = structured.parse_money(normalized, seen["number_style"], currency)
    if value is None or Decimal(value) != Decimal(str(subtotal)) + Decimal(str(vat)):
        return None
    return value, {
        **item,
        "source": "layout",
        "normalization": {"kind": "ocr_confusable_O_to_0", "raw": raw, "normalized": normalized},
        "corroboration": {"subtotal_ht": str(subtotal), "vat_amount": str(vat),
                          "line_items_sum": str(line_sum), "vat_rate": str(rates[0])},
    }

REASONS = {
    "absent": "Aucune valeur imprimée reconnue pour ce champ.",
    "credit_note_number_ambiguous": "Avoir : ce numéro peut désigner la facture d'origine.",
    "conflicting_values": "Plusieurs valeurs différentes portent ce libellé.",
    "extractors_disagree": "La lecture par position et la lecture du texte ne donnent pas la même valeur.",
    "ocr_engines_disagree": "Les deux moteurs OCR lisent des valeurs différentes.",
    "multiple_vat_rates": "Plusieurs taux de TVA sans total de TVA imprimé.",
    "reference_shared_with_other_label": "Cette référence est aussi celle d'une commande, d'un client ou d'un identifiant.",
    "same_supplier_and_customer": "Le même nom est lu comme fournisseur et comme client.",
    "ocr_low_confidence": "Lecture OCR trop peu fiable.",
    "ocr_uncorroborated_identifier": "Numéro lu par un seul moteur OCR avec une confiance insuffisante.",
    "ocr_decimal_missing": "Décimales probablement perdues à la lecture OCR.",
    "ocr_single_currency_symbol": "Devise déduite d'un seul symbole lu par OCR.",
    "no_invoice_content": "Aucun numéro, date ni montant de facture : l'émetteur de ce document n'est pas affirmé.",
    "party_legal_form_only": "Seule la forme juridique a été lue, pas la raison sociale.",
    "vat_rate_mismatch": "La TVA imprimée ne correspond pas au taux imprimé.",
    "lines_sum_mismatch": "La somme des lignes diffère du sous-total imprimé.",
    "ocr_amount_not_corroborated": "Montant OCR non confirmé : HT ou TVA manquant.",
    "ocr_amount_amounts_inconsistent": "HT + TVA ne donne pas le TTC (remise, frais, acompte ou erreur de lecture).",
    "not_corroborated": "Montant natif conservé mais non recoupé.",
    "amounts_inconsistent": "HT + TVA ne donne pas le TTC imprimé.",
    "ambiguous_day_month": "Jour et mois indiscernables sans indice dans le document.",
    "ocr_multiple_dates": "Plusieurs dates sur une page OCR sans libellé de date de facture univoque.",
    "date_order_contradicted": "La convention jour/mois du document contredit cette date.",
    "implausible_date": "Date hors de la période plausible.",
    "other_currency_present": "Plusieurs devises figurent dans le document.",
    "negative_amount": "Montant négatif non pris en charge.",
    "ambiguous_currency_symbol": "Symbole partagé par plusieurs devises et rien pour trancher.",
    "multiple_currencies": "Plusieurs devises figurent dans le document.",
    "unsupported_currency": "Devise hors du référentiel ISO 4217.",
    "ambiguous_number_format": "Nombre lisible de deux façons (séparateur décimal ou de milliers) : non interprété.",
    "amount_precision_exceeds_currency": "Plus de décimales que n'en admet la devise lue.",
    "invoice_value_ambiguous_or_invalid": "Le texte après le libellé n'est pas un numéro univoque.",
    "invoice_value_not_supported": "Le numéro n'est pas confirmé par son libellé.",
    "invoice_values_conflict": "Plusieurs numéros de facture différents.",
    "invoice_reference_shared_with_other_label": "Cette référence est aussi celle d'un autre libellé.",
    "ocr_confusable_character_in_number": "Caractère confondable (O/0, I/1) dans le numéro lu par OCR.",
}


class EngineNotApplicable(ValueError):
    """Moteur OCR demandé sur un document qui n'en a pas besoin, ou indisponible."""


# ------------------------------------------------------------------------------------------------- champs

def _same(field, first, second):
    if field in structured.PARTIES:
        return first.casefold().strip() == second.casefold().strip()
    if field in AMOUNTS:
        return Decimal(first) == Decimal(second)
    return first == second


def _merge_sources(seen, legacy):
    """Valeur par champ, provenance et motif d'abstention. Aucun désaccord n'est tranché."""
    values, evidence, reasons = {}, {}, {}
    for field in structured.FIELDS:
        status, value, candidates = structured.select(seen["observations"], field)
        old = legacy.get(field)
        if field == "invoice_number" and seen["credit_note"]:
            # Sur un avoir, « Invoice No » désigne la facture d'origine : seul un numéro libellé « avoir » est retenu.
            status, value, candidates = structured.select(seen["observations"], "credit_number")
            old = None
            if status == "absent" and any(item["field"] == field for item in seen["observations"]):
                status = "credit_note_number"
        if status == "found" and field in structured.PARTIES:
            raw = candidates[0]["value"]
            if old and old.startswith(raw + "  "):
                old = raw  # l'ancien extracteur avait avalé la colonne voisine
        if status == "found":
            if old is not None and not _same(field, old, value):
                values[field], reasons[field] = None, "extractors_disagree"
            else:
                values[field] = value
                evidence[field] = {**candidates[0], "source": "layout"}
        elif status == "credit_note_number":
            values[field], reasons[field] = None, "credit_note_number_ambiguous"
        elif status == "conflict":
            values[field] = None
            reasons[field] = ("multiple_vat_rates" if field == "vat_amount" and len(seen["rates"]) > 1
                              else "conflicting_values")
        else:
            values[field] = old
            if old is not None:
                evidence[field] = {"source": "text_rules"}
    number = values.get("invoice_number")
    if number and any(item["field"] == "other_reference" and item["value"].casefold() == number.casefold()
                      for item in seen["observations"]):
        values["invoice_number"], reasons["invoice_number"] = None, "reference_shared_with_other_label"
    for field in structured.PARTIES:
        name = values.get(field)
        if name and sum(c.isalpha() for c in re.sub(LEGAL_FORM.pattern, "", name, flags=re.IGNORECASE)) < 2:
            values[field], reasons[field] = None, "party_legal_form_only"
    supplier, customer = values.get("supplier"), values.get("customer")
    if supplier and customer and supplier.casefold() == customer.casefold():
        for field in structured.PARTIES:
            values[field], reasons[field] = None, "same_supplier_and_customer"
    return values, evidence, reasons


def _unread_amount(seen, field, currency):
    for item in seen["observations"]:
        if item["field"] == field and item["value"] is None and item.get("raw"):
            bare = structured.CURRENCY_MARK.sub(" ", item["raw"]).strip(" :=|;")
            reason = money.read_amount(bare, currency, seen["number_style"])[1]
            if reason and reason != "not_a_number":
                return [reason]
    return None


def _adjustment(observations):
    """Frais moins remises imprimés ; zéro si l'un d'eux est illisible ou contradictoire."""
    total = Decimal("0")
    for field, sign in (("fees", 1), ("discount", -1)):
        values = {item["value"] for item in observations if item["field"] == field}
        if None in values or len(values) > 1:
            return Decimal("0")
        if values:
            total += sign * abs(Decimal(values.pop()))
    return total


def _token_confidence(pages, value):
    wanted = re.sub(r"\s", "", value).casefold()
    scores = [token["conf"] for page in pages for line in page["lines"] for token in line
              if token["conf"] is not None and re.sub(r"\s", "", token["text"]).casefold().strip(":#.;,") == wanted]
    return max(scores) if scores else None


def _single_symbol(currency, text):
    """Vrai si la devise ne repose que sur un symbole isolé : un glyphe mal lu (« $ » en « £ ») suffirait."""
    if currency in {ALIASES.get(code.upper(), code.upper()) for code in CURRENCY_CODES.findall(text)}:
        return False
    return sum(text.count(symbol) for symbol, code in CURRENCY_SYMBOLS.items()
               if code == currency or (currency == "USD" and symbol == "$")) < 2


def _raw_date(evidence, value, text):
    raw = evidence.get("invoice_date", {}).get("raw")
    if raw:
        return raw.strip(" \t:=|;,.")
    order = _date_order(text)
    return next((match.group(1) for match in DATE_LABEL.finditer(text) if _parse_date(match.group(1), order) == value),
                value)


def analyze_fields(pages, text, *, ocr_used, table=None, identifier_confirmed=()):
    """Fonction pure : champs contrôlés, preuves et motifs à partir de la représentation."""
    seen = structured.observe(pages)
    text = text.translate(structured.ARABIC_DIGITS)   # chiffres arabes-indiens lus comme des chiffres occidentaux
    if ocr_used and CURRENCY_CODES.findall(text):     # un « $ » isolé est du bruit de lecture, pas une seconde devise
        for symbol in CURRENCY_SYMBOLS:
            mark = re.escape(symbol)
            text = re.sub(rf"(?<![\d])(?<![\d] ){mark}(?! ?\d)", " ", text)
    legacy = extract_invoice_fields(text)
    values, evidence, reasons = _merge_sources(seen, legacy)
    # Un montant à la place d'un nom : les lignes sont décalées, aucune des deux parties n'est alors fiable.
    if ocr_used and any(party_blocks.AMOUNT_IN_NAME.search(values.get(field) or "") for field in structured.PARTIES):
        for field in structured.PARTIES:
            values.pop(field, None)
            evidence.pop(field, None)
    for field in structured.PARTIES:   # nom lu de travers ou coupé : abstention plutôt qu'un nom faux
        if ocr_used and values.get(field) and party_blocks.doubtful_name(pages, values[field]):
            del values[field]
            evidence.pop(field, None)
    # Un nom non étiqueté, présenté comme un bloc destinataire, n'est pas affirmé comme fournisseur.
    if (values.get("supplier") and evidence.get("supplier", {}).get("source") == "text_rules"
            and party_blocks.looks_like_recipient(pages, values["supplier"])):
        del values["supplier"], evidence["supplier"]
    if values.get("supplier") is None and "supplier" not in reasons:
        mention = legal_mention_supplier(pages)
        if mention:
            values["supplier"] = mention
            evidence["supplier"] = {"source": "legal_mention"}
    # Parties sans libellé : blocs d'adresse et en-têtes, avec leur zone. Le client d'abord, pour ne pas le
    # prendre ensuite pour l'émetteur ; puis une seconde fois quand le fournisseur vient d'être établi.
    for field in ("customer", "supplier", "customer"):
        if values.get(field) is not None or field in reasons:
            continue
        other = values.get("supplier" if field == "customer" else "customer")
        found = (party_blocks.customer if field == "customer" else party_blocks.supplier)(pages, other)
        if found:
            values[field] = found["value"]
            evidence[field] = {"source": "address_block" if field == "customer" else "header_block",
                               **{key: found[key] for key in ("page", "value_box", "confidence", "raw")}}

    if values.get("total_ttc") is None:
        corrected = _corroborated_confusable_total(seen, values, evidence, table, legacy.get("currency"))
        if corrected is not None:
            values["total_ttc"], evidence["total_ttc"] = corrected
            reasons.pop("total_ttc", None)

    result = dict.fromkeys(FIELD_NAMES)
    result.update(values)
    result["currency"] = legacy["currency"]
    warnings = [f"Champ ambigu ou invalide : {field}." for field in reasons]
    amounts = [Decimal(result[name]) for name in AMOUNTS if result[name] is not None]
    result["amounts_consistent"] = None
    if len(amounts) == 3:
        consistent = amounts[0] + amounts[1] == amounts[2]
        if result["currency"] is not None:
            result["amounts_consistent"] = consistent
        if not consistent:
            warnings.append("Incohérence : HT + TVA différent du TTC.")
    result["warnings"] = warnings
    result["requires_review"] = bool(warnings)

    labels = []
    if result["invoice_number"]:
        labels.append(f"Invoice No: {result['invoice_number']}")
    contextual_date = None
    if result["invoice_date"]:
        raw = _raw_date(evidence, result["invoice_date"], text)
        labels.append(f"Date: {raw}")
        source = evidence.get("invoice_date", {})
        if ocr_used and source.get("strength") == 3 and _date_evidence(text)["distinct_dates"] > 1:
            # Libellé explicite associé par la géométrie : la date est jugée sur sa seule valeur, sans supposer
            # de convention (garde contextuelle P1, plus stricte sur l'ambiguïté jour/mois).
            contextual_date = {"raw": raw, "label": source["label"], "page": source["page"]}
    guarded = verify_invoice_fields(result, text, ocr_used=ocr_used, contextual_labels="\n".join(labels),
                                    contextual_date=contextual_date, adjustment=_adjustment(seen["observations"]))
    report = guarded["verification"]["fields"]
    # Des valeurs imprimées HT/TVA restent exactes individuellement quand leur association géométrique est forte,
    # même si le TTC imprimé est illisible. La revue demeure requise et amounts_consistent reste indéterminé.
    for field in AMOUNTS:
        entry = report.get(field, {})
        candidate = entry.get("extracted")
        if (entry.get("status") != "withheld" or entry.get("reasons") != ["ocr_amount_not_corroborated"]
                or candidate is None or not _layout_amount_matches(field, candidate, evidence.get(field),
                                                                    seen["number_style"], result.get("currency"))):
            continue
        guarded[field] = str(candidate)
        entry.update(status="accepted", reasons=[], evidence={
            "source": "layout", "label": evidence[field].get("label"), "raw": evidence[field].get("raw"),
            "page": evidence[field].get("page"), "value_confidence": evidence[field].get("value_confidence"),
        })
        if field in guarded["verification"]["withheld"]:
            guarded["verification"]["withheld"].remove(field)
        warning = f"Champ ambigu ou invalide : {field}."
        guarded["warnings"] = [item for item in guarded["warnings"] if item != warning]

    # Les libellés « Invoice No » / « Date » ci-dessus ne servent qu'au garde-fou : ils ne sont pas imprimés sur
    # la pièce et ne doivent jamais être présentés comme preuve (la preuve imprimée est dans « evidence »).
    report.get("invoice_number", {}).pop("evidence", None)
    if (seen["credit_note"] and result["invoice_number"]
            and report["invoice_number"]["reasons"] == ["invoice_values_conflict"]):
        # Le « conflit » oppose le numéro libellé « avoir » à celui de la facture d'origine : ce n'en est pas un.
        report["invoice_number"].update(status="accepted", reasons=[])
        guarded["invoice_number"] = result["invoice_number"]
        guarded["verification"]["withheld"].remove("invoice_number")
        guarded["warnings"].remove("Champ ambigu ou invalide : invoice_number.")

    def withhold(field, reason):
        if guarded.get(field) is None:
            return
        entry = report.setdefault(field, {"extracted": guarded[field], "reasons": []})
        entry["status"] = "withheld"
        entry["reasons"] = [*entry.get("reasons", []), reason]
        guarded[field] = None
        guarded["warnings"].append(f"Champ ambigu ou invalide : {field}.")
        if field not in guarded["verification"]["withheld"]:
            guarded["verification"]["withheld"].append(field)
        if field in AMOUNTS:
            guarded["amounts_consistent"] = None

    # Sans numéro, date ni montant lus, le document n'est pas reconnaissable comme facture (lettre, courrier) :
    # la raison sociale d'en-tête n'est pas affirmée comme fournisseur.
    if all(result.get(name) is None for name in ("invoice_number", "invoice_date", *AMOUNTS)) and not reasons:
        withhold("supplier", "no_invoice_content")
        if evidence.get("customer", {}).get("source") == "address_block":
            withhold("customer", "no_invoice_content")

    if ocr_used:
        for field in ("invoice_date", *structured.PARTIES, *AMOUNTS):
            score = evidence.get(field, {}).get("confidence")
            if score is not None and score < MIN_CONFIDENCE and not evidence.get(field, {}).get("corroboration"):
                withhold(field, "ocr_low_confidence")
        number = guarded.get("invoice_number")
        if number and number not in identifier_confirmed:
            score = evidence.get("invoice_number", {}).get("value_confidence")
            if score is None:
                score = _token_confidence(pages, number)
            if score is None or score < MIN_IDENTIFIER_CONFIDENCE:
                withhold("invoice_number", "ocr_uncorroborated_identifier")
            elif CONFUSABLE.search(number):
                withhold("invoice_number", "ocr_confusable_character_in_number")
        if seen["number_style"] in ("fr", "en"):
            for field in AMOUNTS:
                raw = evidence.get(field, {}).get("raw", "")
                if raw and not re.search(r"[.,]\d{2}(?!\d)", raw):
                    withhold(field, "ocr_decimal_missing")
        if guarded.get("currency") and _single_symbol(guarded["currency"], text):
            withhold("currency", "ocr_single_currency_symbol")
            guarded["amounts_consistent"] = None

    adjustments = sorted({item["field"] for item in seen["observations"]
                          if item["field"] in ("discount", "fees", "deposit")})
    currency = guarded.get("currency") or seen["currency"]
    controls = {"rules_version": business_rules.version(), "adjustments": adjustments, "vat_rates": [str(rate) for rate in seen["rates"]],
                "vat_exemption_mentioned": seen["exempt"], "credit_note": seen["credit_note"],
                "lines_sum": None, "vat_rate_check": "not_checkable"}
    printed = {name: (report.get(name) or {}).get("extracted") or guarded.get(name) for name in AMOUNTS}
    # autres taxes : valeur lue avec sa preuve ; elle explique un écart sans jamais le faire disparaître
    taxes = [item for item in seen["observations"] if item["field"] == "other_taxes" and item.get("value") is not None]
    if len({item["value"] for item in taxes}) == 1:
        proof = taxes[0]
        other = {"value": proof["value"], "label": proof.get("label"), "raw": proof.get("raw"), "page": proof.get("page"),
                 "explains_gap": False}
        if None not in printed.values():
            gap = Decimal(printed["total_ttc"]) - Decimal(printed["subtotal_ht"]) - Decimal(printed["vat_amount"])
            other["explains_gap"] = gap != 0 and abs(gap - Decimal(proof["value"])) <= business_rules.tolerance(
                "other_taxes_gap", currency)
        controls["other_taxes"] = other
        corroborate_total(guarded, report, pages, Decimal(proof["value"]), evidence)
    detail = vat_breakdown_service.breakdown(text.splitlines(), currency=currency, **printed)
    controls["vat_breakdown"] = detail
    # une base imprimée par taux ou une part exonérée : le taux ne s'applique pas à tout le HT
    partial_base = bool(detail) and (detail["exempt_base"] is not None
                                     or any(row["base_source"] == "printed" and row["base"] for row in detail["rates"]))
    if len(seen["rates"]) == 1 and guarded["subtotal_ht"] and guarded["vat_amount"] and not adjustments \
            and not partial_base:
        expected = money.round_money(Decimal(guarded["subtotal_ht"]) * seen["rates"][0] / 100, currency)
        difference = abs(expected - Decimal(guarded["vat_amount"]))
        within = difference <= business_rules.tolerance("vat_amount", currency, expected)
        controls["vat_rate_check"] = "ok" if within else "mismatch"
        if controls["vat_rate_check"] == "mismatch":
            guarded["warnings"].append("Incohérence : TVA différente du taux imprimé.")
            if ocr_used:
                for field in AMOUNTS:
                    withhold(field, "vat_rate_mismatch")
    if detail and detail["status"] == "mismatch":
        wrong_rate = any(row["status"] == "mismatch" for row in detail["rates"])
        guarded["warnings"].append("Incohérence : TVA différente du taux imprimé." if wrong_rate
                                   else "Incohérence : la ventilation de TVA ne retrouve pas les totaux.")
        if ocr_used and wrong_rate:
            for field in AMOUNTS:
                withhold(field, "vat_rate_mismatch")
    if table and table.get("method") == "ocr_layout" and guarded.get("subtotal_ht") is not None:
        refreshed = preview_lines(pages, subtotal_ht=guarded["subtotal_ht"])
        table.clear()
        table.update(refreshed)
        totals = table.get("totals") or {}
        for field, total_name in (("subtotal_ht", "document_subtotal_ht"),
                                  ("vat_amount", "document_vat_amount"),
                                  ("total_ttc", "document_total_ttc")):
            if guarded.get(field) is not None:
                totals[total_name] = guarded[field]
        if table.get("totals") is not None:
            table["totals"].update(totals)
    lines = (table or {}).get("lines") or []
    totals = [line.get("line_total") for line in lines]
    if lines and None not in totals and all(line.get("confidence") == "high" for line in lines):
        computed = sum(map(Decimal, totals))
        controls["lines_sum"] = {"calculated": str(computed), "kind": "computed"}
        if guarded["subtotal_ht"] and not adjustments and computed != Decimal(guarded["subtotal_ht"]):
            controls["lines_sum"]["differs"] = True
            if ocr_used:
                withhold("subtotal_ht", "lines_sum_mismatch")
    if seen["credit_note"]:  # montants imprimés conservés ; l'approbation comme facture reste bloquée
        guarded["warnings"].append("Avoir détecté : il ne peut pas être approuvé comme une facture.")

    for field in structured.FIELDS:
        entry = report.setdefault(field, {"status": "absent" if guarded.get(field) is None else "accepted",
                                          "extracted": guarded.get(field), "reasons": []})
        if field in reasons:
            entry.update(status="withheld", reasons=[reasons[field]])
    explanations = {}
    for field, entry in report.items():
        if entry["status"] not in ("accepted", "verified"):
            codes = entry.get("reasons") or ["absent"]
            if field in AMOUNTS and codes == ["absent"]:   # montant imprimé mais non interprétable : dire pourquoi
                codes = _unread_amount(seen, field, currency) or codes
            explanations[field] = [REASONS.get(code, code) for code in codes]
    missing = [field for field in FIELD_NAMES if guarded.get(field) is None]
    warnings = [item for item in guarded["warnings"] if not item.startswith("Champs non détectés")]
    if missing:
        warnings.append("Champs non détectés ou non fiables : " + ", ".join(missing) + ".")
    guarded["warnings"] = list(dict.fromkeys(warnings))
    guarded["requires_review"] = bool(guarded["warnings"])
    guarded["verification"]["version"] = PIPELINE_VERSION
    controls["references"] = reference_fields.references(pages)
    hint = party_blocks.website_hint(pages) if guarded.get("supplier") is None else None
    if hint:
        explanations.setdefault("supplier", []).append(
            f"Indice lu sur le document : site « {hint} ». À confirmer, non enregistré comme fournisseur.")
    guarded["explanations"] = explanations
    guarded["controls"] = controls
    by_number = {page["number"]: page for page in pages}
    guarded["evidence"] = {
        field: {key: item.get(key) for key in ("source", "page", "label", "where", "label_box", "value_box",
                                               "confidence")}
        | ({"engine": by_number[item["page"]]["method"],
            "label_area": representation.to_source(by_number[item["page"]], item.get("label_box")),
            "value_area": representation.to_source(by_number[item["page"]], item.get("value_box"))}
           if item.get("page") in by_number else {})
        | {"raw": item["raw"].lstrip(" \t:=|") if item.get("raw") else item.get("raw"), "kind": "printed"}
        | {key: item[key] for key in ("normalization", "corroboration") if key in item}
        for field, item in evidence.items() if guarded.get(field) is not None}
    return guarded


def merge_passes(first, second):
    """Fusion de deux lectures OCR déjà contrôlées : une valeur contredite est abandonnée, jamais choisie."""
    merged = json.loads(json.dumps(first))
    report = merged["verification"]["fields"]
    other = second["verification"]["fields"]
    disputed = []
    groups = [("invoice_number",), ("invoice_date",), ("supplier",), ("customer",), ("currency",), AMOUNTS]
    for group in groups:
        a = [first.get(name) for name in group]
        b = [second.get(name) for name in group]
        if any(x is not None and y is not None and x.casefold() != y.casefold() for x, y in zip(a, b)):
            for name in group:
                if merged.get(name) is not None or second.get(name) is not None:
                    merged[name] = None
                    report[name] = {"status": "withheld", "extracted": None, "reasons": ["ocr_engines_disagree"]}
                    disputed.append(name)
        elif sum(y is not None for y in b) > sum(x is not None for x in a):
            for name in group:
                merged[name] = second.get(name)
                if name in other:
                    report[name] = other[name]
                if name in second.get("evidence", {}):
                    merged["evidence"][name] = second["evidence"][name]
    merged["evidence"] = {name: item for name, item in merged["evidence"].items() if merged.get(name) is not None}
    merged["verification"]["withheld"] = [name for name, entry in report.items() if entry["status"] == "withheld"]
    merged["explanations"] = {
        name: [REASONS.get(code, code) for code in (entry.get("reasons") or ["absent"])]
        for name, entry in report.items() if entry["status"] not in ("accepted", "verified")}
    amounts = [merged.get(name) for name in AMOUNTS]
    merged["amounts_consistent"] = (Decimal(amounts[0]) + Decimal(amounts[1]) == Decimal(amounts[2])
                                    if None not in amounts and merged.get("currency") else None)
    warnings = [item for item in dict.fromkeys(first["warnings"] + second["warnings"])
                if item.startswith(("Incohérence", "Avoir"))]
    warnings += [f"Champ ambigu ou invalide : {name}." for name in merged["verification"]["withheld"]
                 if merged.get(name) is None]
    missing = [name for name in FIELD_NAMES if merged.get(name) is None]
    if missing:
        warnings.append("Champs non détectés ou non fiables : " + ", ".join(missing) + ".")
    merged["warnings"] = list(dict.fromkeys(warnings))
    merged["requires_review"] = bool(merged["warnings"])
    return merged


# Image de FAIBLE résolution (vidéo) et score moyen : EasyOCR n'y a gagné aucun champ (3 documents DEV, 2 captures) et
# coûte environ une minute. Au-delà de LOW_RESOLUTION il lit beaucoup mieux que Tesseract sur photo : toujours lancé.
NO_BENEFIT_BAND = (0.50, 0.80)
LOW_RESOLUTION = 2000   # grand côté, en pixels


def easyocr_has_never_helped(pages, images) -> bool:
    if any(max(image.size) >= LOW_RESOLUTION for image in images.values()):
        return False
    scores = [page["mean_conf"] for page in pages if page["method"] == "tesseract" and page.get("mean_conf")]
    return bool(scores) and NO_BENEFIT_BAND[0] <= min(scores) < NO_BENEFIT_BAND[1]


def printed_amounts(pages):
    """Montants à deux décimales imprimés sur le document, avec leur position : un par mot."""
    found = []
    for page in pages:
        for line in page["lines"]:
            for item in line:
                word = item["text"].translate(structured.ARABIC_DIGITS).strip("*:=|()")
                if re.fullmatch(r"\d{1,3}(?:[ .]?\d{3})*[,.]\d{2}", word):
                    value = structured.parse_money(word)
                    if value is not None:
                        found.append((Decimal(value), page["number"], item["box"]))
    return found


def corroborate_total(guarded, report, pages, taxes, evidence):
    """Total TTC lu mais non recoupé (facture sans HT ni TVA) : il n'est retenu que si DEUX contrôles imprimés
    concordent : le même montant à deux endroits distincts, ET un montant imprimé + les autres taxes = ce total."""
    entry = report.get("total_ttc") or {}
    if guarded.get("total_ttc") is not None or entry.get("reasons") != ["ocr_amount_not_corroborated"] or taxes <= 0:
        return
    total = Decimal(entry["extracted"])
    amounts = printed_amounts(pages)
    places = {(page, round(box[0] / 40), round(box[1] / 40)) for value, page, box in amounts if value == total}
    if len(places) < 2 or not any(value + taxes == total for value, _, _ in amounts if value > 0):
        return
    entry.update(status="accepted", reasons=[], corroboration="printed_twice_and_components")
    guarded["total_ttc"] = entry["extracted"]
    guarded["verification"]["withheld"] = [name for name in guarded["verification"]["withheld"] if name != "total_ttc"]
    guarded["warnings"] = [w for w in guarded["warnings"] if w != "Champ ambigu ou invalide : total_ttc."]


# Dates qui, par leur libellé, ne sont PAS la date de facturation : période de consommation, échéance, passage…
_ANY_DATE = r"(?<![\d/.-])\d{1,2}[/.-]\d{1,2}[/.-]\d{4}(?![\d/.-])"
_EXPLAINED = re.compile(
    r"(?:p[ée]riode|consommation|abonnement|relev[ée])[^\n]{0,60}?(" + _ANY_DATE + r")\s*(?:au|à|a|-|–)\s*(" + _ANY_DATE + r")"
    r"|(?:[ée]ch[ée]ance|limite|payer\s+avant|due|prochain)[^\n]{0,60}?(" + _ANY_DATE + r")", re.IGNORECASE)


def unexplained_dates(text: str) -> set[str]:
    """Dates imprimées qu'aucun libellé n'attribue à autre chose qu'à la facture."""
    explained = {value for match in _EXPLAINED.finditer(text) for value in match.groups() if value}
    return set(re.findall(_ANY_DATE, text)) - explained


OVERRIDABLE = {"ocr_uncorroborated_identifier", "ocr_confusable_character_in_number", "ocr_engines_disagree"}


def _candidates(readings, name):
    """Toutes les lectures d'un champ, avec la zone de chacune (images non tournées : positions exactes)."""
    found = []
    for pages in readings:
        by_number = {page["number"]: page for page in pages}
        for item in structured.observe(pages)["observations"]:
            if item["field"] != name:
                continue
            page = by_number.get(item.get("page"))
            if not item.get("value") or not item.get("value_box") or page is None \
                    or page["method"] == "pymupdf" or page["transform"].get("rotation_deg") \
                    or page["transform"].get("deskew_deg"):
                continue
            value = region_reading.compact(item["value"]) if name == "invoice_number" else item["value"]
            scale = page["transform"].get("scale", 1.0) if page["method"] == "tesseract" else 1.0
            found.append({"value": value, "engine": page["method"], "scale": scale, "item": item, "page": page,
                          "score": item.get("value_confidence") or 0})
    return found


def _parse_identifier(text):
    """La zone peut inclure la fin du libellé (« Invoice No: ») : seule la valeur est comparée."""
    value = region_reading.compact(re.split(r"[:°]", text or "")[-1]).lstrip(">») ")
    return re.sub(r"^[a-z]{1,3}(?=[A-Z])", "", value) or None   # « eDOC26… » : reste du libellé « Invoice »


def _parse_day(text):
    found = re.search(_ANY_DATE, text or "")
    return structured._date(found.group(0), "dmy") if found else None


def confirm_by_region(fields, readings, images, text):
    """CAP.OCR.06 : numéro ambigu ou date douteuse, tranchés par une relecture de la seule zone — ou abstention."""
    report = fields["verification"]["fields"]
    for name, parse in (("invoice_number", _parse_identifier), ("invoice_date", _parse_day)):
        current, reasons = fields.get(name), set((report.get(name) or {}).get("reasons") or [])
        candidates = _candidates(readings, name)
        if name == "invoice_number":
            needed = (region_reading.ambiguous_identifier(current) if current else
                      bool(reasons) and reasons <= OVERRIDABLE
                      and any(region_reading.ambiguous_identifier(c["value"]) for c in candidates))
        else:  # seule la présence d'autres dates, toutes expliquées par leur libellé, justifie une relecture
            needed = (not current and reasons == {"ocr_multiple_dates"} and len(unexplained_dates(text)) == 1)
        if not needed or not candidates:
            continue
        page_reads = {c["value"] for c in candidates}   # ce qui a été lu sur la page entière, par l'un des moteurs
        if name == "invoice_number":   # le libellé peut avoir été mal lu (« Faclure ») : la chaîne, elle, est là
            page_reads |= {region_reading.compact(token["text"]) for pages in readings for page in pages
                           if page["method"] == "easyocr" for line in page["lines"] for token in line}
        seen = {c["value"] for c in candidates}
        agreed = current is not None and seen == {current}
        if agreed and {c["engine"] for c in candidates} >= {"tesseract", "easyocr"}:
            continue                                   # deux moteurs, même valeur, aucune lecture contraire
        best = max(candidates, key=lambda c: (c["engine"] == "tesseract", c["score"]))
        image = images[best["item"]["page"]]
        read = {"tesseract": [], "easyocr": None, "score": 0.0}
        chosen = None
        try:
            read["tesseract"] = region_reading.read_tesseract(image, best["item"]["value_box"], best["scale"], parse)
            if (name == "invoice_number" and agreed and best["score"] >= region_reading.TRUSTED_SCORE
                    and region_reading.stable(read["tesseract"]) == current):
                continue                               # aucune raison de douter : rien n'est changé
            read["easyocr"], read["score"] = region_reading.read_easyocr(image, best["item"]["value_box"],
                                                                         best["scale"], parse)
            chosen = region_reading.decide(read["tesseract"], read["easyocr"], read["score"], page_reads)
        except Exception:
            logger.exception("Relecture de zone en échec : abstention.")
        if chosen and name == "invoice_date" and chosen != (report.get(name) or {}).get("extracted"):
            chosen = None   # la zone ne dit pas la même chose que la page : abstention
        readings_seen = {"page_readings": sorted({f'{c["engine"]} : {c["value"]}' for c in candidates}), "region": read}
        warning = f"Champ ambigu ou invalide : {name}."
        if chosen:
            fields[name] = chosen
            report[name] = {"status": "accepted", "extracted": chosen, "reasons": [],
                            "corroboration": "region_reread", "readings": readings_seen}
            item, page = best["item"], best["page"]
            fields["evidence"][name] = {
                "source": "layout", "page": item["page"], "label": item.get("label"), "where": item.get("where"),
                "label_box": item.get("label_box"), "value_box": item.get("value_box"),
                "confidence": read["score"], "engine": "easyocr", "raw": chosen if name == "invoice_number" else item.get("raw"),
                "label_area": representation.to_source(page, item.get("label_box")),
                "value_area": representation.to_source(page, item.get("value_box")), "kind": "printed", "reread": True}
            fields["verification"]["withheld"] = [n for n in fields["verification"]["withheld"] if n != name]
            fields["warnings"] = [w for w in fields["warnings"] if w != warning]
        else:
            fields[name] = None
            fields["evidence"].pop(name, None)
            report[name] = {"status": "withheld", "extracted": current or (report.get(name) or {}).get("extracted"),
                            "reasons": sorted(reasons) or ["ocr_confusable_character_in_number"],
                            "readings": readings_seen}
            if name not in fields["verification"]["withheld"]:
                fields["verification"]["withheld"].append(name)
            if warning not in fields["warnings"]:
                fields["warnings"].append(warning)
    warnings = [w for w in fields["warnings"] if not w.startswith("Champs non détectés")]
    missing = [n for n in FIELD_NAMES if fields.get(n) is None]
    if missing:
        warnings.append("Champs non détectés ou non fiables : " + ", ".join(missing) + ".")
    fields["warnings"] = warnings
    fields["requires_review"] = bool(warnings)


# Raison sociale écrite en mention légale : « <Nom> SA - Siège social… » (l'émetteur, pas le client).
LEGAL_MENTION = re.compile(r"^(?P<name>[A-ZÀÂÉÈ][\w'&.\- ]{5,90}?\s(?:SARL|S\.A\.R\.L\.|SAS|SA|S\.A\.))(?![\w])"
                           r".{0,16}?(?i:si[eè]ge\s+social|capital\s+social)")


def legal_mention_supplier(pages) -> str | None:
    found = set()
    for page in pages:
        for line in page["lines"]:
            text = representation.line_text(line)
            match = LEGAL_MENTION.search(text)
            if not match:
                continue
            name = " ".join(match.group("name").split())
            words = [t for t in line if t["text"] in name.split()]
            if words and min((t["conf"] if t["conf"] is not None else 1.0) for t in words) >= 0.85:
                found.add(name)
    return found.pop() if len(found) == 1 else None


def insufficient(fields):
    """Lecture OCR à compléter : identifiant, date ou montants absents, ou montants non recoupés.

    Sur un avoir, numéro et montants sont retenus par règle métier : un autre moteur n'y changerait rien.
    """
    required = ("invoice_number", "invoice_date", *AMOUNTS)
    if fields.get("controls", {}).get("credit_note"):
        required = ("invoice_date",)
    return any(fields.get(name) is None for name in required)


def printed_inconsistency(fields, pages, images) -> bool:
    """Vrai seulement si l'écart HT + TVA / TTC est imprimé sur le document, et non une erreur de lecture.

    Exigé : tous les autres champs lus ; la somme des lignes confirme le HT ; les trois montants, relus sur leur zone
    agrandie, sont identiques. Un autre moteur ne peut alors pas rendre ces montants cohérents : inutile de relire
    tout le document. Au moindre doute, la seconde lecture a lieu comme auparavant."""
    report = fields.get("verification", {}).get("fields", {})
    read = {name: (report.get(name) or {}).get("extracted") for name in AMOUNTS}
    if any(read[name] is None or report[name].get("reasons") != ["ocr_amount_amounts_inconsistent"] for name in AMOUNTS):
        return False
    if any(fields.get(name) is None for name in FIELD_NAMES if name not in AMOUNTS):
        return False
    lines_sum = (fields.get("controls") or {}).get("lines_sum") or {}
    if lines_sum.get("calculated") is None or Decimal(lines_sum["calculated"]) != Decimal(read["subtotal_ht"]):
        return False
    words = [{"number": page["number"], "lines": [[{"text": w["text"], "score": w["conf"],
                                                    "area": representation.to_source(page, w["box"])} for w in line]
                                                  for line in page["lines"]]} for page in pages]
    languages = os.environ.get("TESSERACT_LANGS", ocr_engine_service.DEFAULT_LANGS)
    for name in AMOUNTS:
        found = value_location.locate(name, read[name], words)
        if found is None or found["page"] not in images or (found["confidence"] or 0) < CONFIRM_CONFIDENCE:
            return False
        image = images[found["page"]]
        x0, y0, x1, y1 = found["area"]
        height = (y1 - y0) * image.height
        box = (max(0, int(x0 * image.width - height * 0.15)), max(0, int(y0 * image.height - height * 0.35)),
               min(image.width, int(x1 * image.width + height * 0.15) + 1),
               min(image.height, int(y1 * image.height + height * 0.35) + 1))
        if box[2] - box[0] < 2 or box[3] - box[1] < 2:
            return False
        # marge blanche autour du découpage : un trait de tableau au bord ne doit pas être lu comme un « 1 »
        crop = ImageOps.expand(image.crop(box).convert("L"), border=int(height * 0.5), fill=255)
        try:
            again = representation._run_tesseract(crop.resize((crop.width * 3, crop.height * 3), Image.LANCZOS),
                                                  ["-l", languages, "--psm", "7"])
        except (ocr_engine_service.TesseractUnavailable, OSError, ValueError, subprocess.SubprocessError):
            return False
        if value_location.parse_amount(again, len(read[name].partition(".")[2]) or 2) != Decimal(read[name]):
            return False
    return True


def second_reading_useless(fields, pages) -> bool:
    """Vrai quand la première lecture est nette et que ce qui manque tient au document, pas à sa lecture.

    Mesuré sur DEV : avec ces motifs, la seconde lecture n'a jamais ajouté un champ. Elle reste lancée dès qu'un champ
    est simplement « non détecté », qu'une page est moins nette, ou qu'une valeur lue n'est pas localisée."""
    raster = [page for page in pages if page["method"] != "pymupdf"]
    if not raster or any((page.get("mean_conf") or 0) < CLEAN_PAGE for page in raster):
        return False
    report = fields.get("verification", {}).get("fields", {})
    missing = [name for name in FIELD_NAMES if fields.get(name) is None]
    for name in missing:
        reasons = set((report.get(name) or {}).get("reasons") or [])
        if not reasons or not reasons <= DOCUMENT_REASONS:
            return False
    evidence = fields.get("evidence") or {}
    for name in FIELD_NAMES:  # la devise est déduite des montants : pas de zone propre
        if name not in missing and name != "currency" \
                and ((evidence.get(name) or {}).get("confidence") or 0) < ANCHORED_CONFIDENCE:
            return False
    return bool(missing)


# ------------------------------------------------------------------------------------------------- lecture

def _render(page):
    width, height = page.rect.width, page.rect.height
    if not all(math.isfinite(v) and v > 0 for v in (width, height)):
        raise InvalidDocument("Dimensions de page PDF invalides.")
    scale = min(RENDER_DPI / 72, (MAX_IMAGE_DIMENSION - 2) / max(width, height),
                math.sqrt((MAX_IMAGE_PIXELS / 2) / (width * height)))
    pixels = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False)
    check_image_size(pixels.width, pixels.height)
    return Image.frombytes("RGB", (pixels.width, pixels.height), pixels.samples)


def _sources(file_path: Path):
    """Pages : soit une page native déjà lue, soit une image à passer à l'OCR."""
    if file_path.suffix.lower() != ".pdf":
        yield 1, None, None, load_document_image(file_path)
        return
    with pymupdf.open(file_path) as document:
        if document.page_count > MAX_PAGES:
            raise InvalidDocument(f"Plus de {MAX_PAGES} pages : non pris en charge.")
        for index, page in enumerate(document):
            text = page.get_text("text", sort=True).strip()
            if not text or (len(text) < MIN_TEXT_LENGTH and page.get_images()):
                yield index + 1, None, None, _render(page)
            else:
                yield index + 1, representation.native_page(page, index + 1), text, None


def _tesseract(image, number):
    page = representation.tesseract_page(image, number)
    if page["mean_conf"] is None or page["mean_conf"] < 0.6:  # lecture faible : page peut-être tournée
        rotation = representation.detect_orientation(image)
        if rotation:
            turned = representation.tesseract_page(image, number, rotation=rotation)
            if (turned["mean_conf"] or 0) > (page["mean_conf"] or 0):
                return turned
    return page


def _pass(native, images, engine, reason):
    """Une lecture complète du document avec un moteur pour les pages sans texte natif."""
    pages, texts, traces = [], {}, {}
    for number, (page, text) in native.items():
        pages.append(page)
        texts[number] = text
    for number, image in images.items():
        if engine == "tesseract" and reason.get("local"):
            page = representation.tesseract_page(image, number, local=True,
                                                 rotation=reason.get("rotation", {}).get(number, 0))
        elif engine == "tesseract" and reason.get("sparse"):
            page = representation.tesseract_page(image, number, sparse=True, languages=reason.get("languages"),
                                                 rotation=reason.get("rotation", {}).get(number, 0))
        elif engine == "tesseract":
            page = _tesseract(image, number)
        else:
            previous = reason.get("rotation", {}).get(number, 0)
            page = representation.easyocr_page(image, number, rotation=previous)
        pages.append(page)
        texts[number] = representation.page_text(page)
        traces[number] = {"ocr_engine": engine, "ocr_engine_reason": reason["code"],
                          "ocr_policy": ocr_engine_service.policy(), "ocr_engine_version": page["engine_version"]}
    pages.sort(key=lambda page: page["number"])
    return pages, texts, traces


def _evaluate(file_path, pages, texts, ocr_used, timings=None, **options):
    started = time.monotonic()
    text = "\n\n".join(texts[number] for number in sorted(texts) if texts[number])
    raster = [page for page in pages if page["method"] != "pymupdf"]
    if raster:
        table = preview_lines(pages)
    elif file_path.suffix.lower() == ".pdf":
        table = extract_line_items(file_path)  # module natif A1 inchangé
    else:
        table = None
    extracted = time.monotonic()
    fields = analyze_fields(pages, text, ocr_used=ocr_used, table=table, **options)
    validated = time.monotonic()
    if raster:
        table = preview_lines(pages, fields.get("subtotal_ht"))
    if timings is not None:  # « extraction » : lignes ; « validation » : champs et contrôles
        timings["extraction_ms"] = timings.get("extraction_ms", 0) + round(
            (extracted - started + time.monotonic() - validated) * 1000)
        timings["validation_ms"] = timings.get("validation_ms", 0) + round((validated - extracted) * 1000)
    return text, fields, table


def check_engine(file_path: Path, engine: str) -> None:
    """Refus immédiat, sans OCR, d'un moteur inconnu, inutile ou absent."""
    if engine not in ("tesseract", "easyocr"):
        raise EngineNotApplicable("Moteur OCR inconnu.")
    if all(image is None for _, _, _, image in _sources(file_path)):
        raise EngineNotApplicable("Document à texte natif : aucun moteur OCR n'est applicable.")
    if engine == "tesseract" and ocr_engine_service.tesseract_version() is None:
        raise EngineNotApplicable("Tesseract n'est pas installé sur ce serveur.")


UNSUPPORTED_SCRIPT = "Écriture non prise en charge détectée : vérifiez et saisissez à la main les champs concernés."
NON_LATIN = re.compile(r"[\u0370-\u03ff\u0400-\u04ff\u0590-\u06ff\u0750-\u077f\u0900-\u097f\u0e00-\u0e7f\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]")


def unsupported_script(fields, native, images) -> bool:
    """Périmètre V3 : écriture latine (fr, en, de, es). Ailleurs, la personne est prévenue ; rien n'est deviné."""
    letters = "".join(text for _, text in native.values())
    found = len(NON_LATIN.findall(letters))
    if found >= 15 and found >= 0.15 * sum(c.isalpha() for c in letters):
        return True
    if not images or not insufficient(fields):   # une lecture complète n'a pas besoin de ce contrôle
        return False
    return any(representation.detect_script(image) not in (None, "Latin") for image in images.values())


def analyze(file_path: Path, *, engine: str | None = None) -> dict:
    """engine : « tesseract » ou « easyocr » impose ce moteur, sans repli (réextraction explicite)."""
    started = time.monotonic()
    processed_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    timings, readings = {}, []
    native, images = {}, {}
    for number, page, text, image in _sources(file_path):
        if image is None:
            native[number] = (page, text)
        else:
            images[number] = image
    if engine is not None:
        if engine not in ("tesseract", "easyocr"):
            raise EngineNotApplicable("Moteur OCR inconnu.")
        if not images:
            raise EngineNotApplicable("Document à texte natif : aucun moteur OCR n'est applicable.")
        if engine == "tesseract" and ocr_engine_service.tesseract_version() is None:
            raise EngineNotApplicable("Tesseract n'est pas installé sur ce serveur.")
    timings["load_ms"] = round((time.monotonic() - started) * 1000)
    active = engine or ocr_engine_service.policy()
    decisions = []
    if not images:
        pages, texts, traces = _pass(native, images, None, {"code": "native_text"})
        readings.append(pages)
        text, fields, table = _evaluate(file_path, pages, texts, ocr_used=False, timings=timings)
    else:
        available = ocr_engine_service.tesseract_version() is not None
        requested, engine = engine, "easyocr" if active == "easyocr" or not available else "tesseract"
        code = ("requested_engine" if requested else "policy_easyocr" if active == "easyocr" else
                "tesseract_unavailable_fallback" if not available else "primary_engine")
        try:
            pages, texts, traces = _pass(native, images, engine, {"code": code})
        except (ocr_engine_service.TesseractUnavailable, OSError, ValueError) as failure:
            if engine != "tesseract" or requested:
                raise
            logger.warning("Tesseract indisponible (%s) : repli EasyOCR.", type(failure).__name__)
            engine = "easyocr"
            pages, texts, traces = _pass(native, images, engine,
                                         {"code": f"tesseract_failed_fallback:{type(failure).__name__}"})
        readings.append(pages)
        text, fields, table = _evaluate(file_path, pages, texts, ocr_used=True, timings=timings)
        decisions.append({"engine": engine, "reason": code, "insufficient": insufficient(fields)})
        if (engine == "tesseract" and active == "hybrid" and insufficient(fields)
                and not printed_inconsistency(fields, pages, images) and not second_reading_useless(fields, pages)):
            # seconde lecture Tesseract, autre préparation : quelques secondes, avant le repli EasyOCR bien plus lent
            rotation = {page["number"]: page["transform"].get("rotation_deg", 0)
                        for page in pages if page["method"] == "tesseract"}
            try:
                sparse_pages, sparse_texts, sparse_traces = _pass(
                    native, images, "tesseract",
                    {"code": "sparse_second_reading", "rotation": rotation, "sparse": True})
                readings.append(sparse_pages)
                sparse_text, sparse_fields, sparse_table = _evaluate(
                    file_path, sparse_pages, sparse_texts, ocr_used=True, timings=timings)
            except Exception:  # la première lecture ne doit pas être perdue
                logger.exception("Seconde lecture Tesseract en échec : première lecture conservée.")
                decisions.append({"engine": "tesseract", "reason": "sparse_failed"})
            else:
                decisions.append({"engine": "tesseract", "reason": "sparse_second_reading",
                                  "insufficient": insufficient(sparse_fields)})
                merged = merge_passes(fields, sparse_fields)
                found = lambda result: sum(result.get(name) is not None for name in FIELD_NAMES)
                if found(sparse_fields) > found(fields):  # la preuve texte suit la lecture la plus complète
                    pages, texts, traces, text, table = sparse_pages, sparse_texts, sparse_traces, sparse_text, sparse_table
                fields = merged
        # Reflet : troisième préparation, à seuil local, seulement si la lecture reste incomplète.
        if (engine == "tesseract" and active == "hybrid" and insufficient(fields)
                and not printed_inconsistency(fields, pages, images) and not second_reading_useless(fields, pages)):
            rotation = {page["number"]: page["transform"].get("rotation_deg", 0)
                        for page in pages if page["method"] == "tesseract"}
            try:
                local_pages, local_texts, local_traces = _pass(
                    native, images, "tesseract", {"code": "local_threshold_reading", "rotation": rotation, "local": True})
                readings.append(local_pages)
                local_text, local_fields, local_table = _evaluate(
                    file_path, local_pages, local_texts, ocr_used=True, timings=timings)
            except Exception:
                logger.exception("Lecture à seuil local en échec : lecture précédente conservée.")
                decisions.append({"engine": "tesseract", "reason": "local_failed"})
            else:
                decisions.append({"engine": "tesseract", "reason": "local_threshold_reading",
                                  "insufficient": insufficient(local_fields)})
                merged = merge_passes(fields, local_fields)
                found = lambda result: sum(result.get(name) is not None for name in FIELD_NAMES)
                if found(local_fields) > found(fields):
                    pages, texts, traces, text, table = local_pages, local_texts, local_traces, local_text, local_table
                fields = merged
        # Arabe : HORS PÉRIMÈTRE de la V3 (décision du 28/12). La lecture reste activable (OCR_ARABIC=1) : jamais systématique. Seulement si la lecture reste insuffisante, et gardée seulement si la page
        # contient réellement de l'arabe (un document latin n'est donc pas affecté par cette lecture).
        if (engine == "tesseract" and active == "hybrid" and insufficient(fields)
                and os.environ.get("OCR_ARABIC") == "1" and "ara" in ocr_engine_service.tesseract_languages()
                and not printed_inconsistency(fields, pages, images) and not second_reading_useless(fields, pages)):
            rotation = {page["number"]: page["transform"].get("rotation_deg", 0)
                        for page in pages if page["method"] == "tesseract"}
            try:
                arabic_pages, arabic_texts, arabic_traces = _pass(
                    native, images, "tesseract", {"code": "arabic_reading", "rotation": rotation, "sparse": True,
                                                  "languages": representation.ARABIC_LANGUAGES})
                if sum(len(ARABIC_WORD.findall(text)) for text in arabic_texts.values()) < MIN_ARABIC_WORDS:
                    decisions.append({"engine": "tesseract", "reason": "arabic_not_present"})
                else:
                    readings.append(arabic_pages)
                    arabic_text, arabic_fields, arabic_table = _evaluate(
                        file_path, arabic_pages, arabic_texts, ocr_used=True, timings=timings)
                    decisions.append({"engine": "tesseract", "reason": "arabic_reading",
                                      "insufficient": insufficient(arabic_fields)})
                    merged = merge_passes(fields, arabic_fields)
                    found = lambda result: sum(result.get(name) is not None for name in FIELD_NAMES)
                    if found(arabic_fields) > found(fields):
                        pages, texts, traces = arabic_pages, arabic_texts, arabic_traces
                        text, table = arabic_text, arabic_table
                    fields = merged
            except Exception:
                logger.exception("Lecture arabe en échec : lecture précédente conservée.")
                decisions.append({"engine": "tesseract", "reason": "arabic_failed"})
        confirmed_gap = (engine == "tesseract" and active == "hybrid" and insufficient(fields)
                         and printed_inconsistency(fields, pages, images))
        unhelpful = (not confirmed_gap and engine == "tesseract" and active == "hybrid" and insufficient(fields)
                     and second_reading_useless(fields, pages))
        if confirmed_gap or unhelpful:  # une relecture complète n'apporterait rien
            decisions.append({"engine": "tesseract", "reason": "printed_inconsistency_confirmed" if confirmed_gap
                              else "second_reading_would_not_help"})
        elif (engine == "tesseract" and active == "hybrid" and insufficient(fields)
                and easyocr_has_never_helped(readings[0], images)):
            decisions.append({"engine": "tesseract", "reason": "second_engine_no_measured_benefit"})
        elif engine == "tesseract" and active == "hybrid" and insufficient(fields):
            rotation = {page["number"]: page["transform"].get("rotation_deg", 0)
                        for page in pages if page["method"] == "tesseract"}
            try:
                other_pages, other_texts, other_traces = _pass(
                    native, images, "easyocr", {"code": "fallback_insufficient_first_reading", "rotation": rotation})
                readings.append(other_pages)
                other_text, other_fields, other_table = _evaluate(
                    file_path, other_pages, other_texts, ocr_used=True, timings=timings)
            except Exception:  # le repli ne doit pas faire perdre la première lecture
                logger.exception("Repli EasyOCR en échec : première lecture conservée.")
                decisions.append({"engine": "easyocr", "reason": "fallback_failed"})
            else:
                decisions.append({"engine": "easyocr", "reason": "fallback_insufficient_first_reading",
                                  "insufficient": insufficient(other_fields)})
                numbers = [result["verification"]["fields"]["invoice_number"].get("extracted")
                           for result in (fields, other_fields)]
                if numbers[0] and numbers[0] == numbers[1]:  # même numéro lu par deux moteurs indépendants
                    confirmed = {"identifier_confirmed": (numbers[0],)}
                    fields = _evaluate(file_path, pages, texts, ocr_used=True, **confirmed)[1]
                    other_fields = _evaluate(file_path, other_pages, other_texts, ocr_used=True, **confirmed)[1]
                merged = merge_passes(fields, other_fields)
                found = lambda result: sum(result.get(name) is not None for name in FIELD_NAMES)
                if found(other_fields) > found(fields):  # la preuve texte suit la lecture la plus complète
                    pages, texts, traces, text, table = other_pages, other_texts, other_traces, other_text, other_table
                fields = merged
    if unsupported_script(fields, native, images):
        fields["warnings"] = [*fields["warnings"], UNSUPPORTED_SCRIPT]
        fields["requires_review"] = True
    if images and engine == "tesseract" and active == "hybrid":
        confirmation = time.monotonic()
        confirm_by_region(fields, readings, images, "\n".join(
            representation.page_text(page) for read in readings for page in read))
        timings["region_ms"] = round((time.monotonic() - confirmation) * 1000)
    # chaque tentative OCR reste consultable : moteur, motif, score natif, champs trouvés
    attempts = []
    for read, decision in zip(readings, [d for d in decisions if "insufficient" in d]):
        scores = [p["mean_conf"] for p in read if p.get("mean_conf") is not None]
        languages = sorted({p.get("transform", {}).get("languages") for p in read} - {None})
        attempts.append({**decision, "languages": ", ".join(languages) or None,
                         "mean_score": round(min(scores), 3) if scores else None,
                         "characters": sum(len(representation.page_text(p)) for p in read)})
    described = []
    for page in pages:
        entry = {"page_number": page["number"], "method": page["method"], "text": texts[page["number"]]}
        entry.update(traces.get(page["number"], {}))
        described.append(entry)
    extraction = {"page_count": len(pages), "ocr_pages": len(images), "extraction_mode": "hybrid", "text": text,
                  "pages": described}
    for key in ("preprocessing_ms", "ocr_ms"):  # toutes les lectures, repli compris
        measured = [page["timings"][key] for read in readings for page in read if key in page.get("timings", {})]
        if measured:
            timings[key] = sum(measured)
    meta = {"pipeline_version": PIPELINE_VERSION, "duration_ms": round((time.monotonic() - started) * 1000),
            "processed_at": processed_at, "timings": timings,
            "decisions": decisions, "attempts": attempts, "representation": pages}
    return {"extraction": extraction, "fields": fields, "table": table, "analysis": meta}


# ------------------------------------------------------------------------------------------------- cache

def analyze_cached(file_path: Path, cache_dir: Path | None) -> dict:
    """Résultat mémorisé par empreinte du fichier, version de la chaîne et politique : consulter ne relance rien."""
    if cache_dir is None:
        return analyze(file_path)
    with file_path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    target = cache_dir / f"{digest}-{PIPELINE_VERSION}-{ocr_engine_service.policy()}.json"
    try:
        cached = json.loads(target.read_text(encoding="utf-8"))
        cached["analysis"]["from_cache"] = True
        return cached
    except (OSError, ValueError, KeyError):
        pass
    result = analyze(file_path)
    temporary = None
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=cache_dir, suffix=".tmp")
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, separators=(",", ":"))
        os.replace(temporary, target)
    except (OSError, TypeError):
        logger.warning("Analyse non mémorisée : écriture du cache impossible.")
        if temporary:
            Path(temporary).unlink(missing_ok=True)
    return result
