"""Une correction sans rapport ne fait plus disparaître « HT + TVA différent du TTC » quand les montants sont vides."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import BigInteger, Integer, MetaData, create_engine
from sqlalchemy.orm import Session

from backend.app.db.database import Base
from backend.app.models import Document, ExtractionResult, Invoice, InvoiceCorrection
from backend.app.services.export_service import build_records
from backend.app.services.invoice_validation_service import unresolved_extraction_warnings

GAP = "Incohérence : HT + TVA différent du TTC."
WARNINGS = [GAP, "Champ ambigu ou invalide : total_ttc.",
            "Champs non détectés ou non fiables : subtotal_ht, vat_amount, total_ttc."]


def corrected_invoice(db, **amounts):
    then = datetime.now(timezone.utc) - timedelta(hours=1)
    db.add(Document(id=1, filename="a.pdf", document_type="invoice", supplier="Atlas", status="registered"))
    db.add(ExtractionResult(document_id=1, run_kind="analysis", extraction_method="pymupdf", warnings=WARNINGS,
                            extracted_fields={"warnings": WARNINGS}, created_at=then))
    invoice = Invoice(id=1, document_id=1, supplier_name="Atlas", validation_status="pending", requires_review=True,
                      **amounts)
    db.add(invoice)
    db.add(InvoiceCorrection(invoice_id=1, field_name="supplier_name", old_value="X", new_value="Atlas",
                             reason="nom lu sur le document", corrected_by="test"))
    db.commit()
    return invoice


@pytest.fixture
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    metadata = MetaData()
    for table in Base.metadata.sorted_tables:  # SQLite n'auto-incrémente que les clés INTEGER (cf. conftest)
        for column in table.to_metadata(metadata).c:
            if column.primary_key and isinstance(column.type, BigInteger):
                column.type = Integer()
    metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def test_gap_stays_open_while_amounts_cannot_be_rechecked(db):
    invoice = corrected_invoice(db)
    assert GAP in unresolved_extraction_warnings(db, invoice)
    (record,) = build_records(db)
    assert record["open_anomalies"] == [GAP]  # une seule alerte : les trois champs s'expliquent par l'écart


def test_coherent_amounts_entered_by_a_person_close_the_gap(db):
    invoice = corrected_invoice(db, subtotal_ht=Decimal("100.00"), vat_amount=Decimal("20.00"),
                                total_ttc=Decimal("120.00"))
    assert GAP not in unresolved_extraction_warnings(db, invoice)
    assert GAP not in build_records(db)[0]["open_anomalies"]


def test_entered_amounts_that_still_disagree_keep_the_gap(db):
    corrected_invoice(db, subtotal_ht=Decimal("100.00"), vat_amount=Decimal("20.00"), total_ttc=Decimal("130.00"))
    assert build_records(db)[0]["open_anomalies"].count(GAP) == 1
