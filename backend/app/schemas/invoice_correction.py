"""Contrat de correction : valeurs JSON explicites, aucun montant flottant."""

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictStr, ValidationInfo, field_validator

from backend.app.services.supplier_state import is_placeholder
from backend.app.core import money


CorrectionField = Literal[
    "invoice_number", "invoice_date", "supplier_name", "customer_name",
    "subtotal_ht", "vat_amount", "total_ttc", "currency",
]
AMOUNT_FIELDS = ("subtotal_ht", "vat_amount", "total_ttc")
EDITABLE_FIELDS = (
    "invoice_number", "invoice_date", "supplier_name", "customer_name",
    *AMOUNT_FIELDS, "currency",
)
MAX_AMOUNT = Decimal("9999999999999999.9999")


def parse_correction_value(field_name: str, value: str | None):
    """Valide sans arrondir ; les NULL sont autorisés par le modèle Invoice."""
    if field_name not in EDITABLE_FIELDS:
        raise ValueError("Champ non autorisé.")
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("La valeur doit être une chaîne ou null.")
    value = value.strip()
    if not value or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("Valeur vide ou contenant des caractères de contrôle.")
    if field_name in AMOUNT_FIELDS:
        if len(value) > 32 or not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,4})?", value):
            raise ValueError("Montant attendu : chaîne positive, point décimal et quatre décimales maximum.")
        amount = Decimal(value)
        if not amount.is_finite() or amount < 0 or amount > MAX_AMOUNT:
            raise ValueError("Montant hors des limites NUMERIC(20,4).")
        return Decimal(money.amount_text(amount))
    if field_name == "invoice_date":
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError("Date attendue au format AAAA-MM-JJ.")
        try:
            return date.fromisoformat(value)
        except ValueError:
            raise ValueError("Date invalide.") from None
    if field_name == "currency":
        if not money.is_currency(value.upper()):
            raise ValueError("Devise attendue : un code ISO 4217 (par exemple EUR, MAD, USD, TND).")
        return value.upper()
    if field_name == "supplier_name" and is_placeholder(value):
        raise ValueError("« Fournisseur à confirmer » n'est pas un nom de fournisseur : saisissez le nom lu sur la facture.")
    limit = 100 if field_name == "invoice_number" else 200
    if len(value) > limit:
        raise ValueError(f"La valeur ne doit pas dépasser {limit} caractères.")
    return value


def serialize_correction_value(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return money.amount_text(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


class InvoiceCorrectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field_name: CorrectionField
    new_value: StrictStr | None = Field(..., max_length=200)
    reason: StrictStr = Field(min_length=1, max_length=2000)
    expected_value: StrictStr | None = Field(
        default=None, max_length=200,
        description="Optionnel : ancienne valeur attendue. Si fournie, un écart provoque HTTP 409.",
    )

    @field_validator("new_value", "expected_value")
    @classmethod
    def validate_value(cls, value, info: ValidationInfo):
        field = info.data.get("field_name")
        if field is None:
            return value
        return serialize_correction_value(parse_correction_value(field, value))

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        value = value.strip()
        if not value or "\x00" in value:
            raise ValueError("Un motif non vide est obligatoire.")
        return value


class FinancialChecks(BaseModel):
    missing_fields: list[str]
    invalid_fields: list[str]
    amounts_consistent: bool | None
    totals_delta: Decimal | None
    warnings: list[str]


class InvoiceCorrectionRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    invoice_id: int
    field_name: CorrectionField
    old_value: str | None
    new_value: str | None
    reason: str
    corrected_by: str | None
    corrected_at: datetime


class InvoiceCorrectionResponse(BaseModel):
    invoice_id: int
    changed: bool
    correction: InvoiceCorrectionRecord | None
    checks: FinancialChecks
    validation_status: Literal["pending"]
    requires_review: bool


class SupplierResolutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    choice: Literal["entered", "read", "retained", "other"]
    value: StrictStr | None = Field(default=None, max_length=200)
    reason: StrictStr = Field(min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        value = value.strip()
        if not value or "\x00" in value:
            raise ValueError("Un motif non vide est obligatoire.")
        return value
