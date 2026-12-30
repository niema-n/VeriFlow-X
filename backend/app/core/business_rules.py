"""Tolérances financières et fiscales : configuration métier versionnée, hors du code.

Trois notions distinctes :
- arrondi : mode appliqué aux valeurs CALCULÉES, à la précision ISO 4217 de la devise ;
- écart absolu : « minor_units » (en plus petites unités de la devise) ou « absolute » (montant fixe, par devise) ;
- écart relatif : « relative », fraction de la valeur de référence.
La tolérance appliquée est la plus grande des deux bornes. Le contrôle HT + TVA = TTC reste une égalité exacte de
valeurs imprimées : il n'est volontairement pas configurable.

Fichier par défaut : business_rules.json ; remplaçable par la variable BUSINESS_RULES_FILE. Un fichier invalide
arrête l'application au lieu d'appliquer une tolérance imprévue.
"""

from __future__ import annotations

import json
import os
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path

from backend.app.core import money

DEFAULT_FILE = Path(__file__).with_name("business_rules.json")
NAMES = ("line_amount", "vat_amount", "unit_price", "matching_amount", "other_taxes_gap")
KEYS = frozenset(("minor_units", "absolute", "relative"))


class InvalidBusinessRules(ValueError):
    pass


def _bounds(name: str, raw) -> dict[str, Decimal]:
    if not isinstance(raw, dict) or not raw or not set(raw) <= KEYS:
        raise InvalidBusinessRules(f"Tolérance « {name} » invalide.")
    try:
        values = {key: Decimal(str(value)) for key, value in raw.items()}
    except InvalidOperation:
        raise InvalidBusinessRules(f"Tolérance « {name} » : nombre illisible.") from None
    if any(not value.is_finite() or value < 0 for value in values.values()) or values.get("relative", 0) >= 1:
        raise InvalidBusinessRules(f"Tolérance « {name} » : valeur hors limites.")
    return values


def parse(document: dict) -> dict:
    try:
        version, tolerances = str(document["version"]), document["tolerances"]
    except (KeyError, TypeError):
        raise InvalidBusinessRules("Version ou tolérances absentes.") from None
    if document.get("rounding", "ROUND_HALF_UP") != "ROUND_HALF_UP":
        raise InvalidBusinessRules("Seul l'arrondi ROUND_HALF_UP est pris en charge.")
    if set(tolerances) != set(NAMES):
        raise InvalidBusinessRules("Liste des tolérances incomplète ou inconnue.")
    overrides = {}
    for currency, entries in (document.get("currency_overrides") or {}).items():
        if not money.is_currency(currency) or not set(entries) <= set(NAMES):
            raise InvalidBusinessRules(f"Surcharge invalide : {currency}.")
        overrides[currency] = {name: _bounds(name, raw) for name, raw in entries.items()}
    return {"version": version, "tolerances": {name: _bounds(name, tolerances[name]) for name in NAMES},
            "currency_overrides": overrides}


@lru_cache(maxsize=1)
def load() -> dict:
    path = Path(os.environ.get("BUSINESS_RULES_FILE") or DEFAULT_FILE)
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise InvalidBusinessRules(f"Règles métier illisibles : {path.name}.") from error
    return parse(document)


def version() -> str:
    return load()["version"]


def tolerance(name: str, currency=None, reference: Decimal | None = None) -> Decimal:
    rules = load()
    bounds = rules["currency_overrides"].get(currency, {}).get(name) or rules["tolerances"][name]
    absolute = bounds.get("absolute")
    if absolute is None:
        absolute = bounds.get("minor_units", Decimal(0)) * money.quantum(currency)
    relative = bounds.get("relative", Decimal(0)) * abs(reference) if reference is not None else Decimal(0)
    return max(absolute, relative)
