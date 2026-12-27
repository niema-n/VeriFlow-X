"""Dépendance d'autorisation appliquée à TOUS les routeurs : classification fermée par défaut, session, CSRF, origine, permission."""

from dataclasses import dataclass, field
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.db.database import get_db
from backend.app.security import audit, rbac, sessions

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
HEAVY_PERMISSIONS = {"documents:write", "documents:ocr", "captures:use"}  # limitées par compte (HEAVY_REQUESTS_PER_MINUTE)
# Flux continus, peu coûteux : leur propre limite par SESSION (le double par compte), au lieu de celle des opérations
# lourdes (imports, OCR, vidéo) qu'ils épuisaient en 30 secondes. Toute autre route garde la limite générale.
STREAM_LIMITS = {
    ("POST", "/captures/preview"): ("preview", 180),
    ("GET", "/captures/pairing/{session_id}"): ("signal", 90),
    ("GET", "/captures/pairing/{session_id}/photo"): ("signal", 90),
    ("POST", "/captures/pairing/{session_id}/answer"): ("signal", 90),
    ("POST", "/captures/pairing/{session_id}/close"): ("signal", 90),
}
ALLOWED_WHILE_PASSWORD_CHANGE = {("GET", "/auth/me"), ("POST", "/auth/logout"), ("POST", "/auth/password")}
# Accès à enregistrer dans le journal d'audit dès que la permission est accordée.
AUDIT_ACTIONS = {
    ("GET", "/exports/invoices.json"): "export.json", ("GET", "/exports/invoices.csv"): "export.csv",
    ("GET", "/documents/{document_id}/download"): "document.download", ("GET", "/documents/{document_id}/ocr"): "document.forced_ocr",
    ("GET", "/documents/{document_id}/text-provenance/export"): "document.text_export",
    ("POST", "/documents/{document_id}/reextract"): "document.reextract",
    ("POST", "/documents/{document_id}/line-review"): "lines.review_open",
    ("PATCH", "/documents/{document_id}/line-review/lines/{line_number}"): "lines.correct",
    ("POST", "/documents/{document_id}/line-review/lines"): "lines.add",
    ("POST", "/documents/{document_id}/line-review/validate"): "lines.validate",
    ("POST", "/documents/{document_id}/line-review/reopen"): "lines.reopen",
    ("POST", "/documents/upload"): "document.upload", ("POST", "/documents/"): "document.upload",
    ("POST", "/batches"): "batch.submit", ("POST", "/batches/{batch_id}/retry"): "batch.retry", ("POST", "/captures/rectify"): "capture.rectify",
    ("POST", "/documents/{document_id}/analyze-and-save"): "document.analyze_save",
    ("POST", "/connectors"): "connector.create", ("POST", "/connectors/{connector_id}/connect"): "connector.connect",
    ("POST", "/connectors/{connector_id}/disconnect"): "connector.disconnect", ("POST", "/connectors/{connector_id}/sync"): "connector.sync",
    ("PUT", "/connectors/{connector_id}/schedule"): "connector.schedule", ("GET", "/audit/events"): "audit.read",
    ("GET", "/audit/verify"): "audit.verify",
}


@dataclass
class Principal:
    user_id: int | None
    username: str
    role: str
    session_id: int | None = None
    must_change_password: bool = False
    auth_disabled: bool = False
    permissions: frozenset = field(default_factory=frozenset)


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _same_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    if origin is None:
        return True
    try:
        return (urlsplit(origin).scheme == request.url.scheme
                and urlsplit(origin).netloc.lower() == request.headers.get("host", "").lower())
    except ValueError:
        return False


def _relative(path: str) -> str:
    prefix = settings.API_PREFIX
    return path[len(prefix):] or "/" if path.startswith(prefix) else path


def current_principal(request: Request) -> Principal | None:
    return getattr(request.state, "principal", None)


def authorize(request: Request, db: Session = Depends(get_db)):
    method, relative = request.method, _relative(request.url.path)
    template, rule = rbac.classify(method, relative)
    if rule == rbac.PUBLIC:
        return None
    if not settings.AUTH_ENABLED:
        request.state.principal = Principal(None, "(authentification désactivée)", "admin", auth_disabled=True,
                                            permissions=frozenset(set().union(*rbac.PERMISSIONS.values())))
        return request.state.principal

    if rule is None:  # fermé par défaut : une route ajoutée sans classification est inutilisable plutôt qu'ouverte
        audit.record(db, "access.unclassified_route", "denied", detail={"method": method, "path": relative}, client_ip=client_ip(request))
        raise HTTPException(403, "Accès refusé.")
    found = sessions.lookup(db, request.cookies.get(sessions.COOKIE))
    if found is None:
        if rule == rbac.SESSION_OPTIONAL:
            return None
        raise HTTPException(401, "Authentification requise.", headers={"WWW-Authenticate": 'Session realm="VeriFlow X"'})
    row, user = found
    principal = Principal(user.id, user.username, user.role, row.id, user.must_change_password,
                          permissions=frozenset(rbac.PERMISSIONS.get(user.role, ())))
    request.state.principal, request.state.session = principal, row
    if method not in SAFE_METHODS and (not _same_origin(request) or not sessions.csrf_valid(row, request.headers.get(sessions.CSRF_HEADER))):
        audit.record(db, "access.csrf_refused", "denied", actor=principal, detail={"method": method, "route": template}, client_ip=client_ip(request))
        raise HTTPException(403, "Jeton CSRF ou origine invalide.")
    if user.must_change_password and (method, template) not in ALLOWED_WHILE_PASSWORD_CHANGE:
        raise HTTPException(403, "Changement de mot de passe obligatoire.")
    if rule not in (rbac.SESSION, rbac.SESSION_OPTIONAL) and rule not in principal.permissions:
        audit.record(db, "access.denied", "denied", actor=principal, detail={"method": method, "route": template, "needs": rule},
                     resource_id=next(iter(request.path_params.values()), None), client_ip=client_ip(request))
        raise HTTPException(403, "Permission insuffisante.")
    stream = STREAM_LIMITS.get((method, template))
    if stream:
        name, limit = stream
        if not (sessions.HEAVY.allow((principal.session_id, name), limit)
                and sessions.HEAVY.allow((principal.user_id, name), 2 * limit)):
            db.commit()  # pas d'écriture d'audit par image : le journal resterait illisible
            raise HTTPException(429, "Cadence trop élevée pour ce flux : ralentissement.", headers={"Retry-After": "5"})
    elif rule in HEAVY_PERMISSIONS and not sessions.HEAVY.allow((principal.user_id, rule)):
        audit.record(db, "access.rate_limited", "denied", actor=principal, detail={"route": template}, client_ip=client_ip(request))
        raise HTTPException(429, "Trop de requêtes coûteuses. Patientez une minute.", headers={"Retry-After": "60"})
    action = AUDIT_ACTIONS.get((method, template))
    if action:
        resource = next(iter(request.path_params.values()), None)
        audit.record(db, action, "authorized", actor=principal, resource_id=resource, client_ip=client_ip(request))
    db.commit()  # termine la transaction de lecture : les services qui ouvrent la leur (db.begin()) l'exigent
    return principal


def actor_name(request: Request) -> str | None:
    """Identité authentifiée à inscrire dans les traces métier (None en mode développement sans authentification)."""
    principal = current_principal(request)
    return None if principal is None or principal.auth_disabled else principal.username


def require_session(request: Request, _=Depends(authorize)) -> Principal:
    principal = current_principal(request)
    if principal is None:
        raise HTTPException(401, "Authentification requise.")
    return principal
