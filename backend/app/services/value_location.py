"""Retrouver une valeur dans les mots réellement lus (et leurs positions). Rien n'est inventé : sans correspondance
exacte et non ambiguë, aucune zone n'est rendue."""

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from backend.app.core import money

AMOUNTS = ("subtotal_ht", "vat_amount", "total_ttc")
# Mots qui désignent la ligne d'un montant : départagent deux montants identiques (une ligne d'article et le total).
LINE_HINTS = {"subtotal_ht": r"\b(h\.?t\.?|hors taxes?|sous.?total|subtotal|net)\b", "vat_amount": r"\b(tva|vat|tax|taxe)\b",
              "total_ttc": r"\b(t\.?t\.?c\.?|total|à payer|a payer|amount due)\b"}
CURRENCY_TOKENS = {code: (code.casefold(), *(mark.casefold() for mark, other in money.ALIASES.items() if other == code))
                   for code in money.MINOR_UNITS}
CURRENCY_TOKENS["USD"] += ("$",)


def parse_amount(text: str, places: int = 2) -> Decimal | None:
    """« 8 800,54 », « 8.800,54 », « 8,800.54 » ; « places » décimales exigées (3 pour le dinar tunisien)."""
    text = money.normalize_number(text).replace(money.ARABIC_DECIMAL, ".")
    compact = re.sub(r"\s|[^0-9.,\-]", "", text)
    match = re.fullmatch(r"(-?)((?:\d+[.,])*\d+)[.,](\d{%d})" % places, compact)
    if not match:
        return None
    try:
        return Decimal(match[1] + re.sub(r"[.,]", "", match[2]) + "." + match[3])
    except InvalidOperation:
        return None


def _writes(text: str, value: str, expected: Decimal) -> bool:
    places = len(value.partition(".")[2])
    if places:
        return parse_amount(text, places) == expected
    # Devise sans décimales : un entier court se confondrait avec une quantité, seuls les milliers sont localisés.
    reading = money.read_number(re.sub(r"[^0-9.,\s]", "", money.normalize_number(text)))
    return expected >= 1000 and expected in (reading.value, *(reading.candidates or {}).values())


def _date_forms(value: str) -> set[str]:
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return {value}
    return {value, *(day.strftime(f"%d{s}%m{s}%Y") for s in "/-.")}


def _matches(field: str, value: str, words: list[dict]):
    """Suites de mots contigus d'une ligne qui écrivent la valeur."""
    texts = [word["text"] for word in words]
    if field in AMOUNTS:
        try:
            expected = Decimal(value)
        except InvalidOperation:
            return
        for start in range(len(texts)):
            if not any(c.isdigit() for c in texts[start]):
                continue
            for end in range(start + 1, min(len(texts), start + 4) + 1):
                group = texts[start:end]
                # un séparateur de milliers lu comme une espace : groupes de trois chiffres après le premier
                if len(group) > 1 and not all(re.match(r"\d{3}(\D|$)", part) for part in group[1:]):
                    break
                if _writes("".join(group), value, expected) and any(c.isdigit() for c in group[-1]):
                    yield start, end
    elif field == "currency":
        for index, text in enumerate(texts):
            if text.strip("().,:;").casefold() in CURRENCY_TOKENS.get(value, (value.casefold(),)):
                yield index, index + 1
    else:
        wanted = {re.sub(r"\s+", " ", form).casefold() for form in
                  (_date_forms(value) if field == "invoice_date" else {value})}
        for start in range(len(texts)):
            if not texts[start].strip(" :;,|"):  # un « : » isolé n'appartient pas à la valeur
                continue
            for end in range(start + 1, len(texts) + 1):
                joined = " ".join(texts[start:end]).casefold()
                if joined.strip(" :;,|") in wanted:
                    yield start, end
                    break
                if len(joined) > max(map(len, wanted)) + 4:
                    break


def locate(field: str, value: str | None, pages: list[dict]) -> dict | None:
    """pages : [{number, lines: [[{text, score, area}]]}] ; rend page, zone, texte lu et ligne imprimée."""
    if not value:
        return None
    found = []
    for page in pages:
        for words in page.get("lines") or []:
            line = " ".join(word["text"] for word in words)
            for start, end in _matches(field, value, words):
                found.append((page["number"], line, words[start:end]))
    if field in LINE_HINTS:
        hinted = [item for item in found if re.search(LINE_HINTS[field], item[1], re.I)]
        if field == "total_ttc" and len(hinted) > 1:  # « Total HT » contient « total » : préférer la ligne TTC
            hinted = [i for i in hinted if not re.search(LINE_HINTS["subtotal_ht"], i[1], re.I)] or hinted
        if not hinted and len(found) != 1:
            return None
        found = hinted or found
    elif field == "currency":
        total = [item for item in found if re.search(LINE_HINTS["total_ttc"], item[1], re.I)]
        found = total or found
    if not found:
        return None
    number, line, words = found[-1] if field in (*AMOUNTS, "currency") else found[0]
    areas = [word["area"] for word in words if word.get("area")]
    if not areas:
        return None
    scores = [word["score"] for word in words if word.get("score") is not None]
    return {"page": number, "raw": " ".join(word["text"] for word in words), "line": line,
            "area": [min(a[0] for a in areas), min(a[1] for a in areas), max(a[2] for a in areas), max(a[3] for a in areas)],
            "confidence": round(min(scores), 3) if scores else None, "occurrences": len(found)}
