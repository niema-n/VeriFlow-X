# Guide d'installation reproductible

Deux parcours. **A (Docker Compose V3)** est celui qui a été rejoué de zéro pour la recette P6 (pile vierge : migrations depuis une base vide, premier administrateur, 15 étapes de recette). **B (développement local)** sert à modifier le code.

## 0. Prérequis

| Élément | Version testée | Remarque |
|---|---|---|
| Windows 11 | 10.0.26300 | PowerShell 5.1 ; la stratégie d'exécution bloque les `.ps1` non signés : toujours `powershell -NoProfile -ExecutionPolicy Bypass -File …` |
| Docker Desktop | moteur Linux (WSL 2) | ≥ 8 Go de RAM disponibles (EasyOCR) ; ≈ 10 Go de disque |
| Git | — | — |
| (parcours B) Python 3.11, Node.js 26 LTS | Python 3.11.x ; Node v26.15.1 | Node portable accepté ; pas d'installation système requise |

Ports utilisés : **18082** (interface Docker V3), 18081 / 18090 (pile locale), 55460 (PostgreSQL isolé de développement). Les ports 5432, 55432, 55433 sont **refusés par conception** (bases protégées). Le port 18080 appartient à la démonstration historique, qu'il ne faut pas toucher.

## A. Docker Compose V3

### A1. Image
L'image applicative est `veriflowx-demo:p1-tesseract`.

```powershell
# Cas 1 (validé) : l'image de base veriflowx-demo:local existe déjà sur la machine → surcouche légère (quelques secondes, aucun téléchargement lourd)
cd frontend\app; npm ci; npm run build; cd ..\..                      # produit frontend\dist (interface React)
docker build -f Dockerfile.overlay-tesseract -t veriflowx-demo:p1-tesseract .

# Cas 2 (machine vierge) : construction complète (≈ 1,8 Go : torch CPU + EasyOCR). NON rejouée dans cette session.
cd frontend\app; npm ci; npm run build; cd ..\..
docker build -t veriflowx-demo:p1-tesseract .
```

Les modèles EasyOCR (≈ 95 Mo) sont téléchargés au premier usage dans le volume `models` ; **hors connexion**, copiez-les d'un volume existant (voir `docs/v3/P5-cloture-rapport.md` §9, copie en lecture seule).

### A2. Secrets (jamais dans le dépôt)

```powershell
Copy-Item .env.v3.example $env:LOCALAPPDATA\VeriFlowX-P5\v3.env      # ou tout dossier hors OneDrive
# POSTGRES_PASSWORD : hexadécimal
-join ((1..24) | ForEach-Object { '{0:x2}' -f (Get-Random -Maximum 256) })
# CONNECTOR_TOKEN_KEY : clé Fernet (chiffre les jetons OAuth)
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```
Collez les deux valeurs dans le fichier. Sans elles, Compose refuse de démarrer (aucune valeur par défaut).

### A3. Démarrage et vérification

```powershell
$env = "$env:LOCALAPPDATA\VeriFlowX-P5\v3.env"
docker compose -f compose.v3.yaml --env-file $env up -d
docker compose -f compose.v3.yaml --env-file $env ps                    # db, api, ui : healthy ; migrate : Exited (0) ; worker : Up
docker compose -f compose.v3.yaml --env-file $env exec -T api alembic current     # c6e8f3a1d2b7 (head)
curl http://127.0.0.1:18082/api/v1/health/ready                         # {"status":"ready"}
```

### A4. Premier administrateur (aucun compte par défaut)

```powershell
# Interactif : mot de passe saisi masqué (12 caractères minimum)
docker compose -f compose.v3.yaml --env-file $env run --rm api python -m backend.app.cli_users bootstrap --username admin.principal
# Automatisé : mot de passe lu sur l'entrée standard (aucun fichier dans le conteneur) ; changement exigé à la première connexion
Get-Content secret.txt | docker compose -f compose.v3.yaml --env-file $env exec -T api python -m backend.app.cli_users bootstrap --username admin.principal --password-file /dev/stdin
```
`bootstrap` ne fonctionne qu'**une seule fois** (base sans compte) ; ensuite : `create --role …`, `reset-password`, `unlock`, `list`. Ouvrez <http://127.0.0.1:18082/> et connectez-vous.

### A5. Arrêt, reprise, sauvegarde
Voir `docs/v3/SAUVEGARDE-RESTAURATION.md`. Arrêt sans perte : `docker compose … stop` (reprise : `start`). **Ne jamais** ajouter `-v` à `down` : cela supprime la base.

## B. Développement local (Windows)

```powershell
python -m venv "$env:LOCALAPPDATA\VeriFlowX\venv"
& "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe" -m pip install -r requirements.txt         # torch CPU : index PyTorch déclaré dans le fichier
# Node : version portable (zip officiel, SHA-256 à vérifier) décompressée dans %LOCALAPPDATA%\VeriFlowX-Node
cd frontend\app; npm ci; npm run build; cd ..\..
# PostgreSQL isolé (port 55460) + API (18090) + worker + interface (18081) : migrations appliquées par le script
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\p4_stack.ps1 start      # stop | status
```
Ensuite créez l'administrateur (`python -m backend.app.cli_users bootstrap` avec `DATABASE_URL` pointant sur la base isolée). `scripts/p4_stack.ps1` contient les chemins et ports ; adaptez-le si vos dossiers diffèrent.

## C. Vérification de l'installation (recette automatisée)

```powershell
python scripts\p6_recette.py --admin-file <fichier json base_url/username/password> --fixtures <dossier de fixtures P4>
```
Génère `data/p6/recette-report.json` (15 étapes). Les fixtures s'obtiennent avec `python frontend\app\e2e\make_fixtures.py`.

## D. Tests

```powershell
python -m pytest tests scripts/v3_cv -q            # avec VERIFLOW_P11_TEST_POSTGRES_URL / _CLUSTER_ID / _SERVER pour les tests PostgreSQL
cd frontend\app; npm run typecheck; npm run lint; npm test; npx playwright test --project=setup --project=p4 --project=p5
```
Les 5 tests « P2.10 » exigent des artefacts locaux (voir `docs/v3/P6-recette-finale.md` §1 pour la correspondance des variables `P210_*`).
