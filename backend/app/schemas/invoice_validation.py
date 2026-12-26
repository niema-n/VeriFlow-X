from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictStr, field_validator


class InvoiceDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_reason: StrictStr = Field(min_length=1, max_length=2000)

    @field_validator("decision_reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        value = value.strip()
        if not value or "\x00" in value:
            raise ValueError("Un motif non vide est obligatoire.")
        return value


class InvoiceDecisionResponse(BaseModel):
    invoice_id: int
    event_id: int
    previous_status: Literal["pending"]
    validation_status: Literal["approved", "rejected"]
    decision_reason: str
    decided_by: str | None
    decided_at: datetime
    requires_review: bool
