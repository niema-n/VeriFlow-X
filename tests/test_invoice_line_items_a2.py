"""Module A2 : persistance contrôlée des lignes de facture (SQLite isolé, factures synthétiques).

La concurrence est testée par ses invariants applicatifs (verrou refusé, contrainte unique départageant deux
sauvegardes) ; la concurrence PostgreSQL réelle n'est PAS validée ici.
"""

import copy
import io
import os
import subprocess
import sys
from datetime import date
from decimal import Decimal

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError

from backend.app.api.routes import documents, line_items
from backend.app.core.config import settings
from backend.app.db.database import Base, get_db
from backend.app.main import app
from backend.app.models import Document, ExtractionResult, Invoice, InvoiceCorrection, InvoiceItem
from backend.app.services import invoice_line_item_service as service
from backend.app.services import line_item_extraction_service
from test_line_item_extraction import FR_COLUMNS, invoice


BASE = "/api/v1/documents"
ROWS = [["1", ["Ramette papier A4", "80 g, carton de 5"], "2", "24,50", "20 %", "49,00"],
        ["2", "Stylo bille bleu", "10", "1,20", "20 %", "12,00"],
        ["3", "Livre technique", "1", "35,00", "5,5 %", "35,00"]]
TOTALS = [("Total HT", "96,00 EUR"), ("TVA 20 %", "12,20 EUR"), ("TVA 5,5 %", "1,93 EUR"), ("Total TTC", "110,13 EUR")]


def good_pdf():
    return invoice(FR_COLUMNS, ROWS, TOTALS)


@pytest.fixture
def write_app(isolated_app, monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "local")
    monkeypatch.setattr(settings, "ENABLE_LOCAL_INVOICE_CORRECTIONS", True)
    local_app = FastAPI()
    for router in (documents.router, line_items.router, line_items.write_router):
        local_app.include_router(router, prefix="/api/v1")
    local_app.dependency_overrides[get_db] = app.dependency_overrides[get_db]
    return local_app


@pytest.fixture
def local(write_app):
    with TestClient(write_app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as client:
        yield client


def upload(client, content, document_type="invoice", name="facture.pdf"):
    response = client.post(f"{BASE}/upload", files={"file": (name, content, "application/octet-stream")},
                           data={"document_type": document_type, "supplier": "Fournisseur synthétique"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def register_invoice(sessions, document_id, **values):
    fields = {"invoice_number": "F-2026-001", "invoice_date": date(2026, 12, 1), "supplier_name": "Atelier",
              "subtotal_ht": Decimal("96.00"), "vat_amount": Decimal("14.13"), "total_ttc": Decimal("110.13"),
              "currency": "EUR", "requires_review": True, "validation_status": "pending", **values}
    with sessions.begin() as db:
        record = Invoice(document_id=document_id, **fields)
        db.add(record)
        db.flush()
        return record.id


def snapshot(sessions):
    with sessions() as db:
        return {table.name: copy.deepcopy(db.execute(select(table).order_by(table.c.id)).mappings().all())
                for table in (Document.__table__, Invoice.__table__, InvoiceItem.__table__,
                              ExtractionResult.__table__, InvoiceCorrection.__table__)}


def count(sessions, model):
    with sessions() as db:
        return db.scalar(select(func.count()).select_from(model))


@pytest.fixture
def ready(local, isolated_app):
    document_id = upload(local, good_pdf())
    invoice_id = register_invoice(isolated_app["sessions"], document_id)
    return document_id, invoice_id


# --- Sauvegarde, relecture, idempotence -------------------------------------------------------------------

def test_save_multiple_correct_lines_then_read_back(local, isolated_app, ready):
    document_id, invoice_id = ready
    sessions = isolated_app["sessions"]
    invoice_before = snapshot(sessions)["invoices"]
    response = local.post(f"{BASE}/{document_id}/line-items/save")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "saved" and body["invoice_id"] == invoice_id and body["line_count"] == 3
    assert body["financial_approval"] is False and body["validation_status"] == "pending"
    assert body["lines_subtotal"] == "96.00"
    assert (body["invoice_subtotal_ht"], body["invoice_subtotal_check"]) == ("96.00", "ok")
    assert [(l["line_number"], l["description"], l["quantity"], l["unit_price"], l["line_total"], l["vat_rate"])
            for l in body["lines"]] == [
        (1, "Ramette papier A4 80 g, carton de 5", "2.000", "24.50", "49.00", "20.000"),
        (2, "Stylo bille bleu", "10.000", "1.20", "12.00", "20.000"),
        (3, "Livre technique", "1.000", "35.00", "35.00", "5.500")]
    assert all(l["confidence"] == "high" and l["extraction_version"] == "A1.2-final" for l in body["lines"])
    assert body["lines"][0]["source"]["rows"][1]["text"] == "80 g, carton de 5"
    # Relecture indépendante (nouvelle requête, route de lecture sans garde d'écriture).
    saved = local.get(f"{BASE}/{document_id}/line-items/saved")
    assert saved.status_code == 200 and saved.json() == body
    with sessions() as db:
        trace = db.scalars(select(ExtractionResult).where(ExtractionResult.extraction_method == "line_items_A1.2-final")).one()
        assert trace.document_id == document_id and trace.extracted_fields["status"] == "complete"
        assert db.scalar(select(func.count()).select_from(InvoiceItem)) == 3
    assert snapshot(sessions)["invoices"] == invoice_before  # facture jamais modifiée


def test_identical_second_call_is_stable_without_duplicates(local, isolated_app, ready):
    document_id, _ = ready
    first = local.post(f"{BASE}/{document_id}/line-items/save")
    after_first = snapshot(isolated_app["sessions"])
    second = local.post(f"{BASE}/{document_id}/line-items/save")
    assert (first.status_code, second.status_code) == (201, 200)
    assert second.json() == {**first.json(), "status": "already_saved"}
    assert snapshot(isolated_app["sessions"]) == after_first


def test_second_call_with_different_content_conflicts(local, isolated_app, ready, monkeypatch):
    document_id, _ = ready
    assert local.post(f"{BASE}/{document_id}/line-items/save").status_code == 201
    before = snapshot(isolated_app["sessions"])
    real = line_item_extraction_service.extract_line_items

    def changed(path):
        result = real(path)
        result["lines"][1]["description"] = "Stylo bille noir"
        return result
    monkeypatch.setattr(line_item_extraction_service, "extract_line_items", changed)
    response = local.post(f"{BASE}/{document_id}/line-items/save")
    assert response.status_code == 409 and "différentes" in response.json()["detail"]
    assert snapshot(isolated_app["sessions"]) == before


def test_client_body_is_ignored(local, isolated_app, ready):
    document_id, _ = ready
    forged = {"lines": [{"line_number": 1, "description": "Lingot d'or", "line_total": "99999.00"}]}
    response = local.post(f"{BASE}/{document_id}/line-items/save", json=forged)
    assert response.status_code == 201
    assert "Lingot d'or" not in response.text and response.json()["lines_subtotal"] == "96.00"


# --- Refus -------------------------------------------------------------------------------------------------

def test_arithmetic_anomaly_is_refused(local, isolated_app):
    rows = [["1", "Câble réseau", "3", "12,00", "20 %", "38,00"]]
    document_id = upload(local, invoice(FR_COLUMNS, rows, [("Total HT", "38,00 EUR")]))
    register_invoice(isolated_app["sessions"], document_id, subtotal_ht=Decimal("38.00"))
    before = snapshot(isolated_app["sessions"])
    response = local.post(f"{BASE}/{document_id}/line-items/save")
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["extraction_status"] == "partial"
    assert any("arithmétique" in r for r in detail["reasons"])
    assert snapshot(isolated_app["sessions"]) == before


def test_unread_invoice_subtotal_is_reported_not_checkable(local, isolated_app):
    document_id = upload(local, good_pdf())
    register_invoice(isolated_app["sessions"], document_id, subtotal_ht=None)
    body = local.post(f"{BASE}/{document_id}/line-items/save").json()
    assert (body["status"], body["invoice_subtotal_ht"], body["invoice_subtotal_check"]) == ("saved", None,
                                                                                            "not_checkable")


def test_partial_extraction_is_refused(local, isolated_app):
    rows = [["1", "Stylo", "10", "1,20", "20 %", "12,00"]]
    document_id = upload(local, invoice(FR_COLUMNS, rows))  # sans totaux : lignes non vérifiables
    register_invoice(isolated_app["sessions"], document_id, subtotal_ht=None)
    response = local.post(f"{BASE}/{document_id}/line-items/save")
    assert response.status_code == 422
    assert response.json()["detail"]["extraction_status"] == "partial"
    assert count(isolated_app["sessions"], InvoiceItem) == 0


def test_abstained_extraction_is_refused(local, isolated_app):
    document_id = upload(local, invoice([("Objet", 40, 200, "l")], [["Lettre sans tableau"]]))
    register_invoice(isolated_app["sessions"], document_id)
    response = local.post(f"{BASE}/{document_id}/line-items/save")
    assert response.status_code == 422 and response.json()["detail"]["extraction_status"] == "abstained"


def test_non_invoice_document_is_refused(local, isolated_app):
    document_id = upload(local, good_pdf(), document_type="purchase_order")
    response = local.post(f"{BASE}/{document_id}/line-items/save")
    assert response.status_code == 422 and response.json() == {"detail": "Cette opération est réservée aux factures."}
    assert count(isolated_app["sessions"], InvoiceItem) == 0


def test_unregistered_invoice_is_refused(local, isolated_app, monkeypatch):
    document_id = upload(local, good_pdf())
    called = []
    monkeypatch.setattr(line_item_extraction_service, "extract_line_items", lambda p: called.append(p))
    response = local.post(f"{BASE}/{document_id}/line-items/save")
    assert response.status_code == 409 and "analyze-and-save" in response.json()["detail"]
    assert called == [] and count(isolated_app["sessions"], InvoiceItem) == 0


def test_missing_document_file_and_images(local, isolated_app):
    assert local.post(f"{BASE}/99999/line-items/save").status_code == 404
    from PIL import Image
    with Image.new("RGB", (40, 20), "white") as image:
        stream = io.BytesIO()
        image.save(stream, format="PNG")
    image_id = upload(local, stream.getvalue(), name="scan.png")
    register_invoice(isolated_app["sessions"], image_id)
    assert local.post(f"{BASE}/{image_id}/line-items/save").status_code == 415


def test_values_needing_rounding_are_refused(local, isolated_app):
    rows = [["1", "Visserie fine", "2", "1,2345678", "20 %", "2,47"]]
    document_id = upload(local, invoice(FR_COLUMNS, rows, [("Total HT", "2,47 EUR")]))
    register_invoice(isolated_app["sessions"], document_id, subtotal_ht=Decimal("2.47"))
    response = local.post(f"{BASE}/{document_id}/line-items/save")
    assert response.status_code == 422
    assert any("unit_price = 1.2345678 non représentable" in r for r in response.json()["detail"]["reasons"])
    assert count(isolated_app["sessions"], InvoiceItem) == 0


def test_lines_inconsistent_with_registered_invoice_conflict(local, isolated_app):
    document_id = upload(local, good_pdf())
    register_invoice(isolated_app["sessions"], document_id, subtotal_ht=Decimal("95.00"))
    response = local.post(f"{BASE}/{document_id}/line-items/save")
    assert response.status_code == 409 and "total HT enregistré" in response.json()["detail"]
    document_id = upload(local, good_pdf())
    register_invoice(isolated_app["sessions"], document_id, currency="MAD")
    response = local.post(f"{BASE}/{document_id}/line-items/save")
    assert response.status_code == 409 and "Devise" in response.json()["detail"]
    assert count(isolated_app["sessions"], InvoiceItem) == 0


# --- Statuts, corrections humaines, atomicité --------------------------------------------------------------

@pytest.mark.parametrize("status", ["approved", "rejected"])
def test_decided_invoices_are_frozen(local, isolated_app, status):
    document_id = upload(local, good_pdf())
    register_invoice(isolated_app["sessions"], document_id, validation_status=status)
    before = snapshot(isolated_app["sessions"])
    response = local.post(f"{BASE}/{document_id}/line-items/save")
    assert response.status_code == 409
    assert snapshot(isolated_app["sessions"]) == before


def test_validation_status_and_review_flag_are_preserved(local, isolated_app, ready):
    document_id, invoice_id = ready
    assert local.post(f"{BASE}/{document_id}/line-items/save").status_code == 201
    with isolated_app["sessions"]() as db:
        stored = db.get(Invoice, invoice_id)
        assert (stored.validation_status, stored.requires_review) == ("pending", True)


def test_human_corrections_are_preserved(local, isolated_app):
    sessions = isolated_app["sessions"]
    # Correction humaine contraire aux lignes : refus, rien n'est écrasé.
    document_id = upload(local, good_pdf())
    invoice_id = register_invoice(sessions, document_id, subtotal_ht=Decimal("90.00"))
    with sessions.begin() as db:
        db.add(InvoiceCorrection(invoice_id=invoice_id, field_name="subtotal_ht", old_value="96.00",
                                 new_value="90.00", reason="Avoir déduit, vérifié sur pièce"))
    before = snapshot(sessions)
    assert local.post(f"{BASE}/{document_id}/line-items/save").status_code == 409
    assert snapshot(sessions) == before
    # Correction humaine compatible : lignes enregistrées, facture et corrections intactes.
    document_id = upload(local, good_pdf())
    invoice_id = register_invoice(sessions, document_id, supplier_name="Corrigé à la main")
    with sessions.begin() as db:
        db.add(InvoiceCorrection(invoice_id=invoice_id, field_name="supplier_name", old_value="Atelier",
                                 new_value="Corrigé à la main", reason="Raison sociale exacte"))
    before = snapshot(sessions)
    assert local.post(f"{BASE}/{document_id}/line-items/save").status_code == 201
    after = snapshot(sessions)
    assert after["invoices"] == before["invoices"] and after["invoice_corrections"] == before["invoice_corrections"]


@pytest.mark.parametrize("stage", ["flush", "commit"])
def test_failure_during_save_rolls_back_everything(local, isolated_app, ready, monkeypatch, stage):
    document_id, _ = ready
    before = snapshot(isolated_app["sessions"])
    from sqlalchemy.orm import Session

    original = getattr(Session, stage)

    def fail(session, *args, **kwargs):
        if session.new or stage == "commit":
            raise RuntimeError("panne disque simulée")
        return original(session, *args, **kwargs)
    monkeypatch.setattr(Session, stage, fail)
    response = local.post(f"{BASE}/{document_id}/line-items/save")
    monkeypatch.setattr(Session, stage, original)
    assert response.status_code == 500 and response.json() == {"detail": "Impossible d'enregistrer les lignes."}
    assert snapshot(isolated_app["sessions"]) == before


# --- Invariants de concurrence (applicatifs ; PostgreSQL réel non validé) ---------------------------------

class LockNotAvailable(Exception):
    sqlstate = "55P03"


def test_locked_invoice_maps_to_conflict(isolated_app, ready, monkeypatch, tmp_path):
    document_id, _ = ready
    extraction = good_extraction(tmp_path)

    def busy(db, document_id):
        raise OperationalError("SELECT ... FOR UPDATE NOWAIT", {}, LockNotAvailable())
    monkeypatch.setattr(service, "_locked_invoice", busy)
    with isolated_app["sessions"]() as db, pytest.raises(service.LineItemsConflict, match="en cours"):
        service.save_invoice_line_items(db, document_id, extraction)
    assert count(isolated_app["sessions"], InvoiceItem) == 0


def good_extraction(tmp_path):
    path = tmp_path / "bonne.pdf"
    path.write_bytes(good_pdf())
    result = line_item_extraction_service.extract_line_items(path)
    assert result["status"] == "complete"
    return result


@pytest.mark.parametrize("same_content", [True, False])
def test_concurrent_first_saves_are_decided_by_unique_constraint(isolated_app, ready, monkeypatch, tmp_path,
                                                                 same_content):
    """B lit « aucune ligne », A enregistre entre-temps ; l'insertion de B viole la contrainte unique."""
    document_id, _ = ready
    sessions = isolated_app["sessions"]
    extraction = good_extraction(tmp_path)
    other = copy.deepcopy(extraction)
    if not same_content:
        other["lines"][0]["description"] = "Ramette papier A3"
    with sessions() as db_a:
        assert service.save_invoice_line_items(db_a, document_id, other)["status"] == "saved"
    real = service._existing_outcome
    calls = []

    def stale_first_read(db, invoice, rows):
        calls.append(1)
        return None if len(calls) == 1 else real(db, invoice, rows)
    monkeypatch.setattr(service, "_existing_outcome", stale_first_read)
    with sessions() as db_b:
        if same_content:
            assert service.save_invoice_line_items(db_b, document_id, extraction)["status"] == "already_saved"
        else:
            with pytest.raises(service.LineItemsConflict, match="différentes"):
                service.save_invoice_line_items(db_b, document_id, extraction)
    assert len(calls) == 2  # la violation unique a bien été interceptée puis relue
    assert count(sessions, InvoiceItem) == 3 and count(sessions, ExtractionResult) == 1


def test_duplicate_line_error_detection():
    class Diag:
        constraint_name = "uq_invoice_items_invoice_line"

    class PgUnique(Exception):
        sqlstate, diag = "23505", Diag()

    class PgOther(Exception):
        sqlstate, diag = "23505", type("D", (), {"constraint_name": "ix_invoices_document_id"})()
    assert service.is_duplicate_line_error(sa.exc.IntegrityError("x", {}, PgUnique()))
    assert not service.is_duplicate_line_error(sa.exc.IntegrityError("x", {}, PgOther()))


def test_prepare_lines_rejects_duplicate_numbers_and_long_text(tmp_path):
    extraction = good_extraction(tmp_path)
    extraction["lines"][1]["line_number"] = 1
    extraction["lines"][2]["description"] = "x" * 501
    _, reasons = service.prepare_lines(extraction)
    assert any("en double : 1" in r for r in reasons) and any("dépasse 500" in r for r in reasons)


# --- Garde de la route d'écriture ---------------------------------------------------------------------------

def test_write_route_absent_from_default_application(client, isolated_app):
    paths = client.get("/openapi.json").json()["paths"]
    assert f"{BASE}/{{document_id}}/line-items/save" not in paths
    assert "get" in paths[f"{BASE}/{{document_id}}/line-items/saved"]
    assert "get" in paths[f"{BASE}/{{document_id}}/line-items"]
    assert client.post(f"{BASE}/1/line-items/save").status_code in (404, 405)


@pytest.mark.parametrize("environment,enabled,visible", [
    ("production", "true", False), ("local", "false", False), ("test", "true", False), ("local", "true", True),
])
def test_write_route_registration(environment, enabled, visible):
    env = {**os.environ, "APP_ENV": environment, "AUTH_ENABLED": "true", "ENABLE_LOCAL_INVOICE_CORRECTIONS": enabled}
    code = ("from backend.app.main import app; "
            "print('/api/v1/documents/{document_id}/line-items/save' in app.openapi()['paths'])")
    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == str(visible)


@pytest.mark.parametrize("environment,enabled", [("production", True), ("local", False)])
def test_runtime_gate_blocks_writes(local, isolated_app, ready, monkeypatch, environment, enabled):
    document_id, _ = ready
    monkeypatch.setattr(settings, "APP_ENV", environment)
    monkeypatch.setattr(settings, "ENABLE_LOCAL_INVOICE_CORRECTIONS", enabled)
    before = snapshot(isolated_app["sessions"])
    assert local.post(f"{BASE}/{document_id}/line-items/save").status_code == 404
    assert snapshot(isolated_app["sessions"]) == before


def test_remote_or_proxied_clients_rejected(write_app, isolated_app, ready):
    document_id, _ = ready
    with TestClient(write_app, base_url="http://127.0.0.1", client=("192.0.2.10", 50000)) as remote:
        assert remote.post(f"{BASE}/{document_id}/line-items/save").status_code == 404
    with TestClient(write_app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as proxied:
        response = proxied.post(f"{BASE}/{document_id}/line-items/save", headers={"X-Forwarded-For": "1.2.3.4"})
        assert response.status_code == 404
    assert count(isolated_app["sessions"], InvoiceItem) == 0


def test_saved_read_route_errors(local, isolated_app):
    assert local.get(f"{BASE}/99999/line-items/saved").status_code == 404
    document_id = upload(local, good_pdf())
    assert local.get(f"{BASE}/{document_id}/line-items/saved").status_code == 404
    register_invoice(isolated_app["sessions"], document_id)
    response = local.get(f"{BASE}/{document_id}/line-items/saved")
    assert response.status_code == 404 and response.json() == {"detail": "Aucune ligne enregistrée pour cette facture."}


# --- Migration additive (hors ligne, aucune base réelle) --------------------------------------------------

REVISION, PARENT = "7c2a91d4e5b3", "0957f1ca8158"


def test_migration_is_single_head_and_additive(monkeypatch):
    script = ScriptDirectory.from_config(Config("alembic.ini"))
    heads = script.get_heads()
    assert len(heads) == 1
    assert REVISION in {step.revision for step in script.iterate_revisions(heads[0], "base")}
    revision = script.get_revision(REVISION)
    assert revision.down_revision == PARENT
    operations = []

    class Recorder:
        def __getattr__(self, name):
            return lambda *args, **kwargs: operations.append((name, args, kwargs))
    monkeypatch.setattr(revision.module, "op", Recorder())
    revision.module.upgrade()
    upgrade_ops = [name for name, *_ in operations]
    assert set(upgrade_ops) == {"add_column", "create_check_constraint", "create_unique_constraint"}
    assert all(args[0] == "invoice_items" for name, args, _ in operations if name == "add_column")
    added = {args[1].name: args[1] for name, args, _ in operations if name == "add_column"}
    model = InvoiceItem.__table__
    for name, column in added.items():
        assert column.nullable is True
        widened = {"vat_amount": "NUMERIC(18, 2)"}
        assert column.type.compile(dialect=postgresql.dialect()) == widened.get(
            name, model.c[name].type.compile(dialect=postgresql.dialect()))
    assert set(added) == {"reference", "unit", "discount_percent", "vat_rate", "vat_amount", "confidence",
                          "source", "extraction_version"}
    model_checks = {c.name: str(c.sqltext) for c in model.constraints if isinstance(c, sa.CheckConstraint)}
    migration_checks = {args[0]: args[2] for name, args, _ in operations if name == "create_check_constraint"}
    assert migration_checks == model_checks
    [unique] = [args for name, args, _ in operations if name == "create_unique_constraint"]
    assert unique == ("uq_invoice_items_invoice_line", "invoice_items", ["invoice_id", "line_number"])
    model_unique = [c for c in model.constraints if isinstance(c, sa.UniqueConstraint)]
    assert [(c.name, [col.name for col in c.columns]) for c in model_unique] == [
        ("uq_invoice_items_invoice_line", ["invoice_id", "line_number"])]
    operations.clear()
    revision.module.downgrade()
    dropped_columns = {args[1] for name, args, _ in operations if name == "drop_column"}
    assert dropped_columns == set(added) and "drop_table" not in {n for n, *_ in operations}


def test_postgresql_sql_is_generated_offline_without_destruction(monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql+psycopg://offline.invalid/audit")

    def forbid_connect(*args, **kwargs):
        raise AssertionError("Génération SQL hors ligne : aucune connexion autorisée.")
    monkeypatch.setattr(sa.engine.Engine, "connect", forbid_connect)
    buffer = io.StringIO()
    command.upgrade(Config("alembic.ini", output_buffer=buffer), f"{PARENT}:{REVISION}", sql=True)
    sql = buffer.getvalue()
    assert "DROP " not in sql and "CREATE TABLE" not in sql
    assert sql.count("ALTER TABLE invoice_items ADD COLUMN") == 8
    assert "ALTER TABLE invoice_items ADD CONSTRAINT uq_invoice_items_invoice_line UNIQUE (invoice_id, line_number)" in sql
    assert "ADD CONSTRAINT ck_invoice_items_confidence CHECK (confidence IN ('high', 'medium', 'low'))" in sql
    for table in ("documents", "invoices", "extraction_results", "invoice_corrections", "invoice_validation_events"):
        assert f"ALTER TABLE {table} " not in sql
    assert "UPDATE alembic_version SET version_num='7c2a91d4e5b3'" in sql
