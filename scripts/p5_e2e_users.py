"""P5 : crée (ou renouvelle) quatre comptes DE TEST pour les parcours Playwright, dans la base de développement isolée uniquement.

Les mots de passe sont aléatoires, écrits hors du dépôt et hors OneDrive (%LOCALAPPDATA%\\VeriFlowX-P5\\e2e-users.json) et jamais affichés.
Ce ne sont pas des comptes par défaut : ils n'existent que là où ce script est lancé explicitement, et refusent toute base autre que l'isolée."""
import json
import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("AUTH_ENABLED", "true")

from sqlalchemy import select  # noqa: E402

from backend.app.core.config import settings  # noqa: E402
from backend.app.db.database import SessionLocal  # noqa: E402
from backend.app.models.auth import User  # noqa: E402
from backend.app.security import passwords, sessions  # noqa: E402

ROLES = ("admin", "operator", "validator", "auditor")


def main() -> int:
    if "55460" not in settings.DATABASE_URL or "veriflow_p3_local" not in settings.DATABASE_URL:
        raise SystemExit("Refusé : ce script ne s'exécute que sur la base de développement isolée (port 55460, veriflow_p3_local).")
    target = Path(os.environ["LOCALAPPDATA"]) / "VeriFlowX-P5"
    target.mkdir(parents=True, exist_ok=True)
    credentials = {}
    with SessionLocal() as db:
        for role in ROLES:
            username, password = f"e2e.{role}", secrets.token_urlsafe(24)
            user = db.scalar(select(User).where(User.username == username))
            if user is None:
                user = User(username=username, role=role, password_hash="", is_active=True)
                db.add(user)
            user.role, user.is_active, user.must_change_password = role, True, False
            user.password_hash, user.failed_attempts, user.locked_until = passwords.hash_password(password), 0, None
            credentials[role] = {"username": username, "password": password}
            db.commit()
            sessions.revoke_all(db, user.id, "e2e_renewal")
    path = target / "e2e-users.json"
    path.write_text(json.dumps(credentials), encoding="utf-8")
    print(f"{len(credentials)} comptes de test renouvelés ; identifiants dans {path} (hors dépôt).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
