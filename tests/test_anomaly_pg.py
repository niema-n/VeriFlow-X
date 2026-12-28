"""ANO.10 / ANO.18 : concurrence, idempotence, tableau de bord et migration sur un PostgreSQL JETABLE.

Actif seulement avec VERIFLOW_P11_TEST_POSTGRES_URL ; sinon ignoré.
"""

import threading

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from backend.app.db.database import Base
from backend.app.models import Anomaly, AnomalyEvent
from backend.app.services import anomaly_center_service as center
from backend.app.services import dashboard_summary
from test_anomaly_center import add_invoice
from test_matching_pg import PG_URL, alembic, pg  # noqa: F401  (pg : schéma temporaire)


pytestmark = pytest.mark.skipif(not PG_URL, reason="PostgreSQL jetable non fourni.")


def together(count, work):
    barrier, results, errors = threading.Barrier(count), [], []

    def run():
        try:
            barrier.wait()
            results.append(work())
        except Exception as error:  # pragma: no cover - rapporté par l'assertion
            errors.append(error)

    threads = [threading.Thread(target=run) for _ in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    return results, errors


def seed(engine):
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        add_invoice(db, number="P-1", total="200.00")
        add_invoice(db, number="P-2", supplier="Autre", total="6.00", subtotal="5.00", vat="1.00", currency="ZZZ")
        add_invoice(db, number="P-3")
        add_invoice(db, number="P-3")
        db.commit()


def test_simultaneous_synchronisations_create_each_anomaly_once(pg):  # noqa: F811
    for _ in range(3):
        engine = pg["engine"]
        seed(engine)

        def sync():
            with Session(engine) as db:
                return center.synchronise(db)

        _, errors = together(6, sync)
        assert not errors, errors
        with Session(engine) as db:
            anomalies = db.scalars(sa.select(Anomaly)).all()
            assert len(anomalies) == len({a.fingerprint for a in anomalies}) == 3
            assert db.scalar(sa.select(sa.func.count()).select_from(AnomalyEvent)) == 3
        Base.metadata.drop_all(engine)


def test_simultaneous_decisions_apply_once_and_dashboard_matches(pg):  # noqa: F811
    engine = pg["engine"]
    seed(engine)
    with Session(engine) as db:
        center.synchronise(db)
        target = db.scalar(sa.select(Anomaly.id).order_by(Anomaly.id).limit(1))
        block = center.dashboard_block(db, {})
        assert block["total"] == center.search(db)["total"] == 3
        db.rollback()
        dashboard_summary.summary(db, dashboard_summary.Filters())  # l'agrégat SQL reste exécutable

    def decide():
        with Session(engine) as db:
            return center.act(db, target, "resolve", actor="v", reason="Décision concurrente", expected_version=1)

    results, errors = together(5, decide)
    assert len(results) == 1 and len(errors) == 4, (results, errors)
    assert all(isinstance(e, center.Refused) and e.status == 409 for e in errors), errors


def test_migration_from_scratch_and_refusal_to_lose_decisions(pg):  # noqa: F811
    schema, engine = pg["schema"], pg["engine"]
    assert alembic(schema, "upgrade", "head").returncode == 0
    assert alembic(schema, "downgrade", "c3a7f1d9e5b2").returncode == 0
    assert alembic(schema, "upgrade", "head").returncode == 0
    with Session(engine) as db:
        add_invoice(db, number="G-1", total="200.00")
        db.commit()
        center.synchronise(db)
        anomaly = db.scalar(sa.select(Anomaly.id))
        db.rollback()
        center.act(db, anomaly, "comment", actor="v", reason="Contrôle en cours chez le fournisseur")
    refused = alembic(schema, "downgrade", "c3a7f1d9e5b2")
    assert refused.returncode != 0 and "Retour arrière refusé" in refused.stderr
    check = alembic(schema, "check")
    assert "anomal" not in (check.stdout + check.stderr).lower() or check.returncode == 0, check.stdout[-1500:]
