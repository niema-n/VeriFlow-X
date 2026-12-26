# VeriFlow X — interface web locale

Deux interfaces coexistent, servies par le même relais same-origin `serveur_local.py` :

| Interface | Dossier | Rôle |
|---|---|---|
| **Application React (P4)** | `app/` (sources) → `dist/` (build) | Interface de référence : tableau de bord, documents, visionneuse, capture caméra/vidéo, revue humaine, Smart Matching, anomalies, intégrations, exports. |
| **D1** | `public/` | Interface minimale **conservée comme solution de secours** (`--ui d1`). Elle n'est ni modifiée ni supprimée. |

Sans option, `serveur_local.py` sert l'application React si `frontend/dist/index.html` existe, sinon D1.

## Démarrage rapide (pile locale complète)

La stratégie d'exécution PowerShell du poste bloque les scripts non signés : lancez-les avec `-ExecutionPolicy Bypass` (effet limité à la commande).

```powershell
cd "C:\Users\nassi\OneDrive\Desktop\VeriFlow X"
powershell -ExecutionPolicy Bypass -File .\scripts\p4_stack.ps1 build    # une fois : construit frontend\dist (Node portable, voir ci-dessous)
powershell -ExecutionPolicy Bypass -File .\scripts\p4_stack.ps1 start    # PostgreSQL isolé 55460 + API 18090 + worker + interface http://127.0.0.1:18081/
powershell -ExecutionPolicy Bypass -File .\scripts\p4_stack.ps1 status
powershell -ExecutionPolicy Bypass -File .\scripts\p4_stack.ps1 stop     # n'arrête que les processus lancés par le script
```

Lancez `start` depuis un terminal normal : lancé depuis un outil qui attend la fin des sous-processus, il peut sembler ne pas rendre la main (la pile démarre quand même). Le port 18080 reste réservé à la démonstration Docker (`compose.yaml`). Docker Desktop doit être démarré (le conteneur `veriflowx-p3-test-pg` est lancé par le script).

## Développement et qualification de l'application React

Node.js n'était pas installé : une version LTS portable (v26.15.1, SHA-256 vérifié) est dans `%LOCALAPPDATA%\VeriFlowX-Node\`. `frontend/app/node_modules` est une **jonction** vers `%LOCALAPPDATA%\VeriFlowX-Node\modules-app\` (évite la synchronisation OneDrive de milliers de fichiers).

```powershell
$env:PATH = "$env:LOCALAPPDATA\VeriFlowX-Node\node-v26.15.1-win-x64;$env:PATH"
cd frontend\app
npm run typecheck      # tsc --noEmit (inclut frontend/contracts/veriflow-api.ts et les assertions schéma <-> contrat)
npm run lint           # eslint, 0 avertissement
npm test               # vitest : 25 tests (schémas validés sur des réponses réelles de l'API, règles de correction, géométrie, composants)
npm run build          # tsc + vite build -> ..\dist
# Parcours Playwright sur la pile RÉELLE (Edge installé, caméra simulée par Edge ; aucun navigateur n'est téléchargé) :
python e2e\make_fixtures.py                                   # PDF, vidéo MP4 et flux caméra SYNTHÉTIQUES
$env:VERIFLOW_FAKE_CAMERA = "$env:LOCALAPPDATA\VeriFlowX-P4\fixtures\scene-1080p.y4m"
npm run e2e            # 11 parcours ; captures dans docs\v3\captures-p4\
```

## Architecture de l'application React

React 19, TypeScript strict, Vite, Tailwind CSS 4 (jetons de thème clair/sombre), composants de type shadcn/ui écrits à la main (Radix Tabs/Switch/Slot, boîtes de dialogue `<dialog>` natives : aucun style injecté, compatible avec la CSP stricte), TanStack Query (cache, rafraîchissement automatique 2–20 s selon l'activité), React Router, Recharts, Zod (validation à l'exécution de chaque réponse de l'API), pdf.js (visionneuse).

| Élément | Rôle |
|---|---|
| `src/lib/api.ts`, `queries.ts`, `schemas.ts` | Seul accès réseau (`/api/v1`, même origine). Une réponse inattendue devient une erreur explicite, jamais une donnée inventée. |
| `src/lib/analytics.ts`, `money.ts` | Indicateurs calculés sur les données réelles ; montants en BigInt, jamais en flottant. |
| `src/lib/corrections.ts`, `geometry.ts`, `capture.ts` | Mêmes règles que le serveur (formats, motif, convexité des quatre coins), dHash des doublons, résolution négociée. |
| `src/pages/*`, `src/features/*` | Écrans et fonctionnalités. |
| `../contracts/veriflow-api.ts` | Contrat TypeScript, compilé avec l'application (alias `@contracts`). |

## Sécurité du relais (inchangée dans son principe, étendue à ce qui est nécessaire)

- Écoute sur 127.0.0.1 uniquement ; en-tête Host contrôlé (DNS rebinding) ; origine/`Sec-Fetch-Site`/`Forwarded` refusés avant tout relais ; liste fermée de routes ; corps bornés (JSON 16 Ko, image 11 Mo, vidéo/lot 51 Mo).
- Ajouts P4 : lecture des connecteurs et des exports ; écriture de connecteurs (création, connexion, déconnexion, synchronisation, **intervalle** en `PUT`) ; analyse/redressement/vidéo de captures.
- **Jamais relayés** : approbation et rejet de facture, retour OAuth (`/connectors/oauth/callback` arrive directement sur l'API, à l'URI de redirection déclarée), OCR forcé, suppression.
- CSP : `script-src 'self'`, `style-src 'self'`, aucun script ni style en ligne, `media-src 'self' blob:` (aperçu caméra/vidéo) ; `Permissions-Policy: camera=(self)`, micro et géolocalisation interdits.
- Correctif de robustesse : un POST refusé avant lecture du corps referme désormais la connexion après avoir vidé le corps (sinon le corps non lu était interprété comme la requête suivante : réponse 501).

## Interface de secours D1

Les instructions ci-dessous concernent D1 (`--ui d1`), inchangées.

## Démarrage local sur le cluster de développement

Prérequis : le cluster veriflow-dev est démarré.

```powershell
& "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe" -B -I "$env:LOCALAPPDATA\VeriFlowX-Dev\outils\veriflow-dev.py" etat
```

Ensuite, lancez l'API et l'interface :

```powershell
& "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe" -B -I "$env:LOCALAPPDATA\VeriFlowX-Dev\outils\lancer-d1-veriflow-dev.py"
```

Le lanceur demande le mot de passe de `veriflow_dev_app` en saisie masquée. Il démarre ensuite :

- l'API sur `127.0.0.1:8000` ;
- l'interface sur `http://127.0.0.1:8080/`.

Ctrl+C arrête les deux.

Pour lancer seulement l'interface devant une API déjà démarrée :

```powershell
& "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe" -B frontend\serveur_local.py --port 8080 --api http://127.0.0.1:8000
```

## Sécurité, en mode local uniquement

Il n'y a **aucune authentification et aucun contrôle d'accès utilisateur**. L'interface le signale sur chaque page.

**Réseau.**

- Le serveur et l'API écoutent seulement sur 127.0.0.1.
- L'en-tête Host est vérifié, contre le DNS rebinding.
- Les requêtes venant d'une autre origine ou d'un autre site sont refusées avant tout relais.

**Routes relayées.**

- Seules les routes de lecture, d'import, d'analyse, d'enregistrement des lignes et de rapprochement sont relayées.
- L'approbation et le rejet de facture ne sont pas accessibles depuis l'interface. Seule la correction d'un champ (`PATCH /api/v1/invoices/{id}/correct`, motif obligatoire) est relayée ; la facture reste « en attente ».

**Navigateur.**

- La politique CSP est stricte : aucun script en ligne, aucune ressource externe.
- Les données sont toujours insérées comme du texte, jamais comme du HTML.

**Base de données.**

- Aucun mot de passe n'est présent dans l'interface.
- L'interface n'a aucun accès direct à la base : elle passe toujours par l'API.

## Règles métier affichées

L'interface distingue strictement sept états :

- document importé ;
- extraction complète, partielle ou impossible ;
- analyse enregistrée ;
- lignes enregistrées ;
- correspondance confirmée ;
- écart démontré ;
- révision humaine requise.

L'approbation financière n'est affichée qu'à partir de `validation_status`, c'est-à-dire d'une décision humaine. Un rapprochement « cohérent » ou une ligne « Correspondance confirmée » n'est jamais présenté comme une approbation : la valeur réelle `financial_approval` renvoyée par l'API est affichée.

## Tests

```powershell
& "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests\test_frontend_server.py
& "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe" -B frontend\e2e_parcours.py --url http://127.0.0.1:8080 --pdf <dossier des PDF synthétiques> --sortie <dossier des captures>
```

Le parcours e2e importe des documents : lancez-le uniquement sur une base de démonstration contenant des documents synthétiques.

## P5 — authentification, rôles et pile conteneurisée

L'API exige désormais une **session** (cookie `vfx_session`, HttpOnly, SameSite=Lax) et un **jeton CSRF** (`X-CSRF-Token`, copie du cookie `vfx_csrf`) sur toute requête qui modifie l'état. Rôles : `admin`, `operator`, `validator`, `auditor` (matrice dans `backend/app/security/rbac.py`, appliquée côté serveur). Aucun compte n'existe par défaut.

```powershell
# 1. Créer le premier administrateur (mot de passe saisi masqué, 12 caractères minimum)
python -m backend.app.cli_users bootstrap --username <identifiant>
# 2. Pile locale de développement (base isolée + API 18090 + worker + interface 18081)
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\p4_stack.ps1 start
# 3. Pile conteneurisée V3 (port 18082, base et volumes propres) : voir docs/v3/P5-cloture-rapport.md §8
docker compose -f compose.v3.yaml --env-file .env.v3 up -d
```

Parcours Playwright (comptes de test aléatoires, base isolée uniquement) :

```powershell
python scripts\p5_e2e_users.py        # avec DATABASE_URL pointant sur la base de développement isolée
cd frontend\app; npx playwright test --project=setup --project=p4 --project=p5
$env:VERIFLOW_UI = "http://127.0.0.1:18082"; npx playwright test --project=docker   # pile conteneurisée
```

Le relais same-origin ne transmet que les cookies `vfx_session` et `vfx_csrf`, et ne renvoie de `Set-Cookie` que pour `/api/v1/auth/*`. L'interface de secours D1 envoie le même jeton CSRF ; sans session, elle affiche qu'il faut se connecter depuis l'application principale.
