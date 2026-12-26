import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.db.database import get_db
from backend.app.models.ingestion_job import IngestionJob
from backend.app.security import heartbeat, metrics


router = APIRouter(
    tags=["System"],
)


@router.get("/health")
def health_check():
    # Le moteur n'est signalé que lorsqu'il s'écarte du défaut : l'interface l'affiche comme profil expérimental.
    experimental = {} if settings.DOCUMENT_ENGINE == "legacy" else {"document_engine": settings.DOCUMENT_ENGINE}
    return {**experimental,
        "status": "healthy",
        "application": settings.APP_NAME,
        "version": settings.APP_VERSION,
    }


@router.get("/health/ready", summary="Disponibilité : la base répond (sans détail pour un appelant anonyme)")
def readiness(response: Response, db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        response.status_code = 503
        return {"status": "not_ready"}
    return {"status": "ready"}


@router.get("/system/info")
def system_info():
    return {
        "project": settings.APP_NAME,
        "backend": "FastAPI",
        "version": settings.APP_VERSION,
        "modules": [
            "Document Management",
            "OCR & Extraction",
            "Smart Matching",
            "Risk Detection",
            "Approval Workflow",
            "AI Analytics",
        ],
    }


def _migrations(db: Session) -> dict:
    try:
        current = db.scalar(text("SELECT version_num FROM alembic_version"))
    except Exception:  # noqa: BLE001
        db.rollback()
        return {"status": "unknown", "current": None, "head": None}
    head = None
    try:
        from pathlib import Path

        from alembic.config import Config
        from alembic.script import ScriptDirectory

        root = Path(__file__).resolve().parents[4]
        config = Config(str(root / "alembic.ini"))
        config.set_main_option("script_location", str(root / "backend" / "alembic"))
        head = ScriptDirectory.from_config(config).get_current_head()
    except Exception:  # noqa: BLE001
        pass
    return {"status": "unknown" if head is None else ("ok" if head == current else "behind"), "current": current, "head": head}


def _service(db: Session, name: str, stale_after: float) -> dict:
    age = heartbeat.latest(db, name)
    if age is None:
        return {"status": "never_seen", "last_seen_age_seconds": None}
    return {"status": "ok" if age <= stale_after else "stale", "last_seen_age_seconds": round(age, 1)}


@router.get("/system/status", summary="État réel : API, base, migrations, worker, planificateur, file d'attente")
def system_status(db: Session = Depends(get_db)):
    started = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
        database = {"status": "ok", "latency_ms": round((time.perf_counter() - started) * 1000, 1)}
    except Exception:  # noqa: BLE001
        db.rollback()
        return {"api": {"status": "ok"}, "database": {"status": "down"}}
    queue = {status: count for status, count in db.execute(select(IngestionJob.status, func.count()).group_by(IngestionJob.status))}
    scheduler = {"enabled": settings.CONNECTOR_SCHEDULER_ENABLED, **_service(db, "scheduler", settings.CONNECTOR_SCHEDULER_TICK_SECONDS * 3 + 30)}
    if not settings.CONNECTOR_SCHEDULER_ENABLED:
        scheduler["status"] = "disabled"
    return {"checked_at": datetime.now(timezone.utc), "api": {"status": "ok", "version": settings.APP_VERSION, "env": settings.APP_ENV,
            "uptime_seconds": int(time.time() - metrics.STARTED)}, "auth": {"enabled": settings.AUTH_ENABLED},
            "database": database, "migrations": _migrations(db), "worker": _service(db, "worker", 30),
            "scheduler": scheduler, "queue": {"jobs_by_status": queue}}


@router.get("/system/metrics", summary="Métriques de requêtes du processus API (comptes, p50 et p95 par route)")
def system_metrics():
    return metrics.snapshot()
