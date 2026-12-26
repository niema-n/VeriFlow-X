# Checklist de livraison et de préparation à une publication GitHub

Aucun commit, aucune publication n'a été faite : **toute l'œuvre P1–P6 est actuellement non versionnée** (le dépôt Git ne contient que le commit « Initial backend setup »). Cette checklist dit ce qui est prêt et ce qui reste à décider. Légende : ✅ vérifié dans cette session · ⚠ à décider/faire · ⛔ non fait.

## 1. Contenu du dépôt (`python scripts/p6_repo_audit.py` → `data/p6/repo-audit.json`)

| Contrôle | Résultat |
|---|---|
| Fichiers livrés (suivis ou non ignorés) / poids | ✅ **≈ 760 fichiers, ≈ 46 Mo** (`data/p6/repo-audit.json`) |
| Environnements virtuels (`.venv-p212/` ≈ 229 Mo) | ✅ **ajoutés à `.gitignore`** (étaient livrés par erreur : un `git add .` les aurait versionnés) |
| Jeux de données tiers (SmartDoc échantillons, Open Images, masques) et poids de modèles (`*.onnx`, `*.pt`) | ✅ **ignorés** : non redistribués (licences) ; reconstruisibles par les scripts |
| Fichier > 5 Mo livré | ✅ aucun |
| Fichiers `.env` réels, clés, certificats | ✅ aucun (`.env.example`, `.env.docker.example`, `.env.v3.example` : modèles sans valeur) |
| Secrets (`scripts/p5_secrets_scan.py`, valeurs jamais affichées) | ✅ 0 occurrence non justifiée, 0 clé dans l'historique ; faux positifs justifiés un par un |
| Comptes et mots de passe de démonstration | ✅ générés à l'exécution, écrits hors dépôt (`%LOCALAPPDATA%\VeriFlowX-P6\`) |
| Captures d'écran | ✅ aucune donnée sensible visible (identifiants de test uniquement) ; index `docs/v3/captures/INDEX.md` |
| Données personnelles | ✅ aucune : documents fictifs ; la validation sur factures réelles n'est **pas** faite |

## 2. Dépendances, licences, artefacts

| Contrôle | Résultat |
|---|---|
| Python : `requirements.txt` entièrement épinglé | ✅ (aucune dérive avec l'environnement) |
| npm : `package-lock.json` présent | ✅ ; `npm audit` : 0 vulnérabilité |
| Vulnérabilités Python | ✅ 1 restante (Pillow, sans correctif ; non exploitable ici : `RISQUES-RESIDUELS.md`) |
| Inventaire des licences | ✅ `docs/v3/LICENCES.md` ; **PyMuPDF : AGPL-3.0 ou licence commerciale**, psycopg et python-bidi : LGPL, certifi : MPL-2.0 |
| Licence du projet | ⚠ **aucun fichier `LICENSE`** : à choisir (le choix conditionne l'usage de PyMuPDF sous AGPL) |
| Artefacts nécessaires aux tests P2.10 (checkpoint, ONNX, corpus DEV, correctif) | ✅ présents localement et **les 5 tests passent** ; non versionnés (voir `P6-recette-finale.md` §1) |
| Image Docker | ✅ surcouche reconstruite ; ⛔ la construction complète depuis une machine vierge (≈ 1,8 Go) n'a **pas** été rejouée |

## 3. Avant de publier sur GitHub (décisions et actions pour vous)

1. ⚠ Choisir la **licence** du projet et ajouter `LICENSE` ; relire `LICENCES.md` (AGPL de PyMuPDF).
2. ⚠ Vérifier **`git status`** : ≈ 750 fichiers non suivis. Proposition de découpage en commits par phase (non exécutée) : `P1` (OCR, extraction, exports) · `P2` (vision, scripts v3_cv, données de mesure) · `P3` (connecteurs, OAuth) · `P4` (interface React, relais, captures) · `P5` (sécurité, Compose V3, CI) · `P6` (recette, documentation, démonstration).
3. ⚠ **Auteur et e-mail Git** : vérifier la configuration locale avant le premier commit (aucun e-mail n'est écrit dans les fichiers du dépôt).
4. ⚠ Relire une dernière fois `python scripts/p5_secrets_scan.py` et `python scripts/p6_repo_audit.py` **après** vos propres ajouts.
5. ⚠ Décider de publier **les données de mesure** de `data/` (45 Mo environ, aucune donnée tierce brute) ou seulement les rapports.
6. ⚠ Publier le workflow `.github/workflows/ci.yml` n'est pas une validation : **il n'a jamais été exécuté sur GitHub**. Après publication : lancer le workflow, corriger les écarts (système Linux, version de Node, installation de torch), ne l'annoncer « vert » qu'à ce moment-là.
7. ⚠ Activer, côté GitHub : protection de branche, analyse de secrets (secret scanning), Dependabot.
8. ⛔ Ne **pas** exposer l'application sur Internet : `RISQUES-RESIDUELS.md` (HTTPS, MFA, ancrage d'audit).

## 4. Documents à joindre à un dossier de rendu académique

README · `P6-cahier-des-charges-final.md` · `docs/v3/uml/` · `P6-consolidation-scientifique.md` + `P6-tables-scientifiques.md` · `P6-recette-finale.md` · `P5-cloture-rapport.md` · `captures/INDEX.md` · `P6-demonstration.md` · `P6-checklist-validations-utilisateur.md` (ce qui reste à valider).

## 5. Reproductibilité (rejouable par un tiers)

| Étape | Commande | Rejouée |
|---|---|---|
| Pile vierge + migrations | `docker compose -f compose.v3.yaml --env-file … up -d` | ✅ (projet « recette », base vide → tête `c6e8f3a1d2b7`) |
| Premier administrateur | `cli_users bootstrap` | ✅ |
| Recette métier | `python scripts/p6_recette.py …` | ✅ |
| Tests backend / frontend / Playwright | `INSTALLATION.md` §D | ✅ |
| Tables et figures scientifiques | `python scripts/p6_gen_science.py` | ✅ |
| Documentation générée | `p6_gen_api_doc.py`, `p6_gen_er.py`, `p6_licenses.py` | ✅ |
| Construction d'image depuis zéro, CI GitHub | — | ⛔ |
