import copy
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from backend.app.api.routes import documents
from backend.app.core.config import settings
from backend.app.models import Document, ExtractionResult, Invoice, InvoiceCorrection, InvoiceValidationEvent
from backend.app.schemas.invoice_correction import EDITABLE_FIELDS, InvoiceCorrectionRequest
from backend.app.schemas.invoice_validation import InvoiceDecisionRequest
from backend.app.services.invoice_correction_service import InvoiceCorrectionConflict, correct_invoice
from backend.app.services.invoice_persistence_service import save_invoice_extraction
from backend.app.services.invoice_validation_service import InvoiceDecisionConflict, decide_invoice
from backend.app.services import invoice_validation_service

# Réutiliser les fixtures et les factures fictives déjà employées pour les corrections.
from test_invoice_corrections import correction_app, correction_client, seeded_invoice, seed, snapshot, payload


BASE = "/api/v1/invoices/501"
DECISION = {"decision_reason": "Vérification manuelle sur une pièce fictive"}
FIELDS = {
    "invoice_number": "TEST-14", "invoice_date": "2026-01-01",
    "supplier": "Fournisseur Test", "customer": "Client Test", "currency": "EUR",
    "subtotal_ht": "100.00", "vat_amount": "20.00", "total_ttc": "120.00",
    "requires_review": False, "warnings": [],
}


def ready(sessions):
    with sessions.begin() as db:
        invoice = db.get(Invoice, 501)
        invoice.total_ttc = Decimal("120.00")
        invoice.requires_review = False
        extraction = db.get(ExtractionResult, 601)
        extraction.warnings = []
        extraction.extracted_fields = copy.deepcopy(FIELDS)


def full_snapshot(sessions):
    result = snapshot(sessions)
    with sessions() as db:
        result["invoice_validation_events"] = copy.deepcopy(db.execute(
            select(InvoiceValidationEvent.__table__).order_by(InvoiceValidationEvent.id)
        ).mappings().all())
    return result


def test_approve_ready_invoice(correction_client, seeded_invoice):
    ready(seeded_invoice)
    before = full_snapshot(seeded_invoice)
    response = correction_client.post(BASE + "/approve", json=DECISION)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["invoice_id"] == 501
    assert data["previous_status"] == "pending"
    assert data["validation_status"] == "approved"
    assert data["decision_reason"] == DECISION["decision_reason"]
    assert data["decided_by"] is None
    assert data["decided_at"].endswith("Z")
    assert data["requires_review"] is False
    after = full_snapshot(seeded_invoice)
    for table in ("documents", "invoice_corrections", "extraction_results"):
        assert after[table] == before[table]
    for field in EDITABLE_FIELDS:
        assert after["invoices"][0][field] == before["invoices"][0][field]
    assert len(after["invoice_validation_events"]) == 1
    history = after["invoice_validation_events"][0]
    assert history["id"] == data["event_id"]
    assert history["new_status"] == "approved"
    assert history["decision_reason"] == data["decision_reason"]


@pytest.mark.parametrize("field", list(EDITABLE_FIELDS))
def test_missing_required_field_blocks_approval(correction_client, seeded_invoice, field):
    ready(seeded_invoice)
    with seeded_invoice.begin() as db:
        setattr(db.get(Invoice, 501), field, None)
    before = full_snapshot(seeded_invoice)
    assert correction_client.post(BASE + "/approve", json=DECISION).status_code == 422
    assert full_snapshot(seeded_invoice) == before


@pytest.mark.parametrize("field,value", [
    ("total_ttc", Decimal("120.01")), ("subtotal_ht", Decimal("-1.00")),
    ("currency", "USD"), ("supplier_name", "   "), ("invoice_number", ""),
])
def test_invalid_or_inconsistent_values_block_approval(correction_client, seeded_invoice, field, value):
    ready(seeded_invoice)
    with seeded_invoice.begin() as db:
        setattr(db.get(Invoice, 501), field, value)
    before = full_snapshot(seeded_invoice)
    assert correction_client.post(BASE + "/approve", json=DECISION).status_code == 422
    assert full_snapshot(seeded_invoice) == before


def test_requires_review_cannot_be_bypassed(correction_client, seeded_invoice):
    ready(seeded_invoice)
    with seeded_invoice.begin() as db:
        db.get(Invoice, 501).requires_review = True
    before = full_snapshot(seeded_invoice)
    assert correction_client.post(BASE + "/approve", json=DECISION).status_code == 422
    assert full_snapshot(seeded_invoice) == before


@pytest.mark.parametrize("warnings", [
    ["Montant potentiellement mal reconnu par OCR : 0oo €."],
    ["Anomalie inconnue"], [42], "format incorrect",
])
def test_unresolved_extraction_warning_blocks_approval(correction_client, seeded_invoice, warnings):
    ready(seeded_invoice)
    with seeded_invoice.begin() as db:
        db.get(ExtractionResult, 601).warnings = warnings
    before = full_snapshot(seeded_invoice)
    assert correction_client.post(BASE + "/approve", json=DECISION).status_code == 422
    assert full_snapshot(seeded_invoice) == before


def test_embedded_warnings_and_undetailed_review_are_not_ignored(correction_client, seeded_invoice):
    ready(seeded_invoice)
    with seeded_invoice.begin() as db:
        db.get(ExtractionResult, 601).extracted_fields = {"warnings": ["Anomalie bloquante"]}
    assert correction_client.post(BASE + "/approve", json=DECISION).status_code == 422
    with seeded_invoice.begin() as db:
        db.get(ExtractionResult, 601).extracted_fields = {"requires_review": True}
    assert correction_client.post(BASE + "/approve", json=DECISION).status_code == 422


def test_correction_resolves_financial_warning_without_rewriting_source(correction_client, seeded_invoice):
    with seeded_invoice.begin() as db:
        db.get(ExtractionResult, 601).warnings = ["Incohérence : HT + TVA différent du TTC."]
    original = full_snapshot(seeded_invoice)["extraction_results"]
    assert correction_client.patch(BASE + "/correct", json=payload()).status_code == 200
    response = correction_client.post(BASE + "/approve", json=DECISION)
    assert response.status_code == 200, response.text
    after = full_snapshot(seeded_invoice)
    assert after["extraction_results"] == original
    assert len(after["invoice_corrections"]) == 1


@pytest.mark.parametrize("warning", [
    "Champs non détectés ou non fiables : supplier.",
    "Champ ambigu ou invalide : supplier.",
])
def test_ambiguous_field_requires_a_matching_correction(correction_client, seeded_invoice, warning):
    ready(seeded_invoice)
    with seeded_invoice.begin() as db:
        db.get(ExtractionResult, 601).warnings = [warning]
    assert correction_client.post(BASE + "/approve", json=DECISION).status_code == 422
    assert correction_client.patch(BASE + "/correct", json=payload("supplier_name", "Fournisseur vérifié")).status_code == 200
    assert correction_client.post(BASE + "/approve", json=DECISION).status_code == 200


def test_outdated_correction_does_not_resolve_new_ocr_warning(correction_client, seeded_invoice):
    ready(seeded_invoice)
    assert correction_client.patch(BASE + "/correct", json=payload("supplier_name", "Fournisseur vérifié")).status_code == 200
    with seeded_invoice.begin() as db:
        correction = db.scalar(select(InvoiceCorrection))
        source = db.get(ExtractionResult, 601)
        source.created_at = correction.corrected_at + timedelta(seconds=1)
        source.warnings = ["Champ ambigu ou invalide : supplier."]
    assert correction_client.post(BASE + "/approve", json=DECISION).status_code == 422


def test_reject_incoherent_invoice_with_reason(correction_client, seeded_invoice):
    before = full_snapshot(seeded_invoice)
    response = correction_client.post(BASE + "/reject", json=DECISION)
    assert response.status_code == 200
    assert response.json()["validation_status"] == "rejected"
    assert response.json()["requires_review"] is True
    after = full_snapshot(seeded_invoice)
    for field in EDITABLE_FIELDS:
        assert after["invoices"][0][field] == before["invoices"][0][field]
    assert after["extraction_results"] == before["extraction_results"]
    assert after["invoice_validation_events"][0]["new_status"] == "rejected"


@pytest.mark.parametrize("endpoint", ["approve", "reject"])
@pytest.mark.parametrize("body", [{}, {"decision_reason": ""}, {"decision_reason": "   "},
                                  {"decision_reason": None}, {"decision_reason": 123},
                                  {"decision_reason": "x" * 2001}, {"decision_reason": "\x00"}])
def test_decision_requires_reason(correction_client, seeded_invoice, endpoint, body):
    before = full_snapshot(seeded_invoice)
    assert correction_client.post(BASE + "/" + endpoint, json=body).status_code == 422
    assert full_snapshot(seeded_invoice) == before


@pytest.mark.parametrize("first", ["approve", "reject"])
@pytest.mark.parametrize("second", ["approve", "reject"])
def test_repeated_and_contradictory_decisions_rejected(correction_client, seeded_invoice, first, second):
    ready(seeded_invoice)
    assert correction_client.post(BASE + "/" + first, json=DECISION).status_code == 200
    before = full_snapshot(seeded_invoice)
    assert correction_client.post(BASE + "/" + second, json=DECISION).status_code == 409
    assert correction_client.patch(BASE + "/correct", json=payload(value="130.00")).status_code == 409
    assert full_snapshot(seeded_invoice) == before


def test_existing_event_blocks_manually_reset_status(correction_client, seeded_invoice):
    assert correction_client.post(BASE + "/reject", json=DECISION).status_code == 200
    with seeded_invoice.begin() as db:
        db.get(Invoice, 501).validation_status = "pending"
    before = full_snapshot(seeded_invoice)
    assert correction_client.post(BASE + "/reject", json=DECISION).status_code == 409
    assert full_snapshot(seeded_invoice) == before


@pytest.mark.parametrize("endpoint", ["approve", "reject"])
def test_missing_invoice(correction_client, endpoint):
    assert correction_client.post(f"/api/v1/invoices/9999/{endpoint}", json=DECISION).status_code == 404


@pytest.mark.parametrize("endpoint", ["approve", "reject"])
@pytest.mark.parametrize("field", ["decided_by", "corrected_by", "validation_status", "requires_review", "total_ttc"])
def test_client_cannot_supply_identity_or_override_state(correction_client, endpoint, field):
    assert correction_client.post(BASE + "/" + endpoint, json={**DECISION, field: "admin"}).status_code == 422


@pytest.mark.parametrize("stage", ["flush", "commit", "response"])
def test_decision_rollback(correction_client, seeded_invoice, monkeypatch, stage):
    ready(seeded_invoice)
    before = full_snapshot(seeded_invoice)
    with monkeypatch.context() as patch:
        if stage == "flush":
            original = Session.flush
            def fail_flush(db, *args, **kwargs):
                if any(isinstance(obj, InvoiceValidationEvent) for obj in db.new):
                    raise RuntimeError("private database path")
                return original(db, *args, **kwargs)
            patch.setattr(Session, "flush", fail_flush)
        elif stage == "response":
            def fail_response(**kwargs):
                raise RuntimeError("private serialization path")
            patch.setattr(invoice_validation_service, "InvoiceDecisionResponse", fail_response)
        else:
            def fail_commit(db):
                raise RuntimeError("private connection")
            event.listen(Session, "before_commit", fail_commit)
        try:
            response = correction_client.post(BASE + "/approve", json=DECISION)
        finally:
            if stage == "commit":
                event.remove(Session, "before_commit", fail_commit)
    assert response.status_code == 500
    assert response.json() == {"detail": "Impossible d'enregistrer la décision."}
    assert full_snapshot(seeded_invoice) == before


@pytest.mark.parametrize("code,status", [("55P03", 409), ("40001", 409), ("40P01", 409), ("08006", 500)])
def test_lock_errors_are_sanitized(correction_client, seeded_invoice, monkeypatch, code, status):
    class DriverError(Exception):
        sqlstate = code
    before = full_snapshot(seeded_invoice)
    with monkeypatch.context() as patch:
        def fail(*args, **kwargs):
            raise OperationalError("private SQL", {}, DriverError("secret connection"))
        patch.setattr(Session, "scalar", fail)
        response = correction_client.post(BASE + "/reject", json=DECISION)
    assert response.status_code == status
    assert "private" not in response.text and "secret" not in response.text
    assert full_snapshot(seeded_invoice) == before


@pytest.mark.parametrize("endpoint", ["approve", "reject"])
@pytest.mark.parametrize("environment,enabled", [("production", True), ("local", False), ("test", True)])
def test_decision_security_gate(correction_client, seeded_invoice, monkeypatch, endpoint, environment, enabled):
    monkeypatch.setattr(settings, "APP_ENV", environment)
    monkeypatch.setattr(settings, "ENABLE_LOCAL_INVOICE_CORRECTIONS", enabled)
    before = full_snapshot(seeded_invoice)
    assert correction_client.post(BASE + "/" + endpoint, json=DECISION).status_code == 404
    assert full_snapshot(seeded_invoice) == before


@pytest.mark.parametrize("endpoint", ["approve", "reject"])
def test_decision_remote_client_rejected(correction_app, seeded_invoice, endpoint):
    before = full_snapshot(seeded_invoice)
    with TestClient(correction_app, base_url="http://127.0.0.1", client=("192.0.2.10", 50000)) as client:
        assert client.post(BASE + "/" + endpoint, json=DECISION).status_code == 404
    assert full_snapshot(seeded_invoice) == before


def test_routes_registration_defaults():
    # Un processus isolé confirme l'absence des deux routes en production.
    code = "from backend.app.main import app; p=app.openapi()['paths']; print(any(x.endswith(('/approve', '/reject')) for x in p))"
    for environment, enabled, expected in [("production", "true", "False"), ("local", "false", "False"), ("local", "true", "True")]:
        result = subprocess.run([sys.executable, "-c", code], env={**os.environ, "APP_ENV": environment, "AUTH_ENABLED": "true", "ENABLE_LOCAL_INVOICE_CORRECTIONS": enabled}, capture_output=True, text=True, timeout=60)
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == expected


def test_reanalysis_of_corrected_invoice_is_atomic_rejection(correction_client, seeded_invoice):
    assert correction_client.patch(BASE + "/correct", json=payload()).status_code == 200
    before = full_snapshot(seeded_invoice)
    with seeded_invoice() as db:
        with pytest.raises(ValueError, match="corrigée manuellement"):
            save_invoice_extraction(db, 101, {"text": "nouvelle extraction"}, {**FIELDS, "total_ttc": "900.00"})
    assert full_snapshot(seeded_invoice) == before


def test_reanalysis_route_returns_conflict(client, correction_client, seeded_invoice, isolated_app, monkeypatch):
    assert correction_client.patch(BASE + "/correct", json=payload()).status_code == 200
    name = "a" * 32 + ".pdf"
    with seeded_invoice.begin() as db:
        db.get(Document, 101).filename = name
    (isolated_app["storage"] / name).write_bytes(b"test fixture")
    monkeypatch.setattr(documents, "extract_hybrid_document", lambda _path: {"text": "fake extraction"})
    monkeypatch.setattr(documents, "extract_invoice_fields", lambda _text: FIELDS)
    before = full_snapshot(seeded_invoice)
    response = client.post("/api/v1/documents/101/analyze-and-save")
    assert response.status_code == 409
    assert full_snapshot(seeded_invoice) == before


def test_uncorrected_pending_invoice_can_still_be_reanalyzed(seeded_invoice):
    original = full_snapshot(seeded_invoice)["extraction_results"]
    with seeded_invoice() as db:
        invoice = save_invoice_extraction(db, 101, {"text": "new OCR", "extraction_mode": "hybrid"}, FIELDS)
        assert invoice.id == 501 and invoice.total_ttc == Decimal("120.00")
    after = full_snapshot(seeded_invoice)
    assert len(after["extraction_results"]) == 2
    assert after["extraction_results"][0] == original[0]


@pytest.mark.parametrize("endpoint", ["approve", "reject"])
def test_final_invoice_cannot_be_reanalyzed(correction_client, seeded_invoice, endpoint):
    ready(seeded_invoice)
    assert correction_client.post(BASE + "/" + endpoint, json=DECISION).status_code == 200
    before = full_snapshot(seeded_invoice)
    with seeded_invoice() as db:
        with pytest.raises(ValueError, match="déjà validée"):
            save_invoice_extraction(db, 101, {"text": "new OCR"}, FIELDS)
    assert full_snapshot(seeded_invoice) == before


def test_postgresql_decision_uses_nowait_and_snapshot(seeded_invoice):
    ready(seeded_invoice)
    statements = []
    with seeded_invoice() as db:
        event.listen(db, "do_orm_execute", lambda state: statements.append(str(state.statement.compile(dialect=postgresql.dialect()))))
        decide_invoice(db, 501, "approved", InvoiceDecisionRequest(**DECISION))
    assert any("FOR UPDATE NOWAIT" in sql for sql in statements)
    update_sql = next(sql for sql in statements if sql.startswith("UPDATE invoices"))
    assert "IS NOT DISTINCT FROM" in update_sql
    assert "SET validation_status=" in update_sql


@pytest.mark.parametrize("operations", [("approve", "reject"), ("approve", "approve"), ("approve", "correct"), ("correct", "reanalyze")])
def test_concurrent_workflows_do_not_overwrite(tmp_path, isolated_app, operations):
    engine = create_engine(f"sqlite+pysqlite:///{(tmp_path / 'workflow.sqlite').as_posix()}", connect_args={"check_same_thread": False, "timeout": 5})
    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")
    isolated_app["metadata"].create_all(engine)
    sessions = sessionmaker(bind=engine)
    barrier = Barrier(2)
    class RacingSession(Session):
        def scalar(self, statement, *args, **kwargs):
            result = super().scalar(statement, *args, **kwargs)
            if isinstance(result, Invoice):
                barrier.wait(timeout=10)
            return result
    racing = sessionmaker(bind=engine, class_=RacingSession)
    try:
        seed(sessions)
        ready(sessions)
        def run(operation):
            with racing() as db:
                try:
                    if operation == "correct":
                        correct_invoice(db, 501, InvoiceCorrectionRequest(**payload(value="130.00")))
                    elif operation == "reanalyze":
                        save_invoice_extraction(db, 101, {"text": "competing OCR"}, {**FIELDS, "total_ttc": "140.00"})
                    else:
                        decide_invoice(db, 501, "approved" if operation == "approve" else "rejected", InvoiceDecisionRequest(**DECISION))
                    return "ok"
                except (InvoiceDecisionConflict, InvoiceCorrectionConflict, ValueError):
                    return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(run, operations))
        assert sorted(outcomes) == ["conflict", "ok"]
        with sessions() as db:
            decisions = db.scalar(select(func.count()).select_from(InvoiceValidationEvent))
            corrections = db.scalar(select(func.count()).select_from(InvoiceCorrection))
            invoice = db.get(Invoice, 501)
            if "reanalyze" in operations:
                assert decisions == 0
                assert invoice.validation_status == "pending"
                assert invoice.total_ttc == (Decimal("130.00") if corrections else Decimal("140.00"))
                assert db.scalar(select(func.count()).select_from(ExtractionResult)) == (1 if corrections else 2)
            else:
                assert decisions + corrections == 1
                if decisions:
                    assert invoice.total_ttc == Decimal("120.00")
                    assert invoice.validation_status in ("approved", "rejected")
                else:
                    assert invoice.total_ttc == Decimal("130.00") and invoice.validation_status == "pending"
    finally:
        engine.dispose()
