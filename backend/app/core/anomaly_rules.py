"""ANO.09 : gravités et règles métier des anomalies, hors du code.

Fichier par défaut : anomaly_rules.json ; remplaçable par la variable ANOMALY_RULES_FILE. Les tolérances de
montant restent celles des services financiers centralisés (business_rules). Un fichier invalide arrête le calcul.
"""

from __future__ import annotations

import json
import os
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path

DEFAULT_FILE = Path(__file__).with_name("anomaly_rules.json")
SEVERITIES = ("critical", "high", "medium", "low")
KEYS = {"version", "required_fields", "future_date_tolerance_days", "critical_amount_gap_ratio",
        "bulk_forbidden_severities", "severities"}
FIELDS = {"invoice_number", "invoice_date", "supplier", "customer", "subtotal_ht", "vat_amount", "total_ttc",
          "currency"}


class InvalidAnomalyRules(ValueError):
    pass


def parse(document: dict) -> dict:
    if not isinstance(document, dict) or set(document) != KEYS:
        raise InvalidAnomalyRules("Règles d'anomalies incomplètes ou inconnues.")
    default = json.loads(DEFAULT_FILE.read_text(encoding="utf-8"))["severities"]
    severities, required = document["severities"], document["required_fields"]
    if set(severities) != set(default) or not set(severities.values()) <= set(SEVERITIES):
        raise InvalidAnomalyRules("Liste des gravités incomplète, inconnue ou hors niveaux.")
    if not set(required) <= FIELDS or not set(required.values()) <= set(SEVERITIES):
        raise InvalidAnomalyRules("Champs obligatoires invalides.")
    if not set(document["bulk_forbidden_severities"]) <= set(SEVERITIES):
        raise InvalidAnomalyRules("Gravités interdites en lot invalides.")
    try:
        ratio = Decimal(str(document["critical_amount_gap_ratio"]))
        days = int(document["future_date_tolerance_days"])
    except (InvalidOperation, ValueError, TypeError):
        raise InvalidAnomalyRules("Seuils illisibles.") from None
    if not ratio.is_finite() or not 0 < ratio <= 1 or not 0 <= days <= 366:
        raise InvalidAnomalyRules("Seuils hors limites.")
    return {**document, "critical_amount_gap_ratio": ratio, "future_date_tolerance_days": days}


@lru_cache(maxsize=1)
def load() -> dict:
    path = Path(os.environ.get("ANOMALY_RULES_FILE") or DEFAULT_FILE)
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise InvalidAnomalyRules(f"Règles d'anomalies illisibles : {path.name}.") from error
    return parse(document)
