"""DOC.FIX — anomalies après correction : conservées, recalculées, acceptées avec justification, jamais effacées en silence."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import BigInteger, Integer, MetaData, create_engine, func, select
from sqlalchemy.orm import sessionmaker

from backend.app.db.database import Base
from backend.app.models import AnomalyAcceptance, Document, ExtractionResult, Invoice
from backend.app.schemas.invoice_correction import InvoiceCorrectionRequest
from backend.app.schemas.invoice_validation import InvoiceDecisionRequest
from backend.app.security import rbac
from backend.app.services import anomaly_service, dashboard_summary
from backend.app.services.export_service import build_records
from backend.app.services.invoice_correction_service import correct_invoice
from backend.app.services.invoice_validation_service import InvoiceApprovalBlocked, decide_invoice

GAP = "Incohérence : HT + TVA différent du TTC."
VAT = "Incohérence : la ventilation de TVA ne retrouve pas les totaux."
READ_WITH_GAP = [GAP, "Champ ambigu ou invalide : subtotal_ht.", "Champ ambigu ou invalide : vat_amount.",
                 "Champ ambigu ou invalide : total_ttc.",
                 "Champs non détectés ou non fiables : subtotal_ht, vat_amount, total_ttc."]


@pytest.fixture
def sessions():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    metadata = MetaData()
    for table in Base.metadata.sorted_tables:  # SQLite n'auto-incrémente que les clés INTEGER (cf. conftest)
        for column in table.to_metadata(metadata).c:
            if column.primary_key and isinstance(column.type, BigInteger):
                column.type = Integer()
    metadata.create_all(engine)
    return sessionmaker(engine)


def analysed(sessions, warnings, **values):
    with sessions() as db:
        db.add(Document(id=1, filename="a.pdf", document_type="invoice", supplier="Atlas", status="registered"))
        db.add(ExtractionResult(document_id=1, run_kind="analysis", extraction_method="pymupdf", warnings=warnings,
                                id=1, extracted_fields={"warnings": warnings, "requires_review": True},
                                created_at=datetime.now(timezone.utc) - timedelta(hours=1)))
        db.add(Invoice(id=1, document_id=1, supplier_name="Atlas", validation_status="pending", requires_review=True,
                       **values))
        db.commit()


def correct(sessions, field, value, actor="operateur"):
    with sessions() as db:
        correct_invoice(db, 1, InvoiceCorrectionRequest(field_name=field, new_value=value, reason="lu sur le document"),
                        actor=actor)


def record(sessions):
    with sessions() as db:
        return build_records(db)[0]


def accept(sessions, message, actor="validateur"):
    with sessions() as db:
        return anomaly_service.accept(db, 1, message, "vérifié avec le fournisseur", actor, True)


def approve(sessions, actor="validateur"):
    with sessions() as db:
        return decide_invoice(db, 1, "approved", InvoiceDecisionRequest(decision_reason="contrôlé"), actor=actor,
                              four_eyes=True)


def complete(sessions, total="120.00"):
    for field, value in (("invoice_number", "F-1"), ("invoice_date", "2026-12-01"), ("customer_name", "Client"),
                         ("subtotal_ht", "100.00"), ("vat_amount", "20.00"), ("total_ttc", total),
                         ("currency", "MAD")):
        correct(sessions, field, value)


@pytest.mark.parametrize("field,value", [("supplier_name", "Autre"), ("customer_name", "Client"),
                                         ("invoice_date", "2026-12-01"), ("invoice_number", "F-9")])
def test_unrelated_correction_keeps_the_financial_anomaly_once(sessions, field, value):
    analysed(sessions, READ_WITH_GAP)
    assert record(sessions)["open_anomalies"] == [GAP]
    correct(sessions, field, value)
    assert record(sessions)["open_anomalies"] == [GAP]


def test_successive_corrections_do_not_duplicate_and_history_is_kept(sessions):
    analysed(sessions, READ_WITH_GAP)
    for value in ("Un", "Deux", "Trois"):
        correct(sessions, "supplier_name", value)
    result = record(sessions)
    assert result["open_anomalies"] == [GAP] and len(result["validation"]["human_corrections"]) == 3
    assert result["anomalies"] == READ_WITH_GAP  # l'historique d'extraction est intact


def test_coherent_amounts_resolve_visibly_and_a_new_gap_reappears(sessions):
    analysed(sessions, READ_WITH_GAP)
    complete(sessions)
    result = record(sessions)
    assert result["open_anomalies"] == [] and result["resolved_anomalies"] == [GAP]
    correct(sessions, "total_ttc", "130.00")
    result = record(sessions)
    assert result["open_anomalies"] == [GAP] and result["resolved_anomalies"] == []
    with pytest.raises(InvoiceApprovalBlocked):
        approve(sessions)


def test_several_anomalies_are_resolved_independently(sessions):
    analysed(sessions, ["Champ ambigu ou invalide : supplier.", VAT, "Champ ambigu ou invalide : invoice_date."])
    correct(sessions, "supplier_name", "Atlas Sarl")
    result = record(sessions)
    assert result["resolved_anomalies"] == ["Champ ambigu ou invalide : supplier."]
    assert result["open_anomalies"] == [VAT, "Champ ambigu ou invalide : invoice_date."]


def test_acceptance_is_justified_idempotent_and_required_for_approval(sessions):
    analysed(sessions, [VAT])
    complete(sessions)
    with pytest.raises(InvoiceApprovalBlocked):
        approve(sessions)
    accept(sessions, VAT)
    accept(sessions, VAT)
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(AnomalyAcceptance)) == 1
        assert dashboard_summary.summary(db, dashboard_summary.Filters())["anomalies"]["financial"] == 0
    result = record(sessions)
    assert result["open_anomalies"] == [] and result["resolved_anomalies"] == []
    assert [(a["message"], a["by"], a["reason"]) for a in result["accepted_anomalies"]] == [
        (VAT, "validateur", "vérifié avec le fournisseur")]
    assert approve(sessions).validation_status == "approved"


def test_acceptance_never_lets_wrong_or_missing_values_through(sessions):
    analysed(sessions, READ_WITH_GAP)
    accept(sessions, GAP)
    assert record(sessions)["open_anomalies"] == []
    with pytest.raises(InvoiceApprovalBlocked):
        approve(sessions)


def test_a_later_amount_correction_or_analysis_voids_the_acceptance(sessions):
    analysed(sessions, [VAT])
    complete(sessions)
    accept(sessions, VAT)
    correct(sessions, "currency", "EUR")
    assert record(sessions)["open_anomalies"] == [VAT]
    accept(sessions, VAT)
    assert record(sessions)["open_anomalies"] == []
    with sessions() as db:
        db.add(ExtractionResult(id=2, document_id=1, run_kind="analysis", extraction_method="pymupdf", warnings=[VAT],
                                extracted_fields={"warnings": [VAT]}, created_at=datetime.now(timezone.utc)))
        db.commit()
    assert record(sessions)["open_anomalies"] == [VAT]


def test_only_an_active_anomaly_of_a_pending_invoice_can_be_accepted_by_someone_else(sessions):
    analysed(sessions, [VAT])
    complete(sessions)
    with pytest.raises(anomaly_service.AcceptanceRefused) as refused:
        accept(sessions, "Anomalie inventée")
    assert refused.value.status == 409
    with pytest.raises(anomaly_service.AcceptanceRefused) as refused:
        accept(sessions, VAT, actor="operateur")  # auteur des corrections
    assert refused.value.status == 403
    assert rbac.classify("POST", "/invoices/1/anomalies/accept")[1] == "anomalies:accept"
    assert [role for role in rbac.ROLES if rbac.allowed(role, "anomalies:accept")] == ["validator"]
