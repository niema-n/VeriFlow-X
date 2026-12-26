# VeriFlow X

**Extraction d'informations par OCR depuis des images et des PDF de factures — avec contrôles financiers, revue humaine et traçabilité.**
Projet académique (sujet 4 : *OCR-Based Information Extraction from Images and PDFs*) livré avec une application complète : API, worker, interface web, sécurité, déploiement Docker et évaluation scientifique documentée.

![Tableau de bord](docs/v3/captures-p4/02-dashboard.png)

## Principes

1. **Ne jamais inventer une valeur** : un champ ambigu reste vide (l'application s'abstient) ; la provenance de chaque valeur est affichée.
2. **Ne jamais approuver automatiquement** : l'approbation est une décision humaine authentifiée (rôle validateur, motif, séparation des tâches : l'auteur d'une correction n'approuve pas la même facture).
3. **Tout tracer** : journal d'audit en ajout seul, chaîné par hachage, avec identifiant de corrélation.
4. **Dire ce qui n'est pas validé** : aucune mesure sur factures réelles, modèle neuronal en **NO-GO**, connecteurs jamais synchronisés avec un fournisseur réel (voir « Statut »).

## Fonctionnalités

| Domaine | Contenu |
|---|---|
| Acquisition | import PDF/images (unitaire, multiple, lots idempotents), dossier surveillé, Hugging Face, **vidéo MP4 / webcam** avec qualité, résolution, déduplication, **confirmation des 4 coins** et correction de perspective (OpenCV) |
| OCR | politique **hybride** configurable et tracée : PyMuPDF (PDF natifs), Tesseract (PDF scannés), EasyOCR (images, repli) ; prétraitement mesuré, désactivé par défaut |
| Extraction | n° de facture, date, fournisseur, client, HT, TVA, TTC, devise, lignes ; contrôles financiers ; abstention |
| Revue | corrections avec motif et historique, conflits de modification, approbation/rejet signés, anomalies, Smart Matching facture / commande / livraison |
| Export | JSON et CSV (formules neutralisées), audités |
| Connecteurs | Google Drive, OneDrive, Outlook (OAuth PKCE, lecture seule, jetons chiffrés, synchronisation incrémentale, planification **désactivée par défaut**) — testés avec fournisseurs **simulés** |
| Sécurité | sessions, 4 rôles (administrateur, opérateur, validateur, auditeur) appliqués côté serveur, CSRF, verrouillage, limites, audit, observabilité |
| Déploiement | Docker Compose (API, relais + React, PostgreSQL, worker, migration) |

## Démarrage rapide (Docker, Windows 11)

```powershell
git clone <dépôt> ; cd "VeriFlow X"
cd frontend\app ; npm ci ; npm run build ; cd ..\..                                  # interface React
docker build -f Dockerfile.overlay-tesseract -t veriflowx-demo:p1-tesseract .          # ou « docker build -t … . » sur machine vierge (voir INSTALLATION.md)
Copy-Item .env.v3.example .env.v3                                                      # renseigner POSTGRES_PASSWORD et CONNECTOR_TOKEN_KEY
docker compose -f compose.v3.yaml --env-file .env.v3 up -d
docker compose -f compose.v3.yaml --env-file .env.v3 run --rm api python -m backend.app.cli_users bootstrap --username admin.principal
# → http://127.0.0.1:18082/
```
Démonstration clé en main (comptes et documents fictifs) : `scripts\p6_demo.ps1 start` puis `seed` — voir [la démonstration](docs/v3/P6-demonstration.md). Aucun compte n'existe par défaut.

## Démonstration P7 (moteur d'extraction expérimental)

Sur une copie de la démonstration, port 18091 ; la démonstration stable (18084) n'est pas modifiée.

```powershell
.\scripts\p7_demo.ps1 build    # interface + image, sans téléchargement
.\scripts\p7_demo.ps1 clone    # copie base et fichiers de la démo stable (première fois)
.\scripts\p7_demo.ps1 start    # http://127.0.0.1:18091/   |   stop   |   rollback
.\scripts\p6_demo.ps1 accounts # comptes de démonstration
```

Détails et limites : [rapport P7](docs/v3/P7-gestion-documentaire.md), [clôture](docs/v3/P7-cloture-globale.md), [scénario de 12 minutes](docs/v3/P7-demonstration.md).

## Qualité vérifiée

| Contrôle | Résultat |
|---|---|
| Tests backend (`pytest`, PostgreSQL isolé) | **1189 passés, 0 ignoré, 0 échec** |
| Frontend : TypeScript, ESLint, 36 tests, build, `npm audit` | propres, 0 vulnérabilité |
| Playwright sur la pile réelle (rôles, capture, sécurité) et sur Docker V3 | **28/28** et **4/4** |
| Recette métier de bout en bout (15 étapes, pile vierge) | `data/p6/recette-report.json` |
| Concurrence du planificateur entre processus | 0/25 doublons (25/25 avant correction) |
| Secrets dans le dépôt | 0 occurrence non justifiée |

## Statut — trois niveaux à ne pas confondre

| Niveau | Verdict |
|---|---|
| Clôture du développement | **atteinte** |
| Recette académique (démonstrable, reproductible, évaluation documentée) | **atteinte** |
| Aptitude à la production / exposition publique | **non atteinte** : pas de HTTPS ni de MFA, audit sans ancrage externe, CI jamais exécuté sur GitHub, aucune validation sur factures et fournisseurs réels |

Résultats scientifiques : OCR hybride justifié par mesures ; extraction prudente (précision élevée, rappel modeste) ; **segmentation neuronale NO-GO** (contour 0,67 < 0,90, latence 0,29 s > 0,15 s), INT8 rejeté, campagne corrective P2.15 reportée ; solution opérationnelle : OpenCV + confirmation humaine des 4 coins. Détail : [consolidation scientifique](docs/v3/P6-consolidation-scientifique.md).

## Documentation

| Besoin | Document |
|---|---|
| Installer | [INSTALLATION](docs/v3/INSTALLATION.md) |
| Utiliser | [Guide utilisateur](docs/v3/GUIDE-UTILISATEUR.md) · [Démonstration](docs/v3/P6-demonstration.md) |
| Administrer | [Guide administrateur](docs/v3/GUIDE-ADMINISTRATEUR.md) · [OAuth](docs/v3/P3-oauth-configuration.md) · [Sauvegarde](docs/v3/SAUVEGARDE-RESTAURATION.md) · [Dépannage](docs/v3/DEPANNAGE.md) |
| API | [Référence générée](docs/v3/API.md) |
| Comprendre | [Cahier des charges](docs/v3/P6-cahier-des-charges-final.md) · [UML](docs/v3/uml/) · [Captures](docs/v3/captures/INDEX.md) |
| Évaluer | [Consolidation scientifique](docs/v3/P6-consolidation-scientifique.md) · [Tables](docs/v3/P6-tables-scientifiques.md) · [Recette finale](docs/v3/P6-recette-finale.md) |
| Sécurité | [Rapport P5](docs/v3/P5-cloture-rapport.md) · [Risques résiduels](docs/v3/RISQUES-RESIDUELS.md) · [Licences](docs/v3/LICENCES.md) |
| Livrer / valider | [Checklist de livraison](docs/v3/P6-checklist-livraison.md) · [Validations à effectuer par vous](docs/v3/P6-checklist-validations-utilisateur.md) |
| Historique | [Roadmap](VERIFLOW_X_ROADMAP_FINALE.md) · [Ancienne référence technique](docs/v3/REFERENCE-TECHNIQUE-HISTORIQUE.md) |

## Organisation du dépôt

```
backend/            API FastAPI, modèles, services (OCR, extraction, connecteurs), sécurité (backend/app/security), migrations Alembic
frontend/           relais same-origin (serveur_local.py), interface de secours D1, application React (frontend/app), contrats TypeScript
scripts/            outils : pile locale (p4_stack.ps1), recette, démonstration, génération de docs, contrôles de sécurité, évaluation CV (v3_cv)
tests/              tests backend ; frontend/app/src et frontend/app/e2e : tests React et Playwright
data/               mesures et rapports versionnés (jamais de données personnelles ni de secrets)
demo/data/          documents fictifs de démonstration
docs/v3/            rapports de phase, guides, UML, captures
compose.v3.yaml     pile Docker V3 · Dockerfile, Dockerfile.overlay-tesseract
```

## Licence et données

Aucun fichier de licence n'a encore été choisi pour le projet (décision de l'auteur, voir la checklist de livraison). Les licences des dépendances sont inventoriées dans [LICENCES.md](docs/v3/LICENCES.md) ; **PyMuPDF est sous AGPL-3.0** (ou licence commerciale). Les jeux de données (CORD v2 CC BY 4.0, IEB v1, SmartDoc 2015, Open Images) restent soumis à leurs licences ; aucun n'est redistribué par le dépôt.
