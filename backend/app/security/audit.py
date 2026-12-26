"""Journal d'audit chaîné : jamais de secret ni de contenu de document ; corrélation par identifiant de requête."""

import contextvars
import hashlib
import json
import logging
import re
from datetime import datetime, timezone

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.app.models.auth import AuditEvent

correlation_id = contextvars.ContextVar("correlation_id", default=None)
log = logging.getLogger("veriflow.audit")
GENESIS = "0" * 64
FORBIDDEN_KEYS = re.compile(r"token|secret|password|passwd|authorization|cookie|code|verifier|key|csrf|text|content", re.I)
ADVISORY_LOCK = 5150001


def sanitize(detail: dict | None) -> str | None:
    if not detail:
        return None
    clean = {}
    for key, value in list(detail.items())[:20]:
        if FORBIDDEN_KEYS.search(str(key)):
            continue
        clean[str(key)[:40]] = value if isinstance(value, (int, float, bool, type(None))) else str(value)[:200]
    return json.dumps(clean, ensure_ascii=False, sort_keys=True)[:2000]


def _digest(prev: str, fields: dict) -> str:
    return hashlib.sha256((prev + json.dumps(fields, sort_keys=True, ensure_ascii=False, default=str)).encode("utf-8")).hexdigest()


def _fields(event) -> dict:
    return {"t": event.occurred_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f"), "c": event.correlation_id,
            "u": event.actor_user_id, "n": event.actor_username, "r": event.actor_role, "a": event.action,
            "rt": event.resource_type, "ri": event.resource_id, "o": event.outcome, "d": event.detail, "ip": event.client_ip}


def record(db: Session, action: str, outcome: str = "success", *, actor=None, resource_type=None, resource_id=None,
           detail: dict | None = None, client_ip: str | None = None, username: str | None = None) -> None:
    """Écrit un événement dans une session dédiée (valide même si la requête échoue). Ne lève jamais : l'échec est journalisé."""
    try:
        with Session(bind=db.get_bind(), autoflush=False) as session:
            if session.get_bind().dialect.name == "postgresql":
                session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": ADVISORY_LOCK})
            previous = session.scalar(select(AuditEvent.event_hash).order_by(AuditEvent.id.desc()).limit(1)) or GENESIS
            event = AuditEvent(
                occurred_at=datetime.now(timezone.utc), correlation_id=correlation_id.get(),
                actor_user_id=getattr(actor, "user_id", None), actor_username=(getattr(actor, "username", None) or username),
                actor_role=getattr(actor, "role", None), action=action[:64], resource_type=resource_type,
                resource_id=None if resource_id is None else str(resource_id)[:64], outcome=outcome, detail=sanitize(detail),
                client_ip=client_ip, prev_hash=previous, event_hash="")
            event.event_hash = _digest(previous, _fields(event))
            session.add(event)
            session.commit()
    except Exception:  # noqa: BLE001 - l'audit ne doit jamais casser la requête, mais l'échec doit se voir
        log.error("audit_write_failed action=%s", action)


def verify_chain(db: Session, limit: int = 100000) -> dict:
    previous, count = GENESIS, 0
    for event in db.scalars(select(AuditEvent).order_by(AuditEvent.id).limit(limit)):
        occurred = event.occurred_at if event.occurred_at.tzinfo else event.occurred_at.replace(tzinfo=timezone.utc)
        event.occurred_at = occurred
        if event.prev_hash != previous or event.event_hash != _digest(previous, _fields(event)):
            return {"valid": False, "checked": count, "first_invalid_id": event.id}
        previous, count = event.event_hash, count + 1
    db.rollback()
    return {"valid": True, "checked": count, "first_invalid_id": None}


class RedactingFilter(logging.Filter):
    """Retire des messages de journal tout motif ressemblant à un jeton, un secret ou un cookie ; ajoute l'identifiant de corrélation."""

    PATTERN = re.compile(r"(?i)(token|secret|password|authorization|cookie|code_verifier|client_secret|refresh_token|access_token)(\s*[=:]\s*)[^\s,;&\"']+")

    QUERY = re.compile(r"(?i)([?&](?:code|state|access_token|refresh_token|id_token|token)=)[^\s&\"']+")  # paramètres OAuth dans les journaux d'accès

    def redact(self, text: str) -> str:
        return self.QUERY.sub(r"\1[masqué]", self.PATTERN.sub(r"\1\2[masqué]", text))

    def filter(self, record):
        if record.name == "uvicorn.access" and isinstance(record.args, tuple) and len(record.args) == 5:
            record.args = tuple(self.redact(item) if isinstance(item, str) else item for item in record.args)
        else:
            record.msg = self.redact(str(record.getMessage()))
            record.args = ()
        record.correlation_id = correlation_id.get() or "-"
        return True
