"""Gestion des comptes en ligne de commande : création du premier administrateur (aucun compte par défaut n'existe).

    python -m backend.app.cli_users bootstrap --username <identifiant>            # mot de passe saisi masqué, deux fois
    python -m backend.app.cli_users bootstrap --username <id> --password-file <fichier>   # automatisation (secret Docker) : changement exigé
    python -m backend.app.cli_users create|reset-password|unlock|list ...
Le mot de passe n'est jamais passé en argument de ligne de commande ni affiché.
"""

import argparse
import getpass
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select

from backend.app.api.routes.auth import USERNAME
from backend.app.db.database import SessionLocal
from backend.app.models.auth import User
from backend.app.security import audit, passwords, sessions
from backend.app.security.rbac import ROLES


def _password(args, username: str) -> tuple[str, bool]:
    if args.password_file:
        text = Path(args.password_file).read_text(encoding="utf-8").strip("\r\n")
        return text, True  # fournie par un fichier : l'utilisateur devra la changer
    first = getpass.getpass("Mot de passe (12 caractères minimum) : ")
    if first != getpass.getpass("Confirmez : "):
        raise SystemExit("Les deux saisies diffèrent.")
    return first, False


def _create(db, args, role: str) -> int:
    username = args.username.strip().lower()
    if not USERNAME.match(username):
        raise SystemExit("Identifiant : 3 à 64 caractères parmi a-z, 0-9, point, tiret et souligné.")
    if db.scalar(select(User.id).where(User.username == username)):
        raise SystemExit("Cet identifiant existe déjà.")
    password, must_change = _password(args, username)
    try:
        passwords.check_policy(password, username)
    except passwords.PasswordPolicyError as error:
        raise SystemExit(str(error)) from None
    db.add(User(username=username, role=role, password_hash=passwords.hash_password(password), is_active=True,
                must_change_password=must_change, password_changed_at=None if must_change else datetime.now(timezone.utc)))
    db.commit()
    audit.record(db, "user.create", "success", username="cli", resource_type="user", resource_id=username, detail={"role": role, "via": "cli"})
    print(f"Compte « {username} » ({role}) créé." + (" Changement de mot de passe exigé à la première connexion." if must_change else ""))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("bootstrap", "create"):
        p = sub.add_parser(name)
        p.add_argument("--username", required=True)
        p.add_argument("--password-file")
        if name == "create":
            p.add_argument("--role", required=True, choices=ROLES)
    for name in ("reset-password", "unlock"):
        p = sub.add_parser(name)
        p.add_argument("--username", required=True)
        if name == "reset-password":
            p.add_argument("--password-file")
    sub.add_parser("list")
    args = parser.parse_args(argv)
    with SessionLocal() as db:
        if args.command == "bootstrap":
            if (db.scalar(select(func.count()).select_from(User)) or 0) > 0:
                raise SystemExit("Des comptes existent déjà : utilisez « create » avec un administrateur existant, ou « reset-password ».")
            return _create(db, args, "admin")
        if args.command == "create":
            return _create(db, args, args.role)
        if args.command == "list":
            for user in db.scalars(select(User).order_by(User.id)):
                print(f"{user.id}\t{user.username}\t{user.role}\t{'actif' if user.is_active else 'désactivé'}")
            return 0
        user = db.scalar(select(User).where(User.username == args.username.strip().lower()))
        if user is None:
            raise SystemExit("Utilisateur introuvable.")
        if args.command == "unlock":
            user.failed_attempts, user.locked_until = 0, None
            db.commit()
            sessions.THROTTLE.success(user.username)
            print("Compte débloqué.")
            return 0
        password, _ = _password(args, user.username)
        try:
            passwords.check_policy(password, user.username)
        except passwords.PasswordPolicyError as error:
            raise SystemExit(str(error)) from None
        user.password_hash, user.must_change_password, user.failed_attempts, user.locked_until = passwords.hash_password(password), True, 0, None
        db.commit()
        sessions.revoke_all(db, user.id, "password_reset")
        audit.record(db, "user.reset_password", "success", username="cli", resource_type="user", resource_id=user.username, detail={"via": "cli"})
        print("Mot de passe réinitialisé (changement exigé) ; sessions révoquées.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
