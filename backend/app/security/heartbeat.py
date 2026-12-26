from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.auth import ServiceHeartbeat


def beat(sessions, service: str, instance_id: str) -> None:
    """Enregistre un battement ; silencieux en cas d'échec (le service surveillé ne doit pas s'arrêter pour une métrique)."""
    try:
        with sessions() as db:
            row = db.get(ServiceHeartbeat, (service, instance_id))
            now = datetime.now(timezone.utc)
            if row is None:
                db.add(ServiceHeartbeat(service=service, instance_id=instance_id, last_seen_at=now))
            else:
                row.last_seen_at = now
            db.commit()
    except Exception:  # noqa: BLE001
        pass


def latest(db: Session, service: str, now=None):
    now = now or datetime.now(timezone.utc)
    ages = []
    for row in db.scalars(select(ServiceHeartbeat).where(ServiceHeartbeat.service == service)):
        seen = row.last_seen_at if row.last_seen_at.tzinfo else row.last_seen_at.replace(tzinfo=timezone.utc)
        ages.append((now - seen).total_seconds())
    return min(ages) if ages else None
