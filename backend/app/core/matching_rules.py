"""SM.15 : tolérances et vocabulaire du rapprochement, configurables hors du code.

Fichier par défaut : matching_rules.json ; remplaçable par la variable MATCHING_RULES_FILE. Les tolérances de
prix et de montant restent celles des services financiers centralisés (business_rules). Un fichier invalide
arrête le calcul au lieu d'appliquer une tolérance imprévue.
"""

from __future__ import annotations

import json
import os
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path

DEFAULT_FILE = Path(__file__).with_name("matching_rules.json")
RATIOS = ("quantity_tolerance", "over_delivery_tolerance", "similarity_suggest", "similarity_margin")
WORD_LISTS = ("charge_words", "discount_words", "legal_suffixes")


class InvalidMatchingRules(ValueError):
    pass


def parse(document: dict) -> dict:
    if not isinstance(document, dict) or set(document) != {"version", *RATIOS, *WORD_LISTS}:
        raise InvalidMatchingRules("Règles de rapprochement incomplètes ou inconnues.")
    rules = {"version": str(document["version"])}
    for name in RATIOS:
        try:
            value = Decimal(str(document[name]))
        except InvalidOperation:
            raise InvalidMatchingRules(f"« {name} » : nombre illisible.") from None
        if not value.is_finite() or not 0 <= value <= 1:
            raise InvalidMatchingRules(f"« {name} » : valeur hors limites (0 à 1).")
        rules[name] = value
    if rules["similarity_suggest"] < Decimal("0.5"):
        raise InvalidMatchingRules("Seuil de ressemblance trop bas : au moins 0,5.")
    for name in WORD_LISTS:
        words = document[name]
        if not isinstance(words, list) or not all(isinstance(w, str) and w.strip() for w in words):
            raise InvalidMatchingRules(f"« {name} » : liste de mots attendue.")
        rules[name] = tuple(words)
    return rules


@lru_cache(maxsize=1)
def load() -> dict:
    path = Path(os.environ.get("MATCHING_RULES_FILE") or DEFAULT_FILE)
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise InvalidMatchingRules(f"Règles de rapprochement illisibles : {path.name}.") from error
    return parse(document)
