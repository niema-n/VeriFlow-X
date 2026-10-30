
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class DocumentType(str, Enum):
    INVOICE = "invoice"
    PURCHASE_ORDER = "purchase_order"
    DELIVERY_NOTE = "delivery_note"


class DocumentCreate(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    document_type: DocumentType
    supplier: str = Field(min_length=1, max_length=200)


class DocumentResponse(DocumentCreate):
    id: int
    status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
