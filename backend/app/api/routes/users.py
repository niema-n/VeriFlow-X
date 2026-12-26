"""Gestion des comptes (administrateur uniquement, imposé par la matrice de rôles)."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, ConfigDict, Field, StrictStr
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.api.routes.auth import USERNAME
from backend.app.db.database import get_db
from backend.app.models.auth import User
from backend.app.security import audit, passwords, sessions
from backend.app.security.deps import Principal, client_ip, require_session
from backend.app.security.rbac import ROLES

router = APIRouter(prefix="/users", tags=["Utilisateurs (admin)"])
UserId = Path(..., gt=0, le=9223372036854775807)


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: StrictStr
    role: str
    initial_password: StrictStr = Field(max_length=256)


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str | None = None
    is_active: bool | None = None


class PasswordReset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    new_password: StrictStr = Field(max_length=256)


def view(user: User) -> dict:
    locked = user.locked_until is not None and sessions._aware(user.locked_until) > datetime.now(timezone.utc)
    return {"id": user.id, "username": user.username, "role": user.role, "is_active": user.is_active,
            "must_change_password": user.must_change_password, "locked": locked,
            "last_login_at": user.last_login_at, "created_at": user.created_at}


def _check_role(role):
    if role not in ROLES:
        raise HTTPException(422, f"Rôle inconnu. Rôles : {', '.join(ROLES)}.")


def _get(db, user_id):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "Utilisateur introuvable.")
    return user


def _active_admins(db) -> int:
    return db.scalar(select(func.count()).select_from(User).where(User.role == "admin", User.is_active.is_(True))) or 0


@router.get("", summary="Lister les comptes")
def list_users(db: Session = Depends(get_db)):
    return [view(user) for user in db.scalars(select(User).order_by(User.id))]


@router.post("", status_code=201, summary="Créer un compte (mot de passe provisoire à changer à la première connexion)")
def create_user(body: UserCreate, request: Request, principal: Principal = Depends(require_session), db: Session = Depends(get_db)):
    username = body.username.strip().lower()
    if not USERNAME.match(username):
        raise HTTPException(422, "Identifiant : 3 à 64 caractères parmi a-z, 0-9, point, tiret et souligné.")
    _check_role(body.role)
    try:
        passwords.check_policy(body.initial_password, username)
    except passwords.PasswordPolicyError as error:
        raise HTTPException(422, str(error)) from None
    user = User(username=username, role=body.role, password_hash=passwords.hash_password(body.initial_password),
                is_active=True, must_change_password=True)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Cet identifiant existe déjà.") from None
    audit.record(db, "user.create", "success", actor=principal, resource_type="user", resource_id=user.id,
                 detail={"role": user.role, "username": username}, client_ip=client_ip(request))
    return view(user)


@router.patch("/{user_id}", summary="Changer le rôle ou activer/désactiver un compte")
def update_user(body: UserUpdate, request: Request, user_id: int = UserId, principal: Principal = Depends(require_session),
                db: Session = Depends(get_db)):
    user = _get(db, user_id)
    if body.role is not None:
        _check_role(body.role)
    losing_admin = user.role == "admin" and user.is_active and (
        (body.role is not None and body.role != "admin") or body.is_active is False)
    if losing_admin and (_active_admins(db) <= 1 or user.id == principal.user_id):
        raise HTTPException(409, "Impossible : dernier administrateur actif, ou modification de votre propre compte administrateur.")
    changes = {}
    if body.role is not None and body.role != user.role:
        changes["role"] = f"{user.role}->{body.role}"
        user.role = body.role
    if body.is_active is not None and body.is_active != user.is_active:
        changes["is_active"] = body.is_active
        user.is_active = body.is_active
    db.commit()
    if changes:
        sessions.revoke_all(db, user.id, "account_changed")
        audit.record(db, "user.update", "success", actor=principal, resource_type="user", resource_id=user.id, detail=changes,
                     client_ip=client_ip(request))
    return view(user)


@router.post("/{user_id}/reset-password", summary="Définir un mot de passe provisoire (révoque les sessions, débloque le compte)")
def reset_password(body: PasswordReset, request: Request, user_id: int = UserId, principal: Principal = Depends(require_session),
                   db: Session = Depends(get_db)):
    user = _get(db, user_id)
    try:
        passwords.check_policy(body.new_password, user.username)
    except passwords.PasswordPolicyError as error:
        raise HTTPException(422, str(error)) from None
    user.password_hash, user.must_change_password = passwords.hash_password(body.new_password), True
    user.failed_attempts, user.locked_until = 0, None
    db.commit()
    sessions.THROTTLE.success(user.username)
    revoked = sessions.revoke_all(db, user.id, "password_reset")
    audit.record(db, "user.reset_password", "success", actor=principal, resource_type="user", resource_id=user.id,
                 detail={"sessions_revoked": revoked}, client_ip=client_ip(request))
    return view(user)


@router.post("/{user_id}/revoke-sessions", summary="Révoquer toutes les sessions d'un compte")
def revoke_sessions(request: Request, user_id: int = UserId, principal: Principal = Depends(require_session), db: Session = Depends(get_db)):
    user = _get(db, user_id)
    revoked = sessions.revoke_all(db, user.id, "revoked_by_admin")
    audit.record(db, "user.revoke_sessions", "success", actor=principal, resource_type="user", resource_id=user.id,
                 detail={"sessions_revoked": revoked}, client_ip=client_ip(request))
    return {"sessions_revoked": revoked}
