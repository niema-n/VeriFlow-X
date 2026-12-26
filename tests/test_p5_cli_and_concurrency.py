"""P5.1/P5.10 — CLI de comptes (sans identifiant par défaut) et concurrence du planificateur sur PostgreSQL isolé (processus réels)."""

import multiprocessing
import os
import sys
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from backend.app.models.auth import AuditEvent, User

PG_URL = os.environ.get("VERIFLOW_P11_TEST_POSTGRES_URL")
needs_pg = pytest.mark.skipif(not PG_URL, reason="PostgreSQL isolé non configuré")


def test_no_default_account_exists_in_any_migration_or_seed():
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[1]
    sources = [p for p in (root / "backend").rglob("*.py") if "cli_users" not in p.name and "test" not in p.name]
    offenders = [p.name for p in sources if "INSERT INTO users" in p.read_text(encoding="utf-8", errors="ignore")
                 or "default_password" in p.read_text(encoding="utf-8", errors="ignore").lower()]
    assert offenders == []


def test_bootstrap_cli_creates_the_first_admin_once(isolated_app, monkeypatch, tmp_path, capsys):
    from backend.app import cli_users
    from backend.app.security import passwords

    monkeypatch.setattr(passwords, "SCRYPT_LOG_N", 10)
    monkeypatch.setattr(cli_users, "SessionLocal", isolated_app["sessions"])
    secret = tmp_path / "pw.txt"
    secret.write_text("Premier-Admin-2026-Solide\n", encoding="utf-8")
    assert cli_users.main(["bootstrap", "--username", "Admin.Principal", "--password-file", str(secret)]) == 0
    assert "Premier-Admin" not in capsys.readouterr().out  # jamais affiché
    with isolated_app["sessions"]() as db:
        user = db.scalar(select(User))
        assert user.username == "admin.principal" and user.role == "admin" and user.must_change_password is True
        assert "Premier-Admin" not in user.password_hash and passwords.verify_password("Premier-Admin-2026-Solide", user.password_hash)
        assert db.scalar(select(AuditEvent.action)) == "user.create"
    with pytest.raises(SystemExit):  # un second « bootstrap » est refusé
        cli_users.main(["bootstrap", "--username", "autre", "--password-file", str(secret)])
    weak = tmp_path / "weak.txt"
    weak.write_text("court", encoding="utf-8")
    with pytest.raises(SystemExit):
        cli_users.main(["create", "--username", "weak.user", "--role", "operator", "--password-file", str(weak)])


# --- concurrence : N processus tentent de démarrer une exécution pour le même connecteur -------------------------

def _try_begin(url, connector_id, barrier, queue):
    sys.path.insert(0, os.getcwd())
    from backend.app.models.connector import ConnectorConfig
    from backend.app.services import connector_control_service as control

    class Store:
        def client(self, provider): return {}
        def read(self, connector_id): return {"access_token": "x", "expires_at": 9e12}

    engine = create_engine(url)
    with sessionmaker(bind=engine)() as db:
        row = db.get(ConnectorConfig, connector_id)
        barrier.wait(timeout=30)
        try:
            queue.put(("run", control.begin_run(db, row, Store(), trigger="scheduled")))
        except control.ControlError as error:
            queue.put(("refused", error.status))


@needs_pg
def test_only_one_process_wins_the_sync_run(monkeypatch):
    from backend.app.models.connector import ConnectorConfig, ConnectorSyncRun
    from backend.app.db.database import Base

    engine = create_engine(PG_URL)
    Base.metadata.create_all(engine, tables=[ConnectorConfig.__table__, ConnectorSyncRun.__table__])
    factory = sessionmaker(bind=engine)
    connector_id = "c0ffee" + "0" * 26
    with factory.begin() as db:
        db.query(ConnectorSyncRun).filter_by(connector_id=connector_id).delete()
        db.query(ConnectorConfig).filter_by(id=connector_id).delete()
        db.add(ConnectorConfig(id=connector_id, provider="google_drive", name="concurrence", scope={"folder_id": "x"}, supplier="s",
                               document_type="invoice", created_at=datetime.now(timezone.utc)))
    context = multiprocessing.get_context("spawn")
    barrier, queue = context.Barrier(4), context.Queue()
    processes = [context.Process(target=_try_begin, args=(PG_URL, connector_id, barrier, queue)) for _ in range(4)]
    for p in processes: p.start()
    results = [queue.get(timeout=60) for _ in processes]
    for p in processes: p.join(30)
    try:
        assert sorted(kind for kind, _ in results) == ["refused", "refused", "refused", "run"], results
        with factory() as db:
            assert db.scalar(select(func.count()).select_from(ConnectorSyncRun).where(
                ConnectorSyncRun.connector_id == connector_id, ConnectorSyncRun.status == "running")) == 1
    finally:
        with factory.begin() as db:
            db.query(ConnectorSyncRun).filter_by(connector_id=connector_id).delete()
            db.query(ConnectorConfig).filter_by(id=connector_id).delete()


def _write_audit(url, index, barrier, marker):
    sys.path.insert(0, os.getcwd())
    from backend.app.security import audit

    engine = create_engine(url)
    with sessionmaker(bind=engine)() as db:
        barrier.wait(timeout=30)
        for n in range(5):
            audit.record(db, f"concurrency.{marker}", "success", username=f"p{index}", detail={"n": n})


@needs_pg
def test_audit_chain_stays_valid_under_concurrent_writers():
    from backend.app.security import audit
    from backend.app.db.database import Base

    engine = create_engine(PG_URL)
    Base.metadata.create_all(engine, tables=[AuditEvent.__table__])
    context = multiprocessing.get_context("spawn")
    barrier, marker = context.Barrier(4), __import__("uuid").uuid4().hex[:10]  # la table persiste entre exécutions : on compte par marqueur unique
    processes = [context.Process(target=_write_audit, args=(PG_URL, i, barrier, marker)) for i in range(4)]
    for p in processes: p.start()
    for p in processes: p.join(120)
    with sessionmaker(bind=engine)() as db:
        written = db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action == f"concurrency.{marker}"))
        assert written == 20
        assert audit.verify_chain(db)["valid"] is True
