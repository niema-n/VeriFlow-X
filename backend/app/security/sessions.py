"""Sessions opaques côté serveur : jeton aléatoire 256 bits (seul son SHA-256 est stocké), expiration par inactivité et absolue, révocation."""

import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.models.auth import AuthSession, User

COOKIE, CSRF_COOKIE, CSRF_HEADER = "vfx_session", "vfx_csrf", "x-csrf-token"
TOUCH_INTERVAL = timedelta(seconds=30)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def create(db: Session, user: User, client_ip: str | None):
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    now = _now()
    row = AuthSession(user_id=user.id, token_hash=sha256(token), csrf_hash=sha256(csrf), created_at=now, last_seen_at=now,
                      expires_at=now + timedelta(hours=settings.SESSION_ABSOLUTE_HOURS), client_ip=client_ip)
    db.add(row)
    db.commit()
    return token, csrf, row


def lookup(db: Session, token: str | None):
    """Renvoie (session, utilisateur) si la session est valide ; sinon None. Révoque lazily une session inactive."""
    if not token or len(token) > 128:
        return None
    row = db.scalar(select(AuthSession).where(AuthSession.token_hash == sha256(token)))
    if row is None or row.revoked_at is not None:
        return None
    now = _now()
    if now >= _aware(row.expires_at):
        revoke(db, row, "expired")
        return None
    if now - _aware(row.last_seen_at) >= timedelta(minutes=settings.SESSION_IDLE_MINUTES):
        revoke(db, row, "idle_timeout")
        return None
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        revoke(db, row, "user_disabled")
        return None
    if now - _aware(row.last_seen_at) >= TOUCH_INTERVAL:
        row.last_seen_at = now
        db.commit()
    return row, user


def csrf_valid(row: AuthSession, presented: str | None) -> bool:
    return bool(presented) and hmac.compare_digest(sha256(presented), row.csrf_hash)


def revoke(db: Session, row: AuthSession, reason: str) -> None:
    if row.revoked_at is None:
        row.revoked_at, row.revoked_reason = _now(), reason
        db.commit()


def revoke_all(db: Session, user_id: int, reason: str, except_id: int | None = None) -> int:
    condition = [AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)]
    if except_id is not None:
        condition.append(AuthSession.id != except_id)
    count = db.execute(update(AuthSession).where(*condition).values(revoked_at=_now(), revoked_reason=reason)).rowcount
    db.commit()
    return count


class Throttle:
    """Limite en mémoire des tentatives de connexion : par adresse (fenêtre glissante) et par identifiant (verrouillage progressif).
    Valable aussi pour les identifiants inconnus, afin de ne pas révéler leur existence."""

    def __init__(self):
        self.lock = threading.Lock()
        self.reset_all()

    def reset_all(self):
        self.by_ip, self.fails, self.locked = defaultdict(deque), {}, {}

    def ip_allowed(self, ip: str) -> bool:
        now = time.monotonic()
        with self.lock:
            window = self.by_ip[ip]
            while window and now - window[0] > 60:
                window.popleft()
            if len(window) >= settings.LOGIN_IP_MAX_PER_MINUTE:
                return False
            window.append(now)
            return True

    def is_locked(self, key: str) -> float:
        with self.lock:
            until = self.locked.get(key, 0)
            return max(0.0, until - time.monotonic())

    def failure(self, key: str) -> int:
        """Enregistre un échec et renvoie le nombre d'échecs dans la fenêtre courante. Les échecs s'effacent après une fenêtre égale à la durée
        de verrouillage : quelques fautes de frappe espacées dans le temps ne verrouillent jamais un compte."""
        now = time.monotonic()
        with self.lock:
            count, last = self.fails.get(key, (0, now))
            if now - last > settings.LOGIN_LOCKOUT_MINUTES * 60:
                count = 0
            count += 1
            if count >= settings.LOGIN_MAX_FAILURES:
                self.locked[key] = now + settings.LOGIN_LOCKOUT_MINUTES * 60
                self.fails.pop(key, None)
                return count
            self.fails[key] = (count, now)
            return count

    def success(self, key: str) -> None:
        with self.lock:
            self.fails.pop(key, None)
            self.locked.pop(key, None)


class RateLimiter:
    """Fenêtre glissante par (compte, famille de routes coûteuses) : protège le CPU contre les abus (imports, OCR, vidéo)."""

    def __init__(self):
        self.lock, self.windows = threading.Lock(), defaultdict(deque)

    def reset(self):
        with self.lock:
            self.windows.clear()

    def allow(self, key, limit: int | None = None) -> bool:
        limit = limit or settings.HEAVY_REQUESTS_PER_MINUTE
        now = time.monotonic()
        with self.lock:
            window = self.windows[key]
            while window and now - window[0] > 60:
                window.popleft()
            if len(window) >= limit:
                return False
            window.append(now)
            return True


THROTTLE = Throttle()
HEAVY = RateLimiter()
