# P5 — Qualification de sécurité : rapport de clôture

Date : 2026-12-23. Périmètre : P5.1 à P5.10, sans toucher à P1–P4 (hors adaptations listées en §11), au TEST/QUAL scellés, ni à Git (aucun commit, aucun push). Aucun accès OAuth réel, aucun entraînement, aucun service payant. P6 n'est pas commencée.

## 0. Verdicts

| Tâche | Statut | Verdict | Preuve principale |
|---|---|---|---|
| P5.1 Authentification (sessions, mots de passe, écrans) | Terminé | **GO** | `tests/test_p5_security.py` (47 tests) ; e2e connexion, changement obligatoire, révocation |
| P5.2 RBAC côté serveur, approbation protégée | Terminé | **GO** | matrice de 4 rôles × toutes les routes testée en HTTP ; approbation : validateur + CSRF + séparation des tâches + audit |
| P5.3 OAuth (jetons chiffrés, callback lié à la session) | Terminé (mocks) | **GO avec réserves** : aucune connexion réelle (P6) | chiffrement Fernet, état lié à la session, masquage des journaux |
| P5.4 Sécurité applicative | Terminé | **GO** | tableau §5 : fichiers, CSRF, XSS, SSRF, limites, abus |
| P5.5 Audit et traçabilité | Terminé | **GO avec réserves** : chaîne de hachage ≠ ancrage externe (§13) | chaîne vérifiable, triggers PostgreSQL, corrélation |
| P5.6 Secrets et dépendances | Terminé | **GO avec réserves** : 1 CVE Pillow sans correctif, inutilisable ici | `data/p5/secrets-scan.json`, `dependency-inventory.json` |
| P5.7 Observabilité | Terminé | **GO** | `/health/ready`, `/system/status`, `/system/metrics`, écran « État du système » |
| P5.8 Docker Compose V3 | Terminé | **GO** | pile conteneurisée : 4 parcours e2e, persistance, sauvegarde/restauration vérifiées |
| P5.9 CI/CD | Préparé, **non exécuté sur GitHub** | **GO avec réserves** (workflow non validé en ligne) | chaque étape rejouée localement (§10) |
| P5.10 Qualification finale | Terminé | **GO avec réserves** (réserves permanentes §13) | §11 |
| **P5 (phase)** | **Développement clôturé** | **GO avec réserves** | aucune tâche de développement P5 restante ; validations réelles → P6 |

## 1. Choix d'architecture

- **Sessions opaques côté serveur** plutôt que JWT : révocation immédiate, aucune donnée dans le jeton. Jeton aléatoire de 256 bits en cookie `vfx_session` (HttpOnly, SameSite=Lax) ; seul son SHA-256 est stocké. `Lax` (et non `Strict`) est indispensable : le retour OAuth du fournisseur est une navigation inter-sites qui doit encore porter la session.
- **CSRF par double soumission** : cookie lisible `vfx_csrf` recopié en en-tête `X-CSRF-Token` ; le serveur compare au SHA-256 stocké **de la session**. S'y ajoute le contrôle d'origine (`Origin` = `Host`) et celui du relais (`Sec-Fetch-Site`).
- **Mots de passe : scrypt** (bibliothèque standard, N = 2¹⁵, r = 8, p = 1, sel de 16 octets, comparaison à temps constant). Politique : 12 à 128 caractères, ni identifiant, ni liste de mots de passe courants, ni caractères répétés.
- **Fermé par défaut** : `rbac.RULES` classe chaque route ; le dépendance `authorize` est posée sur **chaque routeur** ; une route non classée répond 403, même à un administrateur (test).
- **Aucun compte par défaut** : aucune migration ni graine ne crée de compte (test). Le premier administrateur se crée avec `python -m backend.app.cli_users bootstrap` (mot de passe saisi masqué, ou lu depuis un fichier/entrée standard en conteneur ; changement exigé dans ce second cas). Un second `bootstrap` est refusé.
- **Mode sans authentification** (`AUTH_ENABLED=false`) : conservé pour le développement local et la suite de tests historique ; **refusé en production** (`check_settings`), journalisé au démarrage, signalé en rouge dans l'interface et dans `/system/status`.

## 2. P5.1 — Authentification

`POST /auth/login`, `GET /auth/me`, `POST /auth/logout`, `POST /auth/password` ; gestion des comptes `GET/POST /users`, `PATCH /users/{id}`, `POST /users/{id}/reset-password`, `POST /users/{id}/revoke-sessions`.

- Expiration : inactivité 30 min et durée absolue 8 h (configurables) ; révocation immédiate à la déconnexion, au changement de mot de passe (autres sessions), à la désactivation, au changement de rôle, par l'administrateur. Un compte « mot de passe provisoire » ne peut rien faire d'autre que le changer (API **et** écran).
- Limites : 5 échecs → verrouillage 15 min **y compris avec le bon mot de passe** ; identifiants inconnus limités de la même façon (pas d'énumération, temps de calcul égalisé) ; les échecs s'effacent après une fenêtre de 15 min (des fautes de frappe espacées ne verrouillent jamais) ; 60 tentatives par minute et par adresse. Le verrou par compte est en base (survit au redémarrage).
- Interface React : écran de connexion (message générique, mot de passe vidé), écran de changement obligatoire, déconnexion, verrouillage après inactivité **de l'utilisateur** (les rafraîchissements automatiques ne comptent pas), retour à l'écran de connexion si l'API répond 401.

## 3. P5.2 — Rôles et autorisations

| Permission | admin | operator | validator | auditor |
|---|:-:|:-:|:-:|:-:|
| documents:read / invoices:read | ✔ | ✔ | ✔ | ✔ |
| documents:write, documents:ocr, captures:use | — | ✔ | — | — |
| invoices:correct | — | ✔ | ✔ | — |
| **invoices:decide** (approuver / rejeter) | — | — | ✔ | — |
| exports:read (export téléchargeable, audité) | ✔ | — | ✔ | ✔ |
| matching:use | — | ✔ | ✔ | — |
| connectors:read | ✔ | ✔ | ✔ | ✔ |
| connectors:sync | ✔ | ✔ | — | — |
| connectors:manage (créer, connecter, déconnecter, planifier) | ✔ | — | — | — |
| users:manage | ✔ | — | — | — |
| audit:read, system:read | ✔ | — | — | ✔ |

Séparation des tâches voulue : l'administrateur gère la plateforme sans toucher aux factures ; **seul le validateur décide** ; l'auditeur est en lecture seule.

**Workflow d'approbation (P4 l'avait laissé hors interface).** `approve` / `reject` exigent : session valide, jeton CSRF, rôle validateur, motif obligatoire, contrôles financiers existants inchangés (revue requise, champs invalides, montants incohérents, avertissements non résolus → 422), et **séparation des tâches** : l'auteur d'une correction ne peut pas approuver la même facture (le rejet reste possible). L'identité n'est **jamais** fournie par le client (champ `decided_by` refusé en 422) : elle vient de la session et est inscrite dans `invoice_validation_events.decided_by` (transactionnel) et dans le journal d'audit. `invoice_corrections.corrected_by` est renseigné de la même façon. Aucun chemin d'approbation automatique n'existe (test : exactement deux routes portent `invoices:decide`).

Le relais same-origin transmet désormais ces deux routes (c'était interdit tant qu'aucune identité n'existait) ; les tests P4 qui figeaient « jamais relayées » ont été **remplacés explicitement** (§11), pas contournés.

Preuves : `tests/test_p5_security.py` (matrice : pour chaque rôle et chaque route, refus ⇔ permission absente ; anonyme = 401 partout ; élévations : un opérateur ne peut ni créer un compte, ni changer un rôle, ni forger `x-role`).

## 4. P5.3 — OAuth

- **Jetons chiffrés au repos** (Fernet) : le fichier de jeton ne contient qu'une enveloppe chiffrée ; clé = `CONNECTOR_TOKEN_KEY` (obligatoire en production) ou fichier de clé ; en local, une clé est créée dans le dossier de secrets. Les anciens jetons en clair sont rechiffrés à la première lecture ; une enveloppe falsifiée est refusée.
- **Retour OAuth lié à la session** : l'état (`state`, usage unique, 10 min) est associé à la session qui a cliqué « Connecter ». Sans session → 401 et état brûlé ; session différente → refus (`oauth_state_session_mismatch`) et état brûlé ; aucun jeton n'est échangé.
- PKCE S256 (vérificateur jamais envoyé au navigateur), portées en **lecture seule** (`drive.readonly`, `Files.Read`, `Mail.Read` ; test qui refuse toute portée d'écriture), points de terminaison figés en HTTPS sur les hôtes du fournisseur, renouvellement et révocation conservés (tests P3).
- Journaux : `code`, `state`, jetons et secrets sont masqués dans les journaux d'accès (uvicorn) et d'audit ; les réponses de l'API de connecteurs ne contiennent jamais de jeton (test).
- **Tests avec mocks uniquement** ; aucune connexion à Google ni Microsoft.

## 5. P5.4 — Sécurité applicative

| Menace | Contrôle | Preuve |
|---|---|---|
| Fichier piégé (signature, taille, nom) | signature réelle vérifiée, tailles 10 Mo / lot 50 Mo / vidéo 50 Mo, nom jamais utilisé comme chemin | tests upload (faux PDF, `.exe`, `../../`) |
| Traversée de chemin | identifiants numériques ; chemins fixes sous `UPLOAD_DIR` ; `isolated_path` | tests P1–P3 + P5 |
| Injection SQL | ORM/paramètres uniquement | revue + tests P1–P3 |
| Injection de formules (CSV) | préfixe `'` sur toute cellule texte dangereuse | tests P1 |
| XSS | React échappe ; `dangerouslySetInnerHTML`/`eval` interdits par lint ; CSP `script-src 'self'; style-src 'self'` sans inline ; nom de fichier hostile traité comme donnée | test API + e2e CSP |
| CSRF | double soumission + origine ; refus d'un jeton d'une autre session | tests API et e2e |
| SSRF | `allowed_download_hosts` limité **à la création** aux domaines Microsoft (avant : expression régulière permissive, `169.254.169.254` ou `localhost` passaient) ; identifiants de portée contraints ; hôtes OAuth figés ; redirections bornées | test : 6 listes d'hôtes et 5 identifiants hostiles → 422 |
| Abus de routes coûteuses | 60 requêtes/minute par compte sur imports, OCR forcé, captures (429 + audit) | test |
| Ressources | images 12 Mo / 40 Mpx ; vidéo 50 Mo / 60 s / 8 candidats ; corps JSON 16 Kio dans le relais | tests P4 + P5 |
| Documentation exposée | `/docs` et `/openapi.json` absents en production | test |
| Divulgation | en-têtes `nosniff`, `Cache-Control: no-store` sur auth, exports, audit, système, connecteurs ; erreurs génériques | tests |
| D1 (secours) | même session et même jeton CSRF ; sans session il l'explique | test + vérification de source |

## 6. P5.5 — Audit et traçabilité

- Table `audit_events` **en ajout seul** : déclencheurs PostgreSQL refusent `UPDATE`, `DELETE` et `TRUNCATE` (prouvé sur une base jetable) ; **chaîne de hachage** (SHA-256 du contenu + empreinte précédente) vérifiable par `/audit/verify` ; verrou consultatif pour sérialiser les écrivains concurrents (test à 4 processus : 20 écritures, chaîne valide).
- Événements : connexions (réussies, échecs, verrouillages, limitation), déconnexion, changement de mot de passe, gestion des comptes, corrections, approbations/rejets (succès, conflit, blocage), imports, lots, redressements, exports, téléchargements, OCR forcé, connecteurs (création, connexion, retour OAuth, déconnexion, synchronisation, planification), refus d'accès (403/CSRF/limitation).
- Chaque événement porte l'identité authentifiée, son rôle, l'adresse, la ressource, le résultat et un **identifiant de corrélation** (`X-Request-ID`, généré ou validé, renvoyé dans la réponse). Le détail est filtré : clés `token|secret|password|code|key|csrf|text|content…` supprimées, valeurs tronquées. Aucun contenu de document, aucun secret.
- Écran « Journal d'audit » (admin et auditeur) : filtres, pagination, **vérification d'intégrité** en un clic.
- Les traces métier critiques (`decided_by`, `corrected_by`) sont **transactionnelles** ; le journal d'audit est écrit hors transaction (il enregistre aussi les refus) et ne fait jamais échouer une requête (l'échec est journalisé).

## 7. P5.6 — Secrets, configuration, dépendances

- **Recherche de secrets** (`scripts/p5_secrets_scan.py`, valeurs jamais affichées) : 588 fichiers suivis ou non ignorés + historique Git : **0 occurrence non justifiée**, 0 fichier sensible (`.env`, `.pem`, `.key`…), 0 clé dans l'historique ; 22 faux positifs examinés et **justifiés un par un** (`data/p5/secrets-allowlist.json` : gabarits, adresses publiques, constantes de test).
- **Configuration** : un seul point (`backend/app/core/config.py`) ; développement = `APP_ENV=local` + `.env` externe ; tests = `APP_ENV=test` (`conftest.py`, base en mémoire) ; déploiement = `compose.v3.yaml` + `.env.v3` (gabarit `.env.v3.example` sans valeur, fichier réel ignoré par Git). Garde-fous : `AUTH_ENABLED=false` interdit en production ; `DEBUG`/`SQL_ECHO` interdits en production ; clé de chiffrement obligatoire en production ; ports PostgreSQL protégés refusés.
- **Node.js** : v26.15.1 = LTS « Lithium » (publiée le 2026-12-17), **dernière version de sa branche** (vérifié sur nodejs.org).
- **npm** : 718 paquets, `npm audit` = **0 vulnérabilité** ; `package-lock.json` présent (installation reproductible).
- **Python** : 101 paquets, `requirements.txt` entièrement épinglé (aucune dérive avec l'environnement) ; `pip-audit` (PyPI/OSV) : 2 alertes au départ, **1 restante** après correction.
  - **dnspython 2.9.1 → 2.9.2** (GHSA-vvf4-9x63-8xvv, consommation mémoire par un fichier de zone DNS) : correctif de patch **appliqué** et épinglé (dépendance de `email-validator`, qui n'analyse aucune zone DNS).
  - **Pillow 13.0.0** (GHSA-rr9w-vmjp-9cg9, `ImageMath` : division entière) : **aucune version corrigée publiée** ; `ImageMath` n'est utilisé ni par le projet ni par EasyOCR (vérifié par recherche). Risque résiduel accepté et documenté ; à revérifier à chaque mise à jour.
  - `torch 2.15.0+cpu` : non auditable sur PyPI (construction CPU de l'index PyTorch) — signalé.
- Dépendance ajoutée : `cryptography==51.0.1` (+ `cffi`, `pycparser`), roues binaires (≈ 4 Mo). Aucune mise à niveau massive.

## 8. P5.7 — Observabilité

- `GET /health` (vivacité) et `GET /health/ready` (base joignable ; réponse minimale, 503 sinon) : publics et sans détail.
- `GET /system/status` (admin, auditeur) : API (version, environnement, durée de fonctionnement), authentification activée ou non, base (latence mesurée), **migrations (version courante contre tête Alembic)**, worker et planificateur (**battements** enregistrés en base : « jamais vu » / « opérationnel » / « silencieux » / « désactivé »), file d'ingestion par statut.
- `GET /system/metrics` : requêtes par route et par classe de statut, latence p50/p95 sur les 1000 dernières requêtes — **par processus API, depuis son démarrage** (dit tel quel dans l'interface). Aucune métrique estimée ou extrapolée.
- Écran « État du système » (actualisation 10 s) ; message explicite si la base est hors service.

## 9. P5.8 — Docker Compose V3

`compose.v3.yaml` (projet `veriflowx-v3`) : `db` (PostgreSQL 16, port interne 5441, **non publié**), `migrate` (Alembic, une fois), `api`, `ui` (relais + React, dans l'espace réseau de l'API), `worker`. Image : la **surcouche** `veriflowx-demo:p1-tesseract` reconstruite en quelques secondes (Tesseract + code courant + deux roues Python légères) : **aucun retéléchargement de torch ni d'EasyOCR**. Volumes et réseau propres ; aucun volume ni port de la démonstration (18080 / 55440 / volumes `veriflowx-demo_*`) n'est touché (les modèles EasyOCR ont été **copiés en lecture seule** depuis le volume de la démonstration). Un seul port publié : `127.0.0.1:18082`. Secrets obligatoires dans `.env.v3` (aucune valeur par défaut) ; authentification imposée.

Vérifié sur la pile conteneurisée :
- démarrage dans l'ordre (base saine → migration → API saine → relais) ; migrations à la tête `c6e8f3a1d2b7` ;
- création du premier administrateur **dans le conteneur** (second `bootstrap` refusé) ;
- parcours Playwright sur `http://127.0.0.1:18082` (**4/4**) : première connexion + changement obligatoire, création de l'opérateur, état système réel (base, migrations, worker, planificateur désactivé), import d'un **PDF natif** (PyMuPDF) et d'une **image** (OCR EasyOCR, ≈ 4 min au premier passage sur CPU) → champs extraits, aucune approbation automatique, journal d'audit + chaîne intègre, accès anonyme 401 ;
- **persistance** : recréation forcée des conteneurs → mêmes 3 comptes, 4 documents, 4 factures, 25 événements d'audit, connexion toujours possible ;
- **sauvegarde / restauration** : `pg_dump -Fc` (55 Ko) + copie des téléversements ; restauration dans une base jetable : mêmes effectifs, **chaîne d'audit valide (25/25)** ; base jetable supprimée.

Procédure de sauvegarde et de restauration (ordre recommandé : arrêter l'API et le worker, ou accepter un instantané cohérent de la base) :

```powershell
$d = "docker compose -f compose.v3.yaml --env-file $env:LOCALAPPDATA\VeriFlowX-P5\v3.env"
# sauvegarde
iex "$d exec -T db pg_dump -p 5441 -U veriflow_v3 -d veriflow_v3 -Fc" > sauvegarde.dump
iex "$d cp api:/data/uploads .\sauvegarde-uploads"
# restauration dans une base vierge (jamais par-dessus une base en service)
iex "$d exec -T db psql -p 5441 -U veriflow_v3 -d postgres -c 'CREATE DATABASE veriflow_restauree'"
Get-Content -Raw -Encoding Byte sauvegarde.dump | iex "$d exec -T db pg_restore -p 5441 -U veriflow_v3 -d veriflow_restauree --no-owner"
# contrôle : effectifs puis chaîne d'audit (/audit/verify après avoir pointé DATABASE_URL sur la base restaurée)
```

Conserver aussi `CONNECTOR_TOKEN_KEY` (sans elle, les jetons OAuth sauvegardés sont illisibles) séparément des sauvegardes.

Limite : le retour OAuth n'est pas relayé par le relais et l'API n'est pas publiée : **les connexions OAuth réelles se font avec la pile locale de développement** (URI de redirection sur le port 18090) ; leur décision pour la pile conteneurisée relève de P6.

## 10. P5.9 — CI/CD

`.github/workflows/ci.yml` — **préparé, non publié, jamais exécuté sur GitHub** : jobs `backend` (compilation, imports, secrets, `pytest` complet, tests PostgreSQL avec service `postgres:16`, migrations montée/descente/montée, `pip-audit`), `frontend` (`npm ci`, typecheck, lint, tests, build, `npm audit --audit-level=high`), `compose` (validation de `compose.v3.yaml`), `e2e` (manuel). Privilèges minimaux (`contents: read`), aucun secret requis, concurrence annulée, versions de Python/Node fixées, dépendances épinglées (`requirements.txt`, `package-lock.json`).

Étapes **rejouées localement** (hors exécuteurs GitHub) : compilation et imports ✔ ; contrôle de secrets ✔ (0) ; `pytest` complet ✔ (§11) ; tests PostgreSQL ✔ ; migrations (11 révisions) montée / descendue / remontée sur base jetable, tête `c6e8f3a1d2b7` ✔ ; `pip-audit` ✔ (1 alerte restante, §7) ; typecheck, lint, 36 tests, build, `npm audit` (0) ✔ ; `docker compose config` ✔. **Non rejoué** : `npm ci` (il réinstallerait les 191 Mo hors OneDrive), l'installation Python complète sous Linux (torch), le service PostgreSQL de GitHub. **Ce workflow ne doit pas être présenté comme validé tant qu'il n'a pas tourné sur GitHub.**

## 11. P5.10 — Qualification finale

### Résultats
- **Backend** : suite complète finale (`tests` + `scripts/v3_cv`, avec le PostgreSQL isolé) : **1184 passés, 0 échec, 5 ignorés** (tests P2.10 qui exigent des checkpoints et corpus locaux absents ; sans rapport avec P5). Dont **91 tests nouveaux** (`test_p5_security` 47, `test_p5_cli_and_concurrency` 4, `test_p5_tools` 9, `test_frontend_server_p5` 31). Une première exécution complète avait signalé 1 échec : un test de concurrence de l'audit comptait les lignes de toutes les exécutions précédentes sur une table persistante (défaut du test, pas du produit) ; il compte désormais par marqueur unique, a été rejoué deux fois, puis la suite complète a été relancée.
- **Frontend** : TypeScript sans erreur, ESLint 0 avertissement, **36 tests** (dont une régression prouvée rouge sur l'ancien code), build ✔, `npm audit` 0.
- **Playwright sur la pile réelle (28/28)** : 4 sessions de préparation + 12 parcours P4 adaptés aux rôles + 12 parcours P5 (anonyme, connexion, 4 rôles × menu et accès directs, CSRF/origine, administration + changement obligatoire + révocation, verrouillage, approbation/séparation des tâches/audit, audit et état système, lectures protégées). **Pile conteneurisée : 4/4.** axe-core (WCAG A/AA) : 0 violation grave ou critique sur connexion, utilisateurs, audit, système.
- **Concurrence du planificateur, plusieurs processus** (`scripts/p5_race_probe.py`, base jetable du cluster isolé) : 4 processus lancent en même temps une exécution pour le même connecteur, 25 essais par mode → **ancien contrôle : 25/25 doublons** ; avec le verrou de ligne : **0/25** ; avec verrou + index unique partiel : **0/25**. Test permanent à 4 processus (`tests/test_p5_cli_and_concurrency.py`) : une seule exécution gagne.

### Défauts réels trouvés et corrigés pendant la qualification
1. **Course du planificateur** (ci-dessus) : le contrôle « une exécution est-elle déjà en cours ? » lisait puis écrivait sans verrou ; deux processus pouvaient synchroniser le même connecteur en double. Corrigé (verrou de ligne + index unique partiel + refus 409).
2. **La connexion « réussie » ne mettait pas l'écran à jour** : `queryClient.clear()` détachait la requête de session observée. Révélé par Playwright (invisible en test unitaire simulé) ; corrigé, test de régression vérifié rouge sur l'ancien code.
3. **Verrouillage par accumulation** : les échecs de connexion ne s'effaçaient jamais ; cinq fautes de frappe espacées de plusieurs jours verrouillaient un compte. Compteur à fenêtre glissante.
4. **Journal d'audit noyé** : l'interface interroge les factures toutes les 20 s via la route d'export, qui est auditée. Séparation : `GET /invoices` (lecture, sans audit) et `/exports/*` (téléchargement, audité, permission distincte).
5. **SSRF à la création des connecteurs** : liste d'hôtes de téléchargement validée par une expression permissive. Désormais la liste blanche Microsoft stricte, dès la création.
6. **Fuite de `code` et `state` OAuth** dans les journaux d'accès (paramètres d'URL). Masqués.
7. Ordre du retour OAuth (503 avant 401), transaction ouverte par l'autorisation (`db.begin()` des services), perte de session sur panne réseau passagère : corrigés.

### Tests existants adaptés (modifiés explicitement, jamais contournés)
- `tests/conftest.py` : `APP_ENV=test`, `AUTH_ENABLED=false` (suite historique en mode local sans authentification) ; les nouveaux tests activent l'authentification.
- `test_invoice_corrections.py`, `test_invoice_line_items_a2.py`, `test_invoice_validation.py`, `test_settings.py` : les sous-processus « production » reçoivent `AUTH_ENABLED=true` (la production l'exige désormais).
- `test_frontend_server.py`, `test_frontend_server_p4.py` : « approve/reject jamais relayées » retiré (décision P5 assumée, couverte par `test_frontend_server_p5.py`) ; le test d'anti-empoisonnement keep-alive utilise une autre route refusée ; `Set-Cookie` n'est plus « jamais relayé » mais limité à `/auth/*` et aux deux cookies de session.
- `p4.spec.ts` : rôles (opérateur par défaut, administrateur pour les intégrations, validateur pour l'export), en-tête CSRF, flux `/invoices`, comportement en panne réseau (session connue conservée, rechargement → écran de connexion).

## 12. Captures authentiques

`docs/v3/captures-p5/` : 01 connexion · 02 opérateur connecté · 03 menus des quatre rôles · 04 administration des utilisateurs · 05 changement obligatoire · 06 session révoquée · 07 décision du validateur · 08 séparation des tâches (refus de l'API) · 09 journal d'audit · 10 état du système · 11–14 pile conteneurisée (administrateur, état système, document OCR, audit).

## 13. Risques résiduels

1. **Mode sans authentification** : existe pour le développement local ; interdit en production, signalé (journal, bandeau rouge, `/system/status`). Ne jamais l'activer sur une machine partagée.
2. **Limitation par adresse** : derrière le relais local, tous les clients partagent la même adresse ; la limite globale (60/min) est un compromis. Le verrouillage par compte (15 min) permet à qui connaît un identifiant de le verrouiller (déni de service ciblé) ; déblocage par l'administrateur (`cli_users unlock`, réinitialisation).
3. **Un seul processus API supposé** : compteurs de connexion, métriques, états OAuth en attente et planificateur sont en mémoire ; plusieurs réplicas exigeraient un magasin partagé. (La concurrence du *planificateur entre processus* est, elle, protégée en base.)
4. **Journal d'audit** : les déclencheurs et la chaîne détectent une modification partielle, mais un titulaire du rôle propriétaire de la base peut supprimer les déclencheurs et recalculer toute la chaîne. Atténuation recommandée en déploiement : rôle applicatif sans droit de modification, ancrage périodique de l'empreinte de tête hors de la base. Écriture « au mieux » (jamais bloquante) : en cas de panne du journal, l'événement est perdu (la trace transactionnelle des décisions subsiste).
5. **Cookie `Secure`** désactivé en HTTP local : à activer (`SESSION_COOKIE_SECURE=true`) derrière HTTPS ; aucun TLS n'est fourni (application locale uniquement, avant P6).
6. **Pas d'authentification multifacteur**, de réinitialisation par e-mail ni de liste de sessions par utilisateur ; la réinitialisation est faite par l'administrateur.
7. **Verrouillage d'inactivité** : le rafraîchissement automatique maintient la session serveur ; l'inactivité est détectée côté navigateur (15 s de granularité) puis par la révocation serveur si l'onglet est fermé.
8. **Pillow** (§7) et les bibliothèques natives (Tesseract, OpenCV, MuPDF) ne sont pas auditées au-delà de `pip-audit` ; aucune analyse d'image Docker (Trivy) n'a été lancée.
9. **Workflow CI** non validé sur GitHub ; **OAuth réel**, **webcam physique** et **factures réelles** : P6.
10. Le **retour OAuth** n'est possible qu'avec la pile locale de développement (§9).

## 14. Commandes de démarrage

```powershell
# Pile locale (base isolée 55460, API 18090, worker, interface 18081)
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\p4_stack.ps1 start     # stop | status
# Premier administrateur (une seule fois par base)
$env:DATABASE_URL = "postgresql+psycopg://runner@127.0.0.1:55460/veriflow_p3_local"; $env:APP_ENV = "local"
& "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe" -m backend.app.cli_users bootstrap --username <identifiant>
# Pile conteneurisée V3 (secrets dans .env.v3, voir .env.v3.example)
docker build -f Dockerfile.overlay-tesseract -t veriflowx-demo:p1-tesseract .
docker compose -f compose.v3.yaml --env-file .env.v3 up -d
docker compose -f compose.v3.yaml --env-file .env.v3 run --rm api python -m backend.app.cli_users bootstrap --username <identifiant>
# Qualification
python -m pytest tests scripts/v3_cv -q            # avec les variables VERIFLOW_P11_TEST_POSTGRES_* pour les tests PostgreSQL
python scripts/p5_secrets_scan.py ; python scripts/p5_dependency_inventory.py --json data/p5/dependency-inventory.json
python scripts/p5_race_probe.py                    # base jetable du cluster isolé
cd frontend\app; npx playwright test --project=setup --project=p4 --project=p5
```

## 15. Tâches restantes

- **Développement P5 : aucune.**
- À décider ou à faire (P6 / déploiement) : exécuter le workflow sur GitHub après autorisation de publier ; configurer HTTPS et `SESSION_COOKIE_SECURE` avant toute exposition ; rôle de base de données sans droit de modification sur l'audit et ancrage de l'empreinte ; décider du retour OAuth dans la pile conteneurisée ; connexions OAuth, webcam et factures réelles ; supprimer les comptes de test `e2e.*` de la base de développement isolée lorsqu'elle sera réutilisée.

## 16. Fichiers

Créés : `backend/app/security/` (`passwords`, `sessions`, `rbac`, `audit`, `deps`, `metrics`, `middleware`, `heartbeat`), `backend/app/models/auth.py`, `backend/alembic/versions/c6e8f3a1d2b7_create_auth_audit.py`, `backend/app/api/routes/{auth,users,audit_log}.py`, `backend/app/cli_users.py`, `tests/test_p5_{security,cli_and_concurrency,tools}.py`, `tests/test_frontend_server_p5.py`, `scripts/p5_{secrets_scan,dependency_inventory,race_probe,e2e_users}.py`, `data/p5/`, `compose.v3.yaml`, `.env.v3.example`, `.github/workflows/ci.yml`, `frontend/app/src/{lib/auth.tsx,pages/{Login,Users,Audit,System}.tsx,features/{PasswordForm,DecisionPanel}.tsx,auth.test.tsx,test/{auth.ts,logout.tsx}}`, `frontend/app/e2e/{auth.setup,p5.spec,docker.spec}.ts`, `docs/v3/captures-p5/`.

Modifiés : `backend/app/main.py` (`create_app`, autorisation sur tous les routeurs), `core/config.py`, `routes/{health,invoices,connectors}.py`, services `{invoice_correction,invoice_validation,oauth,connector_control,ingestion_worker}_service.py`, `models/connector.py`, `requirements.txt` (cryptography, cffi, pycparser, dnspython), `Dockerfile.overlay-tesseract`, `frontend/serveur_local.py`, `frontend/public/js/api.js` (D1), `frontend/contracts/veriflow-api.ts`, pages et composants React (Layout, App, Documents, Exports, Integrations, ReviewPanel, queries, api, schemas), les tests listés en §11, `.gitignore`, `frontend/README.md`, `docs/v3/P3-oauth-configuration.md`, `VERIFLOW_X_ROADMAP_FINALE.md`.
