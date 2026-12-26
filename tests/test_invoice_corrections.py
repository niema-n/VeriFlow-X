import copy
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Barrier

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from backend.app.api.routes import invoices
from backend.app.core.config import settings
from backend.app.db.database import get_db
from backend.app.main import app
from backend.app.models import Document, ExtractionResult, Invoice, InvoiceCorrection
from backend.app.schemas.invoice_correction import (
    EDITABLE_FIELDS, InvoiceCorrectionRecord, InvoiceCorrectionRequest,
)
from backend.app.services.invoice_correction_service import (
    InvoiceCorrectionConflict, check_invoice_values, correct_invoice,
)


URL = "/api/v1/invoices/501/correct"


def seed(sessions):
    with sessions.begin() as db:
        db.add(Document(id=101, filename="test.pdf", document_type="invoice", supplier="Metadata"))
        db.flush()
        db.add(Invoice(
            id=501, document_id=101, invoice_number="TEST-14", invoice_date=date(2026, 1, 1),
            supplier_name="Fournisseur Test", customer_name="Client Test",
            subtotal_ht=Decimal("100.00"), vat_amount=Decimal("20.00"),
            total_ttc=Decimal("110.00"), currency="EUR", requires_review=True,
            validation_status="pending",
        ))
        db.add(ExtractionResult(
            id=601, document_id=101, extraction_method="hybrid",
            extracted_text="Texte OCR original : total 110 EUR",
            extracted_fields={"total_ttc": "110.00", "requires_review": True},
            warnings=["Incohérence initiale"],
        ))


@pytest.fixture
def seeded_invoice(isolated_app):
    seed(isolated_app["sessions"])
    return isolated_app["sessions"]


@pytest.fixture
def correction_app(isolated_app, monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "local")
    monkeypatch.setattr(settings, "ENABLE_LOCAL_INVOICE_CORRECTIONS", True)
    local_app = FastAPI()
    local_app.include_router(invoices.router, prefix="/api/v1")
    local_app.dependency_overrides[get_db] = app.dependency_overrides[get_db]
    return local_app


@pytest.fixture
def correction_client(correction_app, seeded_invoice):
    with TestClient(correction_app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as client:
        yield client


def payload(field="total_ttc", value="120.00", **extra):
    return {"field_name": field, "new_value": value, "reason": "Vérifié sur la pièce originale", **extra}


def snapshot(sessions):
    with sessions() as db:
        return {
            table.name: copy.deepcopy(db.execute(select(table).order_by(table.c.id)).mappings().all())
            for table in (Document.__table__, Invoice.__table__, ExtractionResult.__table__, InvoiceCorrection.__table__)
        }


def test_success_amount_history_and_original_extraction(correction_client, seeded_invoice):
    before = snapshot(seeded_invoice)
    response = correction_client.patch(URL, json=payload())
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["invoice_id"] == 501
    assert result["changed"] is True
    assert result["validation_status"] == "pending"
    assert result["requires_review"] is False
    assert result["checks"] == {
        "missing_fields": [], "invalid_fields": [], "amounts_consistent": True,
        "totals_delta": "0.00", "warnings": [],
    }
    history = result["correction"]
    assert history["field_name"] == "total_ttc"
    assert history["old_value"] == "110.00"
    assert history["new_value"] == "120.00"
    assert history["reason"] == payload()["reason"]
    assert history["corrected_by"] is None
    assert history["corrected_at"]
    after = snapshot(seeded_invoice)
    assert after["documents"] == before["documents"]
    assert after["extraction_results"] == before["extraction_results"]
    assert after["invoices"][0]["total_ttc"] == Decimal("120.00")
    assert len(after["invoice_corrections"]) == 1


def test_inconsistent_correction_stays_pending(correction_client):
    result = correction_client.patch(URL, json=payload(value="130.00")).json()
    assert result["checks"]["amounts_consistent"] is False
    assert result["checks"]["totals_delta"] == "-10.00"
    assert result["requires_review"] is True
    assert result["validation_status"] == "pending"
    assert result["correction"]["new_value"] == "130.00"


@pytest.mark.parametrize("field,value,stored", [
    ("invoice_number", " INV-15 ", "INV-15"),
    ("invoice_date", "2026-02-28", date(2026, 2, 28)),
    ("supplier_name", "Entreprise B", "Entreprise B"),
    ("customer_name", "Client B", "Client B"),
    ("subtotal_ht", "90.00", Decimal("90.00")),
    ("vat_amount", "10", Decimal("10.00")),
    ("currency", "mad", "MAD"),
    ("total_ttc", "0", Decimal("0.00")),
    ("total_ttc", "9999999999999999.99", Decimal("9999999999999999.99")),
])
def test_allowed_values(correction_client, field, value, stored):
    response = correction_client.patch(URL, json=payload(field, value))
    assert response.status_code == 200, response.text
    # SQLite NUMERIC repose sur le flottant pour sa capacité de stockage ; le
    # montant maximal est vérifié via l'historique exact et le contrat Decimal.
    expected = stored.isoformat() if isinstance(stored, date) else format(stored, ".2f") if isinstance(stored, Decimal) else stored
    assert response.json()["correction"]["new_value"] == expected


@pytest.mark.parametrize("field", list(EDITABLE_FIELDS))
def test_clearing_required_data_needs_review(correction_client, field):
    response = correction_client.patch(URL, json=payload(field, None))
    assert response.status_code == 200
    result = response.json()
    assert field in result["checks"]["missing_fields"]
    assert result["requires_review"] is True
    assert result["validation_status"] == "pending"


@pytest.mark.parametrize("field", ["id", "document_id", "validation_status", "requires_review", "corrected_by", "unknown"])
def test_forbidden_field(correction_client, seeded_invoice, field):
    before = snapshot(seeded_invoice)
    assert correction_client.patch(URL, json=payload(field, "approved")).status_code == 422
    assert snapshot(seeded_invoice) == before


@pytest.mark.parametrize("value", [
    "-1", "NaN", "Infinity", "-Infinity", "1e2", "10000000000000000", "12.345",
    "0oo", "1,20", "1 200.00", "", "   ", "12.00 EUR", "\x0012", 120.0, 120, True, [], {},
])
def test_invalid_amounts(correction_client, seeded_invoice, value):
    before = snapshot(seeded_invoice)
    assert correction_client.patch(URL, json=payload(value=value)).status_code == 422
    assert snapshot(seeded_invoice) == before


@pytest.mark.parametrize("field,value", [
    ("invoice_date", "31/01/2026"), ("invoice_date", "2026-02-30"),
    ("invoice_date", "20260101"), ("invoice_date", "2026-01-01T00:00:00Z"),
    ("invoice_number", "x" * 101), ("supplier_name", "x" * 201),
    ("customer_name", ""), ("supplier_name", "A\nB"), ("currency", "USD"),
])
def test_invalid_nonfinancial_values(correction_client, field, value):
    assert correction_client.patch(URL, json=payload(field, value)).status_code == 422


@pytest.mark.parametrize("reason", [None, "", "   ", "x" * 2001, "\x00"])
def test_invalid_reason(correction_client, seeded_invoice, reason):
    before = snapshot(seeded_invoice)
    body = payload(reason=reason)
    if reason is None:
        del body["reason"]
    assert correction_client.patch(URL, json=body).status_code == 422
    assert snapshot(seeded_invoice) == before


@pytest.mark.parametrize("status", ["approved", "rejected"])
def test_non_pending_invoice(correction_client, seeded_invoice, status):
    with seeded_invoice.begin() as db:
        db.get(Invoice, 501).validation_status = status
    before = snapshot(seeded_invoice)
    assert correction_client.patch(URL, json=payload()).status_code == 409
    assert snapshot(seeded_invoice) == before


def test_missing_invoice(correction_client):
    assert correction_client.patch("/api/v1/invoices/999/correct", json=payload()).status_code == 404


@pytest.mark.parametrize("value", ["110", "110.0", "110.00", " 110.00 "])
def test_identical_value_is_a_complete_noop(correction_client, seeded_invoice, value):
    before = snapshot(seeded_invoice)
    response = correction_client.patch(URL, json=payload(value=value))
    assert response.status_code == 200
    assert response.json()["changed"] is False
    assert response.json()["correction"] is None
    assert snapshot(seeded_invoice) == before


def test_null_to_null_is_noop(correction_client, seeded_invoice):
    with seeded_invoice.begin() as db:
        db.get(Invoice, 501).invoice_date = None
    before = snapshot(seeded_invoice)
    response = correction_client.patch(URL, json=payload("invoice_date", None))
    assert response.status_code == 200
    assert response.json()["changed"] is False
    assert snapshot(seeded_invoice) == before


def test_expected_value_prevents_stale_client_overwrite(correction_client, seeded_invoice):
    assert correction_client.patch(URL, json=payload(expected_value="110.00")).status_code == 200
    before = snapshot(seeded_invoice)
    response = correction_client.patch(URL, json=payload(value="130", expected_value="110"))
    assert response.status_code == 409
    assert snapshot(seeded_invoice) == before


def test_explicit_expected_null_is_checked(correction_client, seeded_invoice):
    before = snapshot(seeded_invoice)
    assert correction_client.patch(URL, json=payload(expected_value=None)).status_code == 409
    assert snapshot(seeded_invoice) == before


@pytest.mark.parametrize("stage", ["flush", "commit", "response"])
def test_atomic_rollback(correction_client, seeded_invoice, monkeypatch, stage):
    before = snapshot(seeded_invoice)
    with monkeypatch.context() as patch:
        if stage == "flush":
            original = Session.flush

            def fail_history_flush(session, *args, **kwargs):
                if any(isinstance(obj, InvoiceCorrection) for obj in session.new):
                    raise RuntimeError("private SQL connection")
                return original(session, *args, **kwargs)

            patch.setattr(Session, "flush", fail_history_flush)
        elif stage == "response":
            def fail_response(*args, **kwargs):
                raise RuntimeError("private response path")

            patch.setattr(InvoiceCorrectionRecord, "model_validate", fail_response)
        else:
            def fail_commit(session):
                raise RuntimeError("private database connection")

            event.listen(Session, "before_commit", fail_commit)
        try:
            response = correction_client.patch(URL, json=payload())
        finally:
            if stage == "commit":
                event.remove(Session, "before_commit", fail_commit)
    assert response.status_code == 500
    assert response.json() == {"detail": "Impossible d'enregistrer la correction."}
    assert snapshot(seeded_invoice) == before


@pytest.mark.parametrize("sqlstate,status", [("55P03", 409), ("40001", 409), ("40P01", 409), ("08006", 500)])
def test_database_errors_are_sanitized(correction_client, seeded_invoice, monkeypatch, sqlstate, status):
    class DriverError(Exception):
        pass
    error = DriverError("private PostgreSQL credentials")
    error.sqlstate = sqlstate
    before = snapshot(seeded_invoice)
    with monkeypatch.context() as patch:
        def fail(*args, **kwargs):
            raise OperationalError("private SQL", {}, error)
        patch.setattr(Session, "scalar", fail)
        response = correction_client.patch(URL, json=payload())
    assert response.status_code == status
    assert "private" not in response.text
    assert snapshot(seeded_invoice) == before


def test_client_cannot_choose_author(correction_client, seeded_invoice):
    response = correction_client.patch(URL, json=payload(corrected_by="admin"))
    assert response.status_code == 422
    response = correction_client.patch(URL + "?corrected_by=admin", json=payload(), headers={"X-User": "admin"})
    assert response.status_code == 200
    assert response.json()["correction"]["corrected_by"] is None


@pytest.mark.parametrize("environment,enabled", [("production", True), ("production", False), ("local", False), ("test", True)])
def test_runtime_gate(correction_client, seeded_invoice, monkeypatch, environment, enabled):
    monkeypatch.setattr(settings, "APP_ENV", environment)
    monkeypatch.setattr(settings, "ENABLE_LOCAL_INVOICE_CORRECTIONS", enabled)
    before = snapshot(seeded_invoice)
    assert correction_client.patch(URL, json=payload()).status_code == 404
    assert snapshot(seeded_invoice) == before


@pytest.mark.parametrize("headers", [
    {"X-Forwarded-For": "127.0.0.1"}, {"Forwarded": "for=127.0.0.1"},
    {"X-Forwarded-Host": "localhost"}, {"Host": "malicious.example"},
    {"Origin": "https://malicious.example"},
    {"Origin": "http://[invalid"},
])
def test_proxy_host_and_origin_rejected(correction_client, seeded_invoice, headers):
    before = snapshot(seeded_invoice)
    assert correction_client.patch(URL, json=payload(), headers=headers).status_code == 404
    assert snapshot(seeded_invoice) == before


def test_remote_client_rejected(correction_app, seeded_invoice):
    before = snapshot(seeded_invoice)
    with TestClient(correction_app, base_url="http://127.0.0.1", client=("192.0.2.10", 50000)) as client:
        assert client.patch(URL, json=payload()).status_code == 404
    assert snapshot(seeded_invoice) == before


@pytest.mark.parametrize("environment,enabled,visible", [
    ("production", "true", False), ("local", "false", False), ("local", "true", True),
])
def test_route_registration(environment, enabled, visible):
    # Nouveau processus, URL SQLite héritée de conftest : aucune connexion réelle.
    env = {**os.environ, "APP_ENV": environment, "AUTH_ENABLED": "true", "ENABLE_LOCAL_INVOICE_CORRECTIONS": enabled}
    code = "from backend.app.main import app; print('/api/v1/invoices/{invoice_id}/correct' in app.openapi()['paths'])"
    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == str(visible)


def test_defaults_keep_corrections_disabled():
    from backend.app.core.config import Settings
    assert Settings.model_fields["APP_ENV"].default == "production"
    assert Settings.model_fields["ENABLE_LOCAL_INVOICE_CORRECTIONS"].default is False


def test_decimal_checks_without_rounding():
    values = dict.fromkeys(EDITABLE_FIELDS)
    values.update(subtotal_ht=Decimal("0.10"), vat_amount=Decimal("0.20"), total_ttc=Decimal("0.30"))
    assert check_invoice_values(values).amounts_consistent is True
    values["total_ttc"] = Decimal("0.31")
    assert check_invoice_values(values).totals_delta == Decimal("-0.01")
    values["total_ttc"] = Decimal("NaN")
    assert "total_ttc" in check_invoice_values(values).invalid_fields


def test_postgresql_lock_and_conditional_update(seeded_invoice):
    statements = []
    def record(state):
        statements.append(str(state.statement.compile(dialect=postgresql.dialect())))
    with seeded_invoice() as db:
        event.listen(db, "do_orm_execute", record)
        correct_invoice(db, 501, InvoiceCorrectionRequest(**payload()))
    assert any("FOR UPDATE NOWAIT" in sql for sql in statements)
    sql = next(sql for sql in statements if sql.startswith("UPDATE invoices"))
    assert "IS NOT DISTINCT FROM" in sql
    assert "validation_status" in sql


def test_concurrent_corrections_cannot_lose_an_update(tmp_path, isolated_app):
    # Deux connexions réelles à une base SQLite temporaire, jamais PostgreSQL.
    engine = create_engine(f"sqlite+pysqlite:///{(tmp_path / 'concurrent.sqlite').as_posix()}", connect_args={"check_same_thread": False, "timeout": 5})
    @event.listens_for(engine, "connect")
    def configure_sqlite(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")
    isolated_app["metadata"].create_all(engine)
    barrier = Barrier(2)
    class RacingSession(Session):
        def scalar(self, statement, *args, **kwargs):
            result = super().scalar(statement, *args, **kwargs)
            if isinstance(result, Invoice):
                barrier.wait(timeout=10)
            return result
    setup_sessions = sessionmaker(bind=engine)
    racing_sessions = sessionmaker(bind=engine, class_=RacingSession)
    try:
        seed(setup_sessions)
        def correct(value):
            with racing_sessions() as db:
                try:
                    correct_invoice(db, 501, InvoiceCorrectionRequest(**payload(value=value)))
                    return "ok"
                except InvoiceCorrectionConflict:
                    return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(correct, ["120.00", "130.00"]))
        assert sorted(outcomes) == ["conflict", "ok"]
        with setup_sessions() as db:
            assert db.scalar(select(func.count()).select_from(InvoiceCorrection)) == 1
            history = db.scalar(select(InvoiceCorrection))
            assert history.old_value == "110.00"
            assert db.get(Invoice, 501).total_ttc == Decimal(history.new_value)
            assert db.get(Invoice, 501).validation_status == "pending"
    finally:
        engine.dispose()


# --- J4 : plausibilité de la date corrigée -----------------------------------------------------

@pytest.mark.parametrize("value", ["1900-01-01", "2999-01-01"])
def test_implausible_corrected_date_keeps_review(correction_client, value):
    result = correction_client.patch(URL, json=payload(field="invoice_date", value=value)).json()
    assert result["changed"] is True and result["validation_status"] == "pending"
    assert result["requires_review"] is True
    assert any("invraisemblable" in w for w in result["checks"]["warnings"])


def test_plausible_corrected_date_adds_no_warning(correction_client):
    result = correction_client.patch(URL, json=payload(field="invoice_date", value="2026-02-28")).json()
    # La facture amorcée reste incohérente (100 + 20 != 110) : seule cette raison subsiste.
    assert not any("invraisemblable" in w for w in result["checks"]["warnings"])


@pytest.mark.parametrize("value", ["2026-02-30", "2026-13-01", "1e3", "-5.00", "NaN"])
def test_invalid_dates_and_amounts_are_refused(correction_client, value):
    field = "invoice_date" if value.startswith("2026") else "total_ttc"
    assert correction_client.patch(URL, json=payload(field=field, value=value)).status_code == 422
