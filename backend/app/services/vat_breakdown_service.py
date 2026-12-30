"""DOC.15 — ventilation de la TVA par taux, à partir des seules lignes imprimées (calculs en Decimal).

Rien n'est corrigé : les valeurs imprimées restent telles quelles, les valeurs calculées sont étiquetées, et une
ligne ambiguë ne produit aucune conclusion.
"""

import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal

from backend.app.core import business_rules, money
from backend.app.services.value_location import parse_amount

RATE = re.compile(r"(\d{1,2}(?:[.,]\d{1,2})?)\s*%")
def _amount_pattern(places: int):
    return re.compile(r"(?<![\d.,])-?\d{1,3}(?:(?:[ \u00a0\u202f]\d{3})+|(?:[.,]\d{3})+|\d*)[.,]\d{%d}(?![\d%%])" % places)


VAT = re.compile(r"\b(t\.?v\.?a\.?|vat|tax)\b")
BASE = re.compile(r"\b(base|assiette|taxable|montant h\.?t)\b")
EXEMPT = re.compile(r"exonere|exoneration|vat exempt|tax exempt|hors champ|tva non applicable|autoliquidation")
DISCOUNT = re.compile(r"\b(remise|rabais|escompte|discount)\b")
FEES = re.compile(r"\b(frais|shipping|freight)\b")
SUMMARY_HEADER = re.compile(r"(?=.*\b(taux|rate)\b)(?=.*\b(base|assiette|ht)\b)(?=.*\b(tva|vat|tax)\b)")
TOTAL_LINE = re.compile(r"\btotal\b")


def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


def read_lines(lines: list[str], places: int = 2) -> dict:
    """Bases, montants de TVA, exonération, remise et frais lus ; les valeurs contradictoires sont signalées."""
    bases: dict[Decimal, set] = {}
    vats: dict[Decimal, set] = {}
    exempt, discount, fees = set(), set(), set()
    summary = False
    pattern = _amount_pattern(places)
    read = lambda text: parse_amount(text, places)
    for line in lines:
        folded = _fold(line).translate(money.DIGITS)
        if SUMMARY_HEADER.search(folded):
            summary = True
            continue
        rates = [Decimal(value.replace(",", ".")) for value in RATE.findall(folded)]
        amounts = [value for value in (read(m) for m in pattern.findall(RATE.sub(" ", folded))) if value is not None]
        if not amounts:
            continue
        if len(rates) > 1 and len(set(rates)) == 1 and len(amounts) == len(rates) and BASE.search(folded) \
                and VAT.search(folded):
            # deux colonnes côte à côte (« Base HT 20 % : x   TVA 20 % : y ») : chaque montant va au libellé qui le précède
            labels = sorted([(m.start(), bases) for m in BASE.finditer(folded)] + [(m.start(), vats) for m in VAT.finditer(folded)],
                            key=lambda item: item[0])
            for found in pattern.finditer(RATE.sub(lambda m: " " * len(m[0]), folded)):
                value = read(found[0])
                before = [target for start, target in labels if start < found.start()]
                if value is not None and before:
                    before[-1].setdefault(rates[0], set()).add(value)
            continue
        if DISCOUNT.search(folded):
            discount.add(abs(amounts[-1]))
        elif EXEMPT.search(folded) or (rates == [Decimal(0)]):
            exempt.add(amounts[0])
        elif len(rates) != 1:
            if FEES.search(folded):
                fees.add(amounts[-1])
        elif summary and folded.lstrip().startswith(tuple("0123456789")) and len(amounts) in (2, 3):
            bases.setdefault(rates[0], set()).add(amounts[0])
            vats.setdefault(rates[0], set()).add(amounts[1])
        elif VAT.search(folded) and not TOTAL_LINE.search(folded):
            if BASE.search(folded) or re.search(r"\bsur\b|\bon\b", folded):
                if len(amounts) >= 2:  # « TVA 20 % sur 1 000,00 : 200,00 »
                    bases.setdefault(rates[0], set()).add(amounts[0])
                    vats.setdefault(rates[0], set()).add(amounts[-1])
            elif len(amounts) == 1:
                vats.setdefault(rates[0], set()).add(amounts[0])
        elif BASE.search(folded) and len(amounts) == 1:
            bases.setdefault(rates[0], set()).add(amounts[0])
    only = lambda values: next(iter(values)) if len(values) == 1 else None
    return {"bases": {rate: only(v) for rate, v in bases.items()}, "vats": {rate: only(v) for rate, v in vats.items()},
            "ambiguous": sorted({rate for group in (bases, vats) for rate, v in group.items() if len(v) > 1}),
            "exempt_base": only(exempt), "discount": only(discount), "fees": only(fees)}


def _decimal(value) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def breakdown(lines: list[str], *, subtotal_ht=None, vat_amount=None, total_ttc=None, currency=None) -> dict | None:
    """None : aucune ventilation à contrôler. `subtotal_ht`, `vat_amount`, `total_ttc` : valeurs LUES.

    Devise sans décimales : non contrôlée (des entiers se confondraient avec des quantités)."""
    places = money.minor_units(currency)
    if not places:
        return None
    read = read_lines(lines, places)
    rates = sorted({*read["bases"], *read["vats"]})
    if not rates and read["exempt_base"] is None:
        return None
    ht, total_vat, ttc = _decimal(subtotal_ht), _decimal(vat_amount), _decimal(total_ttc)
    discount, fees, exempt = read["discount"], read["fees"], read["exempt_base"]
    taxable = None if ht is None else ht - (discount or 0)
    rows = []
    for rate in rates:
        base, vat, source = read["bases"].get(rate), read["vats"].get(rate), "printed"
        if base is None and len(rates) == 1 and exempt is None and taxable is not None and rate not in read["ambiguous"]:
            base, source = taxable, "computed"
        expected = None if base is None else (base * rate / 100).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)
        if rate in read["ambiguous"] or vat is None or base is None:
            status, gap = "incomplete", None
        else:
            gap = vat - expected
            status = "ok" if abs(gap) <= business_rules.tolerance("vat_amount", currency, expected) else "mismatch"
        rows.append({"rate": str(rate), "base": None if base is None else str(base), "base_source": source,
                     "vat": None if vat is None else str(vat), "expected_vat": None if expected is None else str(expected),
                     "gap": None if gap is None else str(gap), "status": status})
    checks = []

    def check(label, printed, computed):
        if printed is not None:
            checks.append({"label": label, "printed": str(printed), "computed": str(computed),
                           "gap": str(printed - computed),
                           "ok": abs(printed - computed) <= business_rules.tolerance("vat_amount", currency, computed)})

    complete = bool(rows) and all(row["status"] != "incomplete" for row in rows)
    if complete:
        bases = sum(Decimal(row["base"]) for row in rows) + (exempt or 0)
        vats = sum(Decimal(row["vat"]) for row in rows)
        if len(rows) > 1 or exempt is not None:
            # la remise peut précéder ou suivre le total HT imprimé : les deux présentations sont admises
            check("Somme des bases = total HT", ht if ht is None or bases == ht else taxable, bases)
            check("Somme des TVA = total TVA", total_vat, vats)
        if ht is not None:
            check("HT − remise + TVA + frais = TTC", ttc, (bases if bases == ht else taxable) + vats + (fees or 0))
    failed = any(row["status"] == "mismatch" for row in rows) or any(not item["ok"] for item in checks)
    return {"rates": rows, "exempt_base": None if exempt is None else str(exempt),
            "discount": None if discount is None else str(discount), "fees": None if fees is None else str(fees),
            "computed_vat_total": str(sum(Decimal(row["vat"]) for row in rows)) if complete else None,
            "checks": checks, "status": "mismatch" if failed else "ok" if complete else "partial"}
