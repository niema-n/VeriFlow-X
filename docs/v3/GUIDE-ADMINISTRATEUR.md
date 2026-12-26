# Guide administrateur

## 1. Comptes et rôles

- **Premier administrateur** : `python -m backend.app.cli_users bootstrap --username <id>` (voir `INSTALLATION.md` §A4). Aucun compte par défaut n'existe ; `bootstrap` est refusé dès qu'un compte existe.
- **Interface** : *Utilisateurs* → créer (mot de passe provisoire, changement exigé), changer un rôle, désactiver/réactiver, fermer les sessions, réinitialiser un mot de passe. Le dernier administrateur actif ne peut être ni rétrogradé ni désactivé. Changer un rôle, désactiver un compte ou réinitialiser un mot de passe **ferme ses sessions**.
- **Ligne de commande** (aussi utile si l'administrateur est verrouillé) : `cli_users create --username u --role operator|validator|auditor|admin`, `reset-password --username u`, `unlock --username u`, `list`. Le mot de passe est saisi masqué ou lu depuis un fichier / l'entrée standard (jamais en argument).
- Principe de moindre privilège : l'administrateur ne corrige ni n'approuve ; prévoir **au moins deux validateurs** (séparation des tâches).

## 2. Configuration (variables d'environnement, `backend/app/core/config.py`)

| Variable | Défaut | Rôle |
|---|---|---|
| `APP_ENV` | `production` | `local` active les routes locales (factures, exports, connecteurs, captures) ; `production` les masque |
| `AUTH_ENABLED` | `true` | `false` interdit en production (développement uniquement) |
| `SESSION_IDLE_MINUTES` / `SESSION_ABSOLUTE_HOURS` | 30 / 8 | expirations |
| `SESSION_COOKIE_SECURE` | `false` | **mettre `true` derrière HTTPS** |
| `LOGIN_MAX_FAILURES` / `LOGIN_LOCKOUT_MINUTES` / `LOGIN_IP_MAX_PER_MINUTE` | 5 / 15 / 60 | protection des connexions |
| `HEAVY_REQUESTS_PER_MINUTE` | 60 | limite par compte (imports, OCR forcé, captures) |
| `APPROVAL_FOUR_EYES` | `true` | l'auteur d'une correction n'approuve pas la même facture |
| `CONNECTOR_TOKEN_KEY` / `CONNECTOR_TOKEN_KEY_FILE` | — | clé Fernet des jetons OAuth (obligatoire en production) |
| `CONNECTOR_SECRETS_DIR` | — | dossier des clients OAuth et jetons chiffrés (hors projet, hors OneDrive) |
| `CONNECTOR_SCHEDULER_ENABLED` | `false` | verrou global du planificateur (en plus d'un intervalle 15–1440 min par connecteur) |
| `OCR_ENGINE_POLICY` | `hybrid` | `hybrid`, `tesseract` ou `easyocr` |
| `UPLOAD_DIR`, `DATABASE_URL`, `EXPECTED_DATABASE_*` | — | stockage et cible de base (ports PostgreSQL protégés refusés) |

Configurations : développement `APP_ENV=local` (+ `.env` hors dépôt) · tests `APP_ENV=test` (`tests/conftest.py`) · déploiement `compose.v3.yaml` + `.env.v3` (gabarit `.env.v3.example`).

## 3. Connecteurs

Voir `docs/v3/P3-oauth-configuration.md` (création des clients Google Cloud / Microsoft Entra, URI de redirection `http://127.0.0.1:18090/api/v1/connectors/oauth/callback`, assistant `scripts/p3_oauth_guided.ps1`). Rappels :
- **Docker V3 : le retour OAuth n'est pas disponible** (l'API n'est pas publiée, le relais ne transmet pas le retour). Utiliser la pile locale (`p4_stack.ps1`, port 18090) pour connecter un fournisseur réel.
- Sans client OAuth, l'état est « Non configuré » ; aucun jeton n'est jamais affiché.
- Synchronisation périodique : désactivée par défaut ; il faut **les deux** verrous (variable globale + intervalle du connecteur).
- La première synchronisation d'un connecteur pose une ligne de base sans importer l'historique.

## 4. Supervision

- *État du système* (admin, auditeur) ou `GET /api/v1/system/status` : API, base (latence), migrations (courante / tête), worker (battement < 30 s = opérationnel), planificateur, file d'ingestion.
- `GET /api/v1/health/ready` (public, minimal) pour une sonde externe.
- `GET /api/v1/system/metrics` : latence p50/p95 par route **du processus API courant** (remise à zéro au redémarrage).
- Chaque réponse porte `X-Request-ID` : retrouvez l'événement correspondant dans le journal d'audit (champ corrélation).

## 5. Audit

*Journal d'audit* (admin, auditeur) : filtrer, paginer, **Vérifier l'intégrité**. Le journal est en ajout seul (triggers PostgreSQL) et chaîné par hachage. Limites : un titulaire du rôle propriétaire de la base peut supprimer les triggers et recalculer la chaîne → utiliser un rôle applicatif sans droit de modification et noter périodiquement l'empreinte de tête (dernier `event_hash`) hors de la base.

## 6. Maintenance

- Sauvegarde/restauration : `SAUVEGARDE-RESTAURATION.md`. Dépannage : `DEPANNAGE.md`. Risques résiduels : `RISQUES-RESIDUELS.md`.
- Mises à jour de dépendances : `python scripts/p5_dependency_inventory.py --json data/p5/dependency-inventory.json` ; `python scripts/p5_secrets_scan.py` avant toute publication.
- Comptes de test `e2e.*` (base de développement isolée) et `recette.*` : à supprimer ou désactiver avant réutilisation d'une base.
