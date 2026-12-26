# P6 — Recette finale et livraison

Date : 2026-12-23. Référence de départ : 1184 tests backend réussis, 5 ignorés, 36 tests frontend, 28 parcours Playwright, 4 parcours Docker V3. Contraintes respectées : aucun entraînement, aucun téléchargement lourd, aucun accès à TEST ni QUAL, aucun accès OAuth réel, **aucun commit ni push**, bases et volumes existants préservés (la démonstration historique du port 18080 et la pile V3 du port 18082 n'ont pas été modifiées ; les piles « recette » 18083 et « vitrine » 18084 sont de nouveaux projets Compose isolés).

## 0. Trois niveaux de verdict (à ne jamais confondre)

| Niveau | Verdict | Détail |
|---|---|---|
| **Clôture du développement** | **ATTEINTE** | P1 à P6 : aucune tâche de développement ouverte. Défauts trouvés en P6 corrigés (§8) |
| **Recette académique** | **ATTEINTE** | produit démontrable de bout en bout sur données fictives, reproductible depuis zéro, documentation complète, évaluation scientifique avec ses résultats négatifs |
| **Aptitude à la production / exposition publique** | **NON ATTEINTE** | pas de HTTPS ni de MFA, journal d'audit sans ancrage externe, CI jamais exécuté sur GitHub, aucune validation sur factures et fournisseurs réels, modèle neuronal NO-GO (`RISQUES-RESIDUELS.md`) |

## 1. P6.1 — Qualification finale : **GO**

**Les 5 tests P2.10 ignorés** exigeaient des artefacts locaux désignés par des variables d'environnement. Ils étaient **tous disponibles** sur la machine (aucun téléchargement, aucun entraînement) et **les 5 passent** :

| Variable | Artefact local |
|---|---|
| `P210_CPU_P28`, `P210_FIX_P28` | `%LOCALAPPDATA%\VeriFlowX-P210-local\p210\reference\p28-best.pt` |
| `P210_CPU_ONNX` | `…\VeriFlowX-P210-local\P210-results\unet-p28-512.onnx` |
| `P210_CPU_DEV` | sous-ensemble de 16 images (vidéos *reference* + *negative_plain* du DEV historique) copié dans `…\VeriFlowX-P6\p210-dev-subset` |
| `P210_FIX_OLD_DEV` / `_NEW_DEV` / `_MASKS` | `…\VeriFlowX-P210-local\p210\dev_historical` / `dev_new` / `p210` (dossier contenant les masques) |
| `P210_PATCH_ROOT` | `…\VeriFlowX-P210-resume-test\p210` (528 enregistrements du correctif) |

Résultat avec ces variables : **5 passés en 64 s**, y compris la parité ONNX/PyTorch sur 16 images (écart ≤ 10⁻³, 0 désaccord de masque). Ils restent « ignorés » sur une machine qui n'a pas ces fichiers (non versionnés : poids de modèles et corpus tiers), ce qui est le comportement voulu ; aucun test n'a été supprimé ni affaibli.

**Suites finales** (configuration retenue : pile Docker V3 + PostgreSQL isolé) :

| Suite | Résultat |
|---|---|
| Backend `pytest tests scripts/v3_cv` (PostgreSQL isolé) | **1189 passés, 0 échec, 0 ignoré** (les 5 tests P2.10 s'exécutent grâce aux artefacts locaux ; 28 min 30 s) |
| Frontend : TypeScript, ESLint, Vitest, build, `npm audit` | TypeScript 0 erreur · ESLint 0 avertissement · **36 tests** · build ✔ · `npm audit` **0 vulnérabilité** (rejoué en P6) |
| Playwright pile locale (`setup`, `p4`, `p5`) | **28/28** (4 préparations de session, 12 parcours P4, 12 parcours P5) ; axe-core : 0 violation grave ou critique |
| Playwright pile Docker V3 (`docker`) | **4/4** sur la pile recréée avec l'image finale (connexion et changement obligatoire, création de l'opérateur, état système réel, import PDF natif + image OCR, audit) |
| Recette métier (15 étapes, pile vierge) | **15 étapes sur 15 réussies** (exécution finale sur pile vierge ; R04, deux images EasyOCR sur CPU : 554 s) |

**Migrations, persistance, non-régression** : la pile « recette » est partie d'une **base vide** (migrations jusqu'à `c6e8f3a1d2b7`) ; recréation forcée des conteneurs sans perte (recréation forcée : 26 comptes, 51 documents, 39 factures, 251 événements d'audit toujours lisibles, **chaîne d'audit valide**, connexion possible, migrations à la tête ; la comparaison avant/après avait été faite en P5 sur la pile V3) ; sauvegarde/restauration vérifiée en P5 (effectifs identiques, chaîne d'audit valide) ; la suite historique (1006 tests avant P5) reste verte en mode local sans authentification et les 91 tests P5 couvrent le mode authentifié.

## 2. P6.2 — Recette métier : **GO**

Résultats complets et mesurés : [`P6-recette-resultats.md`](P6-recette-resultats.md) (généré). Correspondance avec les parcours demandés :

| Parcours demandé | Preuve |
|---|---|
| Authentification et RBAC | R01 (4 comptes, matrice HTTP, message d'échec générique) ; `test_p5_security.py` ; e2e P5 |
| PDF natif, PDF scanné, images | R02 (PyMuPDF), R03 (Tesseract sur PDF d'image seule), R04 (EasyOCR PNG et JPEG) |
| Import multiple et lot | R05 (2 fichiers, rejeu idempotent sans doublon) |
| Vidéo et webcam simulée | R06 (MP4 → candidats → quatre coins → redressement → OCR), R07 (trame webcam, flou, avertissements) ; e2e P4 avec caméra simulée par Edge |
| Quatre coins et perspective | R06 ; `CornerEditor` (e2e P4, tests unitaires) |
| OCR hybride et extraction | R02–R04 (moteur de chaque document tracé) |
| Contrôles financiers | R08 (anomalies, approbation bloquée en 422, page vide : aucune valeur inventée) |
| Smart Matching | R09 (nominale : *consistent* ; surfacturée : *discrepancies*, « quantité facturée supérieure à la quantité livrée ») |
| Correction humaine et historique | R10 (motif obligatoire, conflit 409, historique avec auteur) |
| Approbation authentifiée, séparation des responsabilités | R11 (opérateur/administrateur 403, identité client refusée, auto-approbation 422, second validateur 200, décision définitive 409) |
| Exports JSON et CSV | R12 |
| Connecteurs simulés, synchronisation périodique | R13 (état réel « non configuré », intervalle 5 min refusé, 30 min accepté, synchronisation sans accès refusée, planificateur désactivé) ; périodicité, pagination, reprise, 401/429/5xx, idempotence : `test_p3_*`, `test_connector_control.py` — **fournisseurs simulés, aucune synchronisation réelle** |
| Audit, monitoring, erreurs | R14 (15 types d'événements, chaîne valide, état réel, erreurs contrôlées) |

## 3. P6.3–P6.4 — Consolidation scientifique : **GO**

[`P6-consolidation-scientifique.md`](P6-consolidation-scientifique.md) et [`P6-tables-scientifiques.md`](P6-tables-scientifiques.md) : 7 figures et 5 tableaux **générés** depuis les mesures existantes (aucune remesure). Conservés : NO-GO neuronal, rejet INT8, report de P2.15. Données synthétiques, publiques et réelles distinguées ; aucun résultat exploratoire présenté comme validation indépendante.

## 4. P6.5 — Cahier des charges : **GO**
[`P6-cahier-des-charges-final.md`](P6-cahier-des-charges-final.md) : besoin, objectifs, 23 exigences fonctionnelles et 12 non fonctionnelles tracées vers implémentations et tests, conformité au sujet 4 (13 lignes, O/R/E), fonctionnalités avancées, limites, perspectives.

## 5. P6.6 — UML : **GO**
[`uml/`](uml/) (Mermaid, rendu natif GitHub) : architecture et déploiement, cas d'utilisation, classes métier, 4 séquences (import OCR, capture vidéo, OAuth et synchronisation, correction et approbation), modèle de données **généré depuis les modèles SQLAlchemy réels** (15 tables), flux de sécurité et RBAC. Limite : les diagrammes ne sont pas rendus localement (aucun outil de rendu installé) ; leur syntaxe repose sur Mermaid standard.

## 6. P6.7 — Captures : **GO**
Aucune capture nouvelle n'était nécessaire (P4 : 21, P5 : 17 couvrent tous les écrans) ; [`captures/INDEX.md`](captures/INDEX.md) les organise avec légendes et exigences. Une revue visuelle a trouvé **un défaut d'interface** (menus de rôle vides et tableau tronqué sur la page Utilisateurs, capture P5-04) : corrigé et recapturé (§8). Aucun secret visible (mots de passe masqués, cookies HttpOnly).

## 7. P6.8 à P6.10 — Documentation, démonstration, livraison : **GO**

| Livrable | Fichier |
|---|---|
| README principal | `README.md` (l'ancien README est conservé : `REFERENCE-TECHNIQUE-HISTORIQUE.md`) |
| Installation reproductible | `INSTALLATION.md` |
| Guides utilisateur et administrateur | `GUIDE-UTILISATEUR.md`, `GUIDE-ADMINISTRATEUR.md` |
| Documentation de l'API (générée) | `API.md` (55 opérations, accès par rôle) |
| OAuth | `P3-oauth-configuration.md` (+ limitation Docker V3 dans `GUIDE-ADMINISTRATEUR.md` et `RISQUES-RESIDUELS.md`) |
| Sauvegarde et restauration | `SAUVEGARDE-RESTAURATION.md` |
| Dépannage Windows et Docker | `DEPANNAGE.md` |
| Premier administrateur | `INSTALLATION.md` §A4, `GUIDE-ADMINISTRATEUR.md` §1 |
| Risques résiduels | `RISQUES-RESIDUELS.md` |
| Démonstration 10–15 min | `P6-demonstration.md`, `scripts/p6_demo.ps1`, `scripts/p6_demo_seed.py` |
| Licences | `LICENCES.md` (généré) |
| Livraison | `P6-checklist-livraison.md`, `P6-checklist-validations-utilisateur.md` |

Démonstration **préparée et rejouée** (pile « vitrine », 5 comptes aléatoires, jeu de données cohérent) : 5 comptes aléatoires, 6 factures (1 approuvée, 1 rejetée, 4 en attente), bon de commande, bon de livraison, 2 factures typées pour le rapprochement, 1 connecteur non connecté ; seed ≈ 20 min (OCR EasyOCR sur CPU).

## 8. Défauts trouvés pendant P6 et corrigés

1. **`.venv-p212/` (229 Mo) et jeux de données tiers (≈ 116 Mo) auraient été versionnés** par un `git add .` : ajoutés à `.gitignore` (le dépôt livrable passe de ≈ 364 Mo à ≈ 46 Mo).
2. **Page Utilisateurs** : menus de rôle vides et colonne d'actions tronquée (visible sur la capture) ; largeur minimale et disposition corrigées.
3. **Script de démonstration** : fichier JSON écrit avec BOM par PowerShell 5.1 (illisible en Python) et changement de mot de passe initial fragile ; BOM supprimé, logique déplacée dans le script Python testable.
4. **Test Docker trop optimiste** : il comptait « deux factures portant le même numéro » et n'était satisfait que parce que le PDF natif avait été importé deux fois. Sur une image rastérisée à 150 DPI, EasyOCR lit le **total exact (144,00) mais pas le numéro de facture** : l'extracteur **s'abstient** (champ vide, revue requise) au lieu de deviner. Ce n'est pas un défaut produit, c'est le comportement voulu, mais cela limite l'automatisation sur images : le test vérifie désormais « absent ou exact, jamais faux ».
5. Le journal d'accès, la recette et la démonstration ont confirmé qu'aucune route n'accepte un fichier TIFF déguisé (réserve Pillow, §9).

## 9. Réserves traitées explicitement

| Réserve | Traitement |
|---|---|
| **Pillow (GHSA-rr9w-vmjp-9cg9)** | non exploitable par les parcours accessibles : `ImageMath` jamais appelée, aucun TIFF n'atteint le décodeur (**recette R15** : `piege.png`, `piege.jpg`, `piege.tiff` → 400 ; `/captures/analyze` → 422), rôles et limites, effet maximal = plantage de l'opération. Détail et mesures compensatoires : `RISQUES-RESIDUELS.md` |
| **OAuth dans Docker V3** | le retour du fournisseur n'est pas relayé et l'API n'est pas publiée : les connexions réelles se font avec la pile locale (port 18090) ; documenté dans `GUIDE-ADMINISTRATEUR.md`, `RISQUES-RESIDUELS.md`, UML, checklist V3–V5 |
| **HTTPS, MFA, ancrage du journal d'audit** | absents ; documentés (`RISQUES-RESIDUELS.md` #1–#3) avec la décision requise avant exposition |
| **CI GitHub** | workflow écrit, étapes rejouées localement, **jamais exécuté sur GitHub** ; ne jamais l'annoncer comme vert |
| **Exposition publique** | **déconseillée** : produit non prêt (§0) |

## 10. Limites restantes (résumé)

Aucune mesure sur factures réelles ; aucune synchronisation réelle Drive/OneDrive/Outlook ; webcam physique non essayée ; étiquettes SmartDoc non revues par un humain (validation P2.12 en attente) ; DEV public consommé ; peu de négatifs pour les faux positifs ; français peu représenté ; PyMuPDF sous AGPL ; construction d'image depuis zéro (≈ 1,8 Go) non rejouée. Le détail est dans `P6-cahier-des-charges-final.md` §7 et `RISQUES-RESIDUELS.md`.

## 11. Validations qui nécessitent votre intervention

Une seule checklist : [`P6-checklist-validations-utilisateur.md`](P6-checklist-validations-utilisateur.md) (webcam physique, factures réelles anonymisées, Google Drive, OneDrive, Outlook). **Aucune ne bloque le reste.**

## 12. Commandes de démonstration

```powershell
cd "C:\Users\nassi\OneDrive\Desktop\VeriFlow X"
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\p6_demo.ps1 start      # pile « vitrine » : http://127.0.0.1:18084/
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\p6_demo.ps1 seed       # comptes + documents fictifs (≈ 10 min)
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\p6_demo.ps1 accounts   # identifiants (hors dépôt)
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\p6_demo.ps1 stop       # arrêt sans perte
```
Autres piles laissées en fonctionnement par ce lot (arrêt : `docker compose -p <projet> -f compose.v3.yaml --env-file <env> stop`) : `veriflowx-recette` (18083), `veriflowx-v3` (18082), pile locale (`scripts\p4_stack.ps1 stop`).
