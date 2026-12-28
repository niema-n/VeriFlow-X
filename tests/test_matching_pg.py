"""SM.33 : concurrence, idempotence, tableau de bord et migration sur un PostgreSQL JETABLE (schéma temporaire).

Actif seulement avec VERIFLOW_P11_TEST_POSTGRES_URL ; sinon ignoré.
"""

import os
import subprocess
import sys
import threading
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from backend.app.db.database import Base
from backend.app.models import Document, MatchingRun
from backend.app.services import dashboard_summary, matching_run_service, matching_source_service
from test_matching_b2 import delivery, dn_line, inv_line, invoice, order, po_line


PG_URL = os.environ.get("VERIFLOW_P11_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not PG_URL, reason="PostgreSQL jetable non fourni.")
ROOT = Path(__file__).resolve().parents[1]


def scoped(schema):
    return sa.create_engine(PG_URL, connect_args={"options": f"-c search_path={schema} -c lock_timeout=15000"})


@pytest.fixture
def pg():
    schema = "sm_" + uuid4().hex
    admin = sa.create_engine(PG_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(sa.schema.CreateSchema(schema))
    engine = scoped(schema)
    try:
        yield {"engine": engine, "schema": schema}
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(sa.schema.DropSchema(schema, cascade=True))
        admin.dispose()


def seed(engine, invoices=2):
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        rows = [Document(filename="bc.pdf", document_type="purchase_order", supplier="S"),
                *[Document(filename=f"f{i}.pdf", document_type="invoice", supplier="S") for i in range(invoices)]]
        db.add_all(rows)
        db.commit()
        return rows[0].id, [row.id for row in rows[1:]]


def inputs(invoice_id, order_id, quantity="10"):
    return {"invoice": {**invoice([inv_line(1, "A-1", "Article", quantity, "4.00")]), "document_id": invoice_id},
            "orders": [{**order([po_line(1, "A-1", "Article", "10", "4.00")]), "document_id": order_id}],
            "deliveries": [delivery([dn_line(1, "A-1", "Article", "10")], document_id=order_id)]}


def record_together(engine, order_id, invoice_ids):
    barrier, results, errors = threading.Barrier(len(invoice_ids)), [], []

    def work(invoice_id):
        try:
            data = inputs(invoice_id, order_id)
            with Session(engine) as db:
                barrier.wait()
                run, result, created = matching_run_service.record(
                    db, invoice_id, [order_id], [], lambda: matching_source_service.evaluate(db, data), "essai")
                results.append((invoice_id, run.id, result["status"], created))
        except Exception as error:  # pragma: no cover - rapporté par l'assertion
            errors.append(repr(error))

    threads = [threading.Thread(target=work, args=(i,)) for i in invoice_ids]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert not errors, errors
    return results


def test_simultaneous_identical_records_create_one_run(pg):
    order_id, (invoice_id,) = seed(pg["engine"], 1)
    results = record_together(pg["engine"], order_id, [invoice_id] * 6)
    assert sum(created for *_, created in results) == 1 and len({run for _, run, *_ in results}) == 1
    with Session(pg["engine"]) as db:
        assert db.scalar(sa.select(sa.func.count()).select_from(MatchingRun)) == 1


def test_simultaneous_invoices_on_one_order_cannot_both_be_consistent(pg):
    for _ in range(5):
        order_id, ids = seed(pg["engine"], 2)
        results = record_together(pg["engine"], order_id, ids)
        assert sorted(status for _, _, status, _ in results) == ["consistent", "discrepancies"], results


def test_decisions_and_dashboard_on_postgresql(pg):
    order_id, (invoice_id, _) = seed(pg["engine"])
    with Session(pg["engine"]) as db:
        run, _, _ = matching_run_service.record(
            db, invoice_id, [order_id], [], lambda: matching_source_service.evaluate(db, inputs(invoice_id, order_id)),
            "auteur")
        assert dashboard_summary.summary(db, dashboard_summary.Filters())["matching"]["invoices"] == 1
        db.rollback()
        matching_run_service.decide(db, run.id, "approve", "", 1, "valideur", True)
        with pytest.raises(matching_run_service.DecisionRefused):
            matching_run_service.decide(db, run.id, "cancel", "Justification suffisante", 1, "valideur", True)
        matching_run_service.decide(db, run.id, "cancel", "Justification suffisante", 2, "valideur", True)
        assert matching_run_service.search(db, q="#" + str(invoice_id), decision="cancelled")["total"] == 1
        assert dashboard_summary.summary(db, dashboard_summary.Filters())["matching"]["invoices"] == 0


def alembic(schema, *args):
    environment = {**os.environ, "DATABASE_URL": PG_URL, "PGOPTIONS": f"-c search_path={schema}"}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=ROOT, env=environment, capture_output=True,
                          text=True, timeout=120)


def test_migration_keeps_existing_runs_and_refuses_to_lose_decisions(pg):
    schema, engine = pg["schema"], pg["engine"]
    done = alembic(schema, "upgrade", "b8f4c2d9e1a7")
    assert done.returncode == 0, done.stderr[-2000:]
    with engine.begin() as db:
        document = db.execute(sa.text(
            "insert into documents(filename, document_type, supplier, status, created_at) "
            "values ('a.pdf', 'invoice', 'S', 'registered', now()) returning id")).scalar()
        db.execute(sa.text(
            "insert into matching_runs(invoice_document_id, purchase_order_document_id, delivery_note_document_ids, "
            "status, lines_total, lines_matched, lines_discrepancy, requires_review, anomaly_codes, created_at) "
            "values (:d, :d, '[]', 'consistent', 2, 2, 0, false, '[]', now())"), {"d": document})
    assert alembic(schema, "upgrade", "head").returncode == 0
    with Session(engine) as db:
        run = db.scalar(sa.select(MatchingRun))
        assert (run.lines_total, run.decision, run.result) == (2, None, None)
        assert matching_run_service.search(db)["items"][0]["version"] == 1
        with pytest.raises(matching_run_service.DecisionRefused):
            matching_run_service.decide(db, run.id, "approve", "", 1, None, True)  # ancien : sans détail
    assert alembic(schema, "downgrade", "b8f4c2d9e1a7").returncode == 0
    assert alembic(schema, "upgrade", "head").returncode == 0
    with engine.begin() as db:
        db.execute(sa.text("update matching_runs set decision = 'approved'"))
    refused = alembic(schema, "downgrade", "b8f4c2d9e1a7")
    assert refused.returncode != 0 and "Retour arrière refusé" in refused.stderr
    check = alembic(schema, "check")
    assert check.returncode == 0 or "matching_runs" not in check.stdout + check.stderr, check.stdout[-2000:]
