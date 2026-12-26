"""P6.8 — documentation de l'API générée depuis l'OpenAPI RÉEL de l'application et la matrice de rôles (rbac.py).
    python scripts/p6_gen_api_doc.py -> docs/v3/API.md
"""
import os
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("APP_ENV", "local")
os.environ.setdefault("ENABLE_LOCAL_INVOICE_CORRECTIONS", "true")
os.environ.setdefault("AUTH_ENABLED", "true")

from backend.app.core.config import settings  # noqa: E402
from backend.app.main import create_app  # noqa: E402
from backend.app.security import rbac  # noqa: E402

HEAD = """# API VeriFlow X — référence

Générée par `scripts/p6_gen_api_doc.py` depuis l'OpenAPI de l'application (`create_app(local=True)`) et la matrice de rôles `backend/app/security/rbac.py`. Préfixe : `/api/v1`. En développement, Swagger est disponible sur `/docs` (jamais en production).

## Authentification et conventions

- **Session** : `POST /auth/login` (`{"username","password"}`) pose deux cookies : `vfx_session` (HttpOnly, SameSite=Lax, jeton opaque) et `vfx_csrf`. Aucun jeton n'apparaît dans le corps des réponses.
- **CSRF** : toute requête autre que `GET` doit porter l'en-tête `X-CSRF-Token` = valeur du cookie `vfx_csrf`. Une origine étrangère (`Origin`, `Sec-Fetch-Site`) est refusée.
- **Codes** : `401` session absente/expirée · `403` permission insuffisante, CSRF/origine invalide, mot de passe provisoire à changer · `404` ressource absente ou route réservée au mode local · `409` conflit (modification concurrente, décision déjà prise, exécution déjà en cours) · `413` fichier trop volumineux · `415` format refusé · `422` données invalides ou approbation bloquée · `429` trop de tentatives ou de requêtes coûteuses (`Retry-After`).
- **Corrélation** : chaque réponse porte `X-Request-ID` (réutilisé dans le journal d'audit). Les envois de lots acceptent `Idempotency-Key`.
- **Routes locales** (`APP_ENV=local` et `ENABLE_LOCAL_INVOICE_CORRECTIONS=true`, client en boucle locale, même origine) : factures, exports, connecteurs, captures, rapprochement.
- Le relais same-origin (`frontend/serveur_local.py`) n'expose qu'une liste fermée de ces routes (`GET /docs`, `DELETE`, appel d'OCR forcé, retour OAuth… ne sont pas relayés).

## Rôles → permissions

| Rôle | Permissions |
|---|---|
"""


def main() -> None:
    app = create_app(local=True)
    spec = app.openapi()
    rows = defaultdict(list)
    prefix = settings.API_PREFIX
    for path, methods in sorted(spec["paths"].items()):
        if not path.startswith(prefix):
            continue
        relative = path[len(prefix):]
        for method, op in methods.items():
            template, rule = rbac.classify(method.upper(), relative)
            if rule == rbac.PUBLIC:
                access = "public"
            elif rule == rbac.SESSION:
                access = "session valide"
            elif rule == rbac.SESSION_OPTIONAL:
                access = "session liée à l'état OAuth"
            else:
                roles = ", ".join(r for r in rbac.ROLES if rbac.allowed(r, rule))
                access = f"`{rule}` ({roles})"
            codes = ", ".join(sorted(c for c in op.get("responses", {}) if c != "200"))
            rows[(op.get("tags") or ["Divers"])[0]].append((method.upper(), relative, access, (op.get("summary") or "").replace("|", "/"), codes))
    out = [HEAD]
    for role in rbac.ROLES:
        out.append(f"| `{role}` | " + ", ".join(f"`{p}`" for p in sorted(rbac.PERMISSIONS[role])) + " |")
    out.append("")
    total = 0
    for tag in sorted(rows):
        out += [f"## {tag}", "", "| Méthode | Chemin | Accès | Description | Autres codes |", "|---|---|---|---|---|"]
        for method, path, access, summary, codes in rows[tag]:
            out.append(f"| {method} | `{path}` | {access} | {summary} | {codes} |")
            total += 1
        out.append("")
    out.append(f"Total : **{total} opérations**, toutes classées dans `rbac.RULES` (une route non classée est refusée, test `test_every_route_is_classified_and_none_is_left_open`).")
    (ROOT / "docs" / "v3" / "API.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(total, "opérations")


if __name__ == "__main__":
    main()
