"""Référentiel unique des devises (ISO 4217) et lecture des nombres écrits (fonctions pures, Decimal seulement).

- Codes et décimales : backend/app/core/iso4217.json, généré depuis la liste officielle SIX (date dans le fichier).
- Un symbole partagé par plusieurs devises ($, ¥, kr, FCFA…) n'est jamais attribué sans preuve dans le document.
- Un nombre lisible de deux façons (« 1,234 ») n'est tranché que si le document prouve sa convention.
- Aucune conversion de devise, aucun arrondi silencieux d'une valeur lue.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

_TABLE = json.loads(Path(__file__).with_name("iso4217.json").read_text(encoding="utf-8"))
MINOR_UNITS: dict[str, int] = _TABLE["minor_units"]
PUBLISHED: str = _TABLE["published"]
DEFAULT_MINOR_UNITS = 2            # devise inconnue : précision usuelle, jamais utilisée pour supprimer des chiffres
MONEY_SCALE = max(MINOR_UNITS.values())   # 4 (CLF, UYW) : échelle de stockage des montants
UNIT_PRICE_SCALE = 6               # prix unitaires et quantités : plus fins que la devise (carburant, énergie)


def is_currency(code) -> bool:
    return isinstance(code, str) and code in MINOR_UNITS


def minor_units(code) -> int:
    return MINOR_UNITS.get(code, DEFAULT_MINOR_UNITS)


def quantum(code) -> Decimal:
    return Decimal(1).scaleb(-minor_units(code))


def round_money(value: Decimal, code) -> Decimal:
    """Arrondi commercial à la précision de la devise : réservé aux valeurs CALCULÉES."""
    return value.quantize(quantum(code), rounding=ROUND_HALF_UP)


def significant_decimals(value: Decimal) -> int:
    """Décimales utiles : « 12.5000 » en a une."""
    return max(0, -value.normalize().as_tuple().exponent)


def fits(value: Decimal, code) -> bool:
    """La valeur est exprimable dans la devise ; devise inconnue : dans le stockage."""
    return significant_decimals(value) <= (minor_units(code) if is_currency(code) else MONEY_SCALE)


def amount_text(value, code=None) -> str | None:
    """Montant en chaîne décimale, à la précision de la devise (deux décimales au moins quand elle en a) sans
    jamais retirer un chiffre significatif."""
    if value is None:
        return None
    value = Decimal(value)
    units = minor_units(code) if is_currency(code) else DEFAULT_MINOR_UNITS
    places = max(units, significant_decimals(value))
    return format(value.quantize(Decimal(1).scaleb(-places)), "f")


# --- Marques de devise ------------------------------------------------------------------------------------

_DOLLARS = {"US$": "USD", "CA$": "CAD", "C$": "CAD", "AU$": "AUD", "A$": "AUD", "NZ$": "NZD", "HK$": "HKD",
            "S$": "SGD", "R$": "BRL", "MX$": "MXN", "N$": "NAD"}
# Écritures non ambiguës (comparées sans tenir compte de la casse).
ALIASES = {
    **_DOLLARS,
    "€": "EUR", "EURO": "EUR", "EUROS": "EUR", "£": "GBP", "₹": "INR", "₺": "TRY", "₩": "KRW", "₫": "VND",
    "₦": "NGN", "₪": "ILS", "₱": "PHP", "₴": "UAH", "₸": "KZT", "₮": "MNT", "₭": "LAK", "₵": "GHS", "₲": "PYG",
    "৳": "BDT", "฿": "THB", "ZŁ": "PLN", "KČ": "CZK", "SFR": "CHF",
    "DH": "MAD", "DHS": "MAD", "DIRHAM": "MAD", "DIRHAMS": "MAD", "DT": "TND",
    "درهم": "MAD", "د.م": "MAD", "د.م.": "MAD", "د.ت": "TND", "د.ت.": "TND", "دج": "DZD",
    "د.إ": "AED", "د.إ.": "AED", "ر.س": "SAR", "ر.س.": "SAR",
}
_EMIRATI = "AED"
_DOLLAR_FAMILY = tuple(sorted({"USD", "CAD", "AUD", "NZD", "HKD", "SGD", "MXN", "ARS", "CLP", "COP", "TWD", "BRL",
                               "BSD", "BBD", "BZD", "BMD", "KYD", "XCD", "FJD", "GYD", "JMD", "LRD", "NAD", "SBD",
                               "SRD", "TTD", "BND"}))
AMBIGUOUS = {
    "$": _DOLLAR_FAMILY,
    "¥": ("CNY", "JPY"),
    "KR": ("DKK", "ISK", "NOK", "SEK"),
    "FCFA": ("XAF", "XOF"), "F CFA": ("XAF", "XOF"), "CFA": ("XAF", "XOF"),
    "ريال": ("OMR", "QAR", "SAR", "YER", "IRR"),
    "دينار": ("BHD", "DZD", "IQD", "JOD", "KWD", "LYD", "TND"),
}
# Un code ISO est souvent aussi un mot ou une abréviation (« MNT » montant, « KGS » kilogrammes, « CFA », « SFR »).
# Seules les devises établies valent PARTOUT dans le texte ; les autres codes ne comptent que collés à un montant,
# et ceux qui sont des abréviations courantes seulement après le mot « devise ».
EVERYWHERE = frozenset("EUR MAD USD GBP CHF CAD AUD NZD JPY CNY XOF XAF TND DZD ZAR NAD ZMW BWP".split())
KEYWORD_ONLY = frozenset("CRC GIP KGS MNT SVC".split())
_ISO_EVERYWHERE = "|".join(sorted(EVERYWHERE))
_ISO_BY_AMOUNT = "|".join(sorted(set(MINOR_UNITS) - EVERYWHERE - KEYWORD_ONLY))
_AMBIGUOUS_WORDS = ("SFR", "CFA", "KR")   # « SFR », « CFA » : noms courants ; seulement collés à un montant
_ISO_ANY = "|".join(sorted(MINOR_UNITS))
# Codes reconnus à côté d'un montant quelle que soit la casse ; les autres doivent être en majuscules.
_ISO_ANY_CASE = "eur|mad|usd|gbp|zar|nad|chf|cad|aud|nzd|jpy|cny|xof|xaf|tnd|dzd"


def _alternation(words) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


_LETTER = r"[^\W\d_]"
_SYMBOL_MARKS = [key for key in (*ALIASES, *AMBIGUOUS) if not key[0].isalpha()] + list(_DOLLARS)
_WORD_MARKS = [key for key in (*ALIASES, *AMBIGUOUS) if key[0].isalpha() and key not in _DOLLARS and key != "DT"]
_EMIRATES = r"(?:des[ \t]+[ée]mirats|[ée]mirati|UAE)"
_WORDS = (rf"dirhams?(?=[ \t]+{_EMIRATES})(?:[ \t]+{_EMIRATES}(?:[ \t]+arabes[ \t]+unis)?)?|"
          + _alternation(_WORD_MARKS))
_WORDS_ANYWHERE = (rf"dirhams?(?=[ \t]+{_EMIRATES})(?:[ \t]+{_EMIRATES}(?:[ \t]+arabes[ \t]+unis)?)?|"
                   + _alternation(set(_WORD_MARKS) - {"SFR", "CFA", "KR"}))
_WORD = rf"(?<!{_LETTER})(?i:{_WORDS})(?!{_LETTER})"
_SYMBOL = rf"(?:(?<![A-Za-z])(?i:{_alternation(_DOLLARS)})|{_alternation(set(_SYMBOL_MARKS) - set(_DOLLARS))})"
_DT = r"(?<=\d)[ \t]?DT(?![A-Za-z])"
# Marque adjacente à un montant (tous les codes, casse libre) et preuve à l'échelle du document (codes en majuscules).
MARK = re.compile(rf"{_DT}|{_SYMBOL}|{_WORD}|(?<!{_LETTER})(?:{_ISO_ANY}|(?i:{_ISO_ANY_CASE}))(?!{_LETTER})")
# Montant écrit comme de l'argent : décimales ou milliers groupés (« 25 KGS » ou « 3 ALL » n'en sont pas).
_MONEY_AFTER = r"(?=[ \t]?\d{1,3}(?:[ \u00a0\u202f.,'’]?\d{3})*[.,]\d{2,3}(?!\d)|[ \t]?\d{1,3}(?:[ \u00a0\u202f.,]\d{3})+(?!\d))"
_MONEY_BEFORE = r"(?:(?<=[.,]\d\d)|(?<=[.,]\d\d\d)|(?<=\d[ \u00a0\u202f]\d\d\d))"
_ADJACENT = rf"(?:{_ISO_BY_AMOUNT}|(?i:{'|'.join(_AMBIGUOUS_WORDS)}))"
_EVIDENCE_WORDS = rf"(?<!{_LETTER})(?i:{_WORDS_ANYWHERE})(?!{_LETTER})"
_EVIDENCE = re.compile(
    rf"{_DT}|{_SYMBOL}|{_EVIDENCE_WORDS}|(?<!{_LETTER})(?:{_ISO_EVERYWHERE})(?!{_LETTER})"
    rf"|(?<=\d)[ \t]?(?i:{_ISO_ANY_CASE})(?!{_LETTER})"
    rf"|(?<!{_LETTER})(?:{_ADJACENT}){_MONEY_AFTER}"
    rf"|{_MONEY_BEFORE}[ \t]?{_ADJACENT}(?!{_LETTER})"
    rf"|(?i:devise|currency|w[äa]hrung|moneda|monnaie)[ \t]*:?[ \t]*(?:{'|'.join(sorted(MINOR_UNITS))})(?!{_LETTER})")
_KEYWORD = re.compile(r"(?i)^(?:devise|currency|w[äa]hrung|moneda|monnaie)[ \t]*:?[ \t]*")


def mark_code(mark: str) -> str:
    """Code ISO d'une marque, ou le symbole ambigu lui-même."""
    text = " ".join(mark.split())
    upper = text.upper()
    if upper.startswith("DIRHAM") and len(upper.split()) > 1:
        return _EMIRATI
    if upper in AMBIGUOUS:
        return "F CFA" if "CFA" in upper else upper.lower() if upper == "KR" else text
    return ALIASES.get(upper, upper)


def candidates(symbol: str) -> tuple[str, ...]:
    return AMBIGUOUS.get(symbol.upper() if symbol != "ريال" else symbol, ())


def currency_evidence(text: str, *, us_address: bool = False) -> list[str]:
    """Devises écrites dans le texte : codes établis, plus les symboles ambigus que rien ne permet de trancher.

    Un symbole ambigu est levé par UNE seule devise compatible écrite ailleurs ; « $ » vaut aussi USD quand le
    document porte une adresse américaine."""
    found = {mark_code(_KEYWORD.sub("", match.group())) for match in _EVIDENCE.finditer(text or "")}
    codes = {item for item in found if item in MINOR_UNITS}
    unresolved = set()
    for symbol in found - codes:
        compatible = codes & set(candidates(symbol))
        if symbol == "$" and us_address and not compatible:
            codes.add("USD")
        elif len(compatible) != 1:
            unresolved.add(symbol)
    return sorted(codes | unresolved)


def document_currency(text: str, *, us_address: bool = False) -> str | None:
    """La devise du document si elle est unique et établie, sinon None."""
    found = currency_evidence(text, us_address=us_address)
    return found[0] if len(found) == 1 and found[0] in MINOR_UNITS else None


# --- Nombres ----------------------------------------------------------------------------------------------

ARABIC_DECIMAL, ARABIC_THOUSANDS = "\u066b", "\u066c"
DIGITS = {**{0x0660 + i: str(i) for i in range(10)}, **{0x06F0 + i: str(i) for i in range(10)}}
_SPACES = re.compile(r"[\s\u00a0\u2000-\u200a\u202f\u205f\u3000]+")
_APOSTROPHE = re.compile(r"(?<=\d)['\u2019\u02bc](?=\d{3}(?!\d))")
_INDIAN = re.compile(r"[+-]?\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d+)?")


@dataclass
class Reading:
    raw: str
    value: Decimal | None = None
    vote: str | None = None
    candidates: dict | None = None
    valid: bool = True


def normalize_number(text: str) -> str:
    """Chiffres arabo-indiens, espaces de tous types, apostrophes de milliers et groupement indien ramenés à une
    écriture commune. Les séparateurs « . » et « , » ne sont pas réinterprétés ici."""
    text = _SPACES.sub(" ", text.translate(DIGITS)).strip()
    text = _APOSTROPHE.sub("", text)
    text = text.replace(ARABIC_THOUSANDS, " ")
    if ARABIC_DECIMAL in text:   # séparateur décimal arabe : sans ambiguïté
        text = text.replace(" ", "").replace(ARABIC_DECIMAL, "\u066b")
    if _INDIAN.fullmatch(text):
        text = text.replace(",", "")
    return text


def read_number(text: str) -> Reading:
    text = normalize_number(text)
    sign = "-" if text.startswith("-") else ""
    digits = text[1:] if text[:1] in "+-" else text
    if not digits[:1].isdigit():
        return Reading(text, valid=False)
    if re.fullmatch(r"\d+", digits):
        return Reading(text, Decimal(sign + digits))
    arabic = re.fullmatch(r"(\d+)\u066b(\d+)", digits)
    if arabic:
        return Reading(text, Decimal(f"{sign}{arabic[1]}.{arabic[2]}"))
    single = re.fullmatch(r"(\d+)([.,])(\d+)", digits)
    if single:
        head, sep, tail = single.groups()
        as_decimal = Decimal(f"{sign}{head}.{tail}")
        as_thousands = Decimal(sign + head + tail)
        if len(tail) == 3 and len(head) <= 3 and not head.startswith("0"):
            # « 1,234 » : 1,234 (fr) ou 1234 (en) ; « 1.234 » : 1234 (fr) ou 1.234 (en).
            fr, en = (as_decimal, as_thousands) if sep == "," else (as_thousands, as_decimal)
            return Reading(text, candidates={"fr": fr, "en": en})
        return Reading(text, as_decimal, "fr" if sep == "," else "en")
    grouped = re.fullmatch(r"(\d{1,3}(?: \d{3})+)(?:([.,])(\d+))?", digits)
    if grouped:
        whole, sep, tail = grouped.groups()
        value = whole.replace(" ", "") + (f".{tail}" if tail else "")
        return Reading(text, Decimal(sign + value), {",": "fr", ".": "en"}.get(sep))
    for pattern, thousands, decimal, vote in ((r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", ".", ",", "fr"),
                                              (r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", ",", ".", "en")):
        if re.fullmatch(pattern, digits):
            return Reading(text, Decimal(sign + digits.replace(thousands, "").replace(decimal, ".")), vote)
    return Reading(text, valid=False)


def number_format(readings) -> str:
    votes = {r.vote for r in readings if r.vote}
    if votes == {"fr"}:
        return "fr"
    if votes == {"en"}:
        return "en"
    return "mixed" if votes else "unknown"


def resolve(reading: Reading | None, fmt: str) -> Reading | None:
    if reading is None or reading.candidates is None:
        return reading
    if fmt in ("fr", "en"):
        reading.value = reading.candidates[fmt]
    return reading


_PRINTED = re.compile(r"(?<![\w.,/-])\d[\d., '\u2019\u00a0\u202f\u066b\u066c]*\d(?![\w/-])")


def document_number_style(text: str) -> str:
    """Convention prouvée par les nombres du texte qui ne se lisent que d'une façon (dates exclues)."""
    text = re.sub(r"\d{1,4}[/.-]\d{1,2}[/.-]\d{2,4}", " ", text.translate(DIGITS))
    return number_format([read_number(match.group()) for match in _PRINTED.finditer(text)])


def read_amount(value: str, currency=None, style: str = "unknown") -> tuple[Decimal | None, str | None]:
    """(montant, motif d'abstention) pour un nombre seul, sans marque de devise."""
    text = normalize_number(value or "")
    if len(re.sub(r"\D", "", text)) > 18:
        return None, "not_a_number"
    reading = read_number(text)
    if not reading.valid:
        return None, "not_a_number"
    resolve(reading, style)
    if reading.value is None:
        return None, "ambiguous_number_format"
    allowed = minor_units(currency) if is_currency(currency) else DEFAULT_MINOR_UNITS
    used = significant_decimals(reading.value)
    if used > allowed:
        return None, "amount_precision_exceeds_currency"
    places = max(DEFAULT_MINOR_UNITS, used)
    return reading.value.quantize(Decimal(1).scaleb(-places)), None
