"""P5.10 — preuve que la course du planificateur était réelle, puis qu'elle est fermée.

Quatre processus tentent simultanément de démarrer une exécution pour le MÊME connecteur, 25 fois par mode :
  - « ancien »  : contrôle « lire puis écrire » d'origine (aucun verrou, aucun index) ;
  - « verrou »  : begin_run actuel (verrou de ligne) sans l'index unique ;
  - « complet » : begin_run actuel + index unique partiel (état livré).
Une base jetable est créée sur le cluster PostgreSQL ISOLÉ (jamais sur une base existante), puis supprimée.

    VERIFLOW_P11_TEST_POSTGRES_URL=postgresql+psycopg://runner@127.0.0.1:55460/veriflow_p11_test python scripts/p5_race_probe.py
"""

import json
import multiprocessing
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("AUTH_ENABLED", "false")

from sqlalchemy import create_engine, func, select, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

TRIALS, WORKERS, CONNECTOR = 25, 4, "c0ffee" + "0" * 26


def worker(url, mode, start, end):
    from backend.app.models.connector import ConnectorConfig, ConnectorSyncRun
    from backend.app.services import connector_control_service as control

    class Store:
        def client(self, provider): return {}
        def read(self, connector_id): return {"access_token": "x", "expires_at": 9e12}

    def old_begin(db, row):
        running = db.scalars(select(ConnectorSyncRun).where(ConnectorSyncRun.connector_id == row.id, ConnectorSyncRun.status == "running")).all()
        if running:
            return False
        db.add(ConnectorSyncRun(connector_id=row.id, status="running", started_at=datetime.now(timezone.utc), trigger="scheduled"))
        db.commit()
        return True

    engine = create_engine(url)
    for _ in range(TRIALS):
        start.wait(timeout=120)
        with sessionmaker(bind=engine)() as db:
            row = db.get(ConnectorConfig, CONNECTOR)
            try:
                old_begin(db, row) if mode == "ancien" else control.begin_run(db, row, Store(), trigger="scheduled")
            except Exception:  # noqa: BLE001 - refus attendu (409) ou violation d'unicité
                db.rollback()
        end.wait(timeout=120)


def main() -> int:
    url = os.environ.get("VERIFLOW_P11_TEST_POSTGRES_URL")
    if not url or ":55460/" not in url:
        raise SystemExit("Refusé : définir VERIFLOW_P11_TEST_POSTGRES_URL sur le cluster isolé (port 55460).")
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    probe_url = url.rsplit("/", 1)[0] + "/veriflow_race_probe"
    with admin.connect() as conn:
        conn.execute(text("DROP DATABASE IF EXISTS veriflow_race_probe"))
        conn.execute(text("CREATE DATABASE veriflow_race_probe"))
    from backend.app.db.database import Base
    from backend.app.models.connector import ConnectorConfig, ConnectorSyncRun

    engine = create_engine(probe_url)
    Base.metadata.create_all(engine, tables=[ConnectorConfig.__table__, ConnectorSyncRun.__table__])
    with engine.begin() as conn:
        conn.execute(text("DROP INDEX IF EXISTS uq_connector_one_running"))
        conn.execute(text("DELETE FROM connector_sync_runs"))
    factory = sessionmaker(bind=engine)
    with factory.begin() as db:
        db.add(ConnectorConfig(id=CONNECTOR, provider="google_drive", name="course", scope={"folder_id": "x"}, supplier="s", document_type="invoice",
                               created_at=datetime.now(timezone.utc)))
    results = {}
    context = multiprocessing.get_context("spawn")
    for mode in ("ancien", "verrou", "complet"):
        with engine.begin() as conn:
            conn.execute(text("DROP INDEX IF EXISTS uq_connector_one_running"))
            if mode == "complet":
                conn.execute(text("CREATE UNIQUE INDEX uq_connector_one_running ON connector_sync_runs (connector_id) WHERE status = 'running'"))
        start, end = context.Barrier(WORKERS + 1), context.Barrier(WORKERS + 1)
        processes = [context.Process(target=worker, args=(probe_url, mode, start, end)) for _ in range(WORKERS)]
        for p in processes:
            p.start()
        double_runs = 0
        for _ in range(TRIALS):
            with engine.begin() as conn:
                conn.execute(text("DELETE FROM connector_sync_runs"))
            start.wait(timeout=120)
            end.wait(timeout=120)
            with factory() as db:
                running = db.scalar(select(func.count()).select_from(ConnectorSyncRun).where(ConnectorSyncRun.status == "running"))
            double_runs += 1 if running > 1 else 0
        for p in processes:
            p.join(60)
        results[mode] = {"trials": TRIALS, "parallel_processes": WORKERS, "trials_with_more_than_one_running_run": double_runs}
        print(f"{mode:8s}: {double_runs}/{TRIALS} essais avec plusieurs exécutions simultanées pour un même connecteur")
    engine.dispose()
    with admin.connect() as conn:
        conn.execute(text("DROP DATABASE veriflow_race_probe WITH (FORCE)"))
    out = ROOT / "data" / "p5" / "scheduler-race-probe.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"generated_at": datetime.now(timezone.utc).isoformat(), "database": "base jetable sur le cluster isolé, supprimée", "modes": results}, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
