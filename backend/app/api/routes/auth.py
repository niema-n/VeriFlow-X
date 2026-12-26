"""Authentification : connexion, déconnexion, session courante, changement de mot de passe."""

import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.db.database import get_db
from backend.app.models.auth import User
from backend.app.security import audit, passwords, sessions
from backend.app.security.deps import Principal, client_ip, require_session
from backend.app.security.rbac import PERMISSIONS

router = APIRouter(prefix="/auth", tags=["Authentification"])
USERNAME = re.compile(r"^[a-z0-9._-]{3,64}$")


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: StrictStr = Field(max_length=100)
    password: StrictStr = Field(max_length=256)


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: StrictStr = Field(max_length=256)
    new_password: StrictStr = Field(max_length=256)


def _cookies(response: Response, token: str, csrf: str) -> None:
    age = settings.SESSION_ABSOLUTE_HOURS * 3600
    response.set_cookie(sessions.COOKIE, token, max_age=age, httponly=True, samesite="lax", secure=settings.SESSION_COOKIE_SECURE, path="/")
    response.set_cookie(sessions.CSRF_COOKIE, csrf, max_age=age, httponly=False, samesite="lax", secure=settings.SESSION_COOKIE_SECURE, path="/")


def _clear(response: Response) -> None:
    for name in (sessions.COOKIE, sessions.CSRF_COOKIE):
        response.delete_cookie(name, path="/")


def session_view(principal: Principal, row=None) -> dict:
    expires = None
    if row is not None:
        expires = min(sessions._aware(row.expires_at),
                      sessions._aware(row.last_seen_at) + timedelta(minutes=settings.SESSION_IDLE_MINUTES)).isoformat()
    return {"authenticated": True, "auth_enabled": settings.AUTH_ENABLED, "username": principal.username, "role": principal.role,
            "permissions": sorted(PERMISSIONS.get(principal.role, ())) if not principal.auth_disabled else sorted(principal.permissions),
            "must_change_password": principal.must_change_password, "idle_timeout_minutes": settings.SESSION_IDLE_MINUTES,
            "session_expires_at": expires}


@router.post("/login", summary="Ouvrir une session")
def login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    if not settings.AUTH_ENABLED:
        raise HTTPException(404, "Authentification désactivée (développement local).")
    ip = client_ip(request)
    username = body.username.strip().lower()
    valid_format = bool(USERNAME.match(username))
    key = username if valid_format else "(format invalide)"
    if not sessions.THROTTLE.ip_allowed(ip or "?"):
        audit.record(db, "auth.login_throttled", "denied", username=key, client_ip=ip)
        raise HTTPException(429, "Trop de tentatives. Réessayez plus tard.", headers={"Retry-After": "60"})
    user = db.scalar(select(User).where(User.username == username)) if valid_format else None
    wait = sessions.THROTTLE.is_locked(key)
    now = datetime.now(timezone.utc)
    if user is not None and user.locked_until is not None:
        wait = max(wait, (sessions._aware(user.locked_until) - now).total_seconds())
    if wait > 0:
        passwords.verify_dummy(body.password)
        audit.record(db, "auth.login_locked", "denied", username=key, client_ip=ip)
        raise HTTPException(429, "Trop de tentatives. Réessayez plus tard.", headers={"Retry-After": str(int(wait) + 1)})
    if user is not None:
        ok = passwords.verify_password(body.password, user.password_hash) and user.is_active
    else:
        passwords.verify_dummy(body.password)
        ok = False
    if not ok:
        count = sessions.THROTTLE.failure(key)
        if user is not None:
            user.failed_attempts = count
            if count >= settings.LOGIN_MAX_FAILURES:
                user.locked_until, user.failed_attempts = now + timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES), 0
            db.commit()
        audit.record(db, "auth.login", "failure", username=key, client_ip=ip)
        raise HTTPException(401, "Identifiant ou mot de passe incorrect.")
    sessions.THROTTLE.success(key)
    user.failed_attempts, user.locked_until, user.last_login_at = 0, None, now
    db.commit()
    token, csrf, row = sessions.create(db, user, ip)
    _cookies(response, token, csrf)
    principal = Principal(user.id, user.username, user.role, row.id, user.must_change_password)
    audit.record(db, "auth.login", "success", actor=principal, client_ip=ip)
    return session_view(principal, row)


@router.get("/me", summary="Session courante")
def me(request: Request, principal: Principal = Depends(require_session)):
    return session_view(principal, getattr(request.state, "session", None))


@router.post("/logout", summary="Fermer la session (révocation immédiate)")
def logout(request: Request, response: Response, principal: Principal = Depends(require_session), db: Session = Depends(get_db)):
    row = getattr(request.state, "session", None)
    if row is not None:
        sessions.revoke(db, row, "logout")
    _clear(response)
    audit.record(db, "auth.logout", "success", actor=principal, client_ip=client_ip(request))
    return {"authenticated": False}


@router.post("/password", summary="Changer son mot de passe (révoque les autres sessions)")
def change_password(body: PasswordChange, request: Request, principal: Principal = Depends(require_session), db: Session = Depends(get_db)):
    if principal.auth_disabled:
        raise HTTPException(404, "Authentification désactivée.")
    user = db.get(User, principal.user_id)
    if not passwords.verify_password(body.current_password, user.password_hash):
        audit.record(db, "auth.password_change", "failure", actor=principal, client_ip=client_ip(request))
        raise HTTPException(403, "Mot de passe actuel incorrect.")
    try:
        passwords.check_policy(body.new_password, user.username)
    except passwords.PasswordPolicyError as error:
        raise HTTPException(422, str(error)) from None
    if passwords.verify_password(body.new_password, user.password_hash):
        raise HTTPException(422, "Le nouveau mot de passe doit être différent.")
    user.password_hash, user.must_change_password = passwords.hash_password(body.new_password), False
    user.password_changed_at = datetime.now(timezone.utc)
    db.commit()
    revoked = sessions.revoke_all(db, user.id, "password_changed", except_id=principal.session_id)
    audit.record(db, "auth.password_change", "success", actor=principal, detail={"other_sessions_revoked": revoked}, client_ip=client_ip(request))
    return {"changed": True, "other_sessions_revoked": revoked}
