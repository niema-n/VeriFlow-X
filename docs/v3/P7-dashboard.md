# Tableau de bord — refonte et qualification (2026-12-26)

Parti du commit `f42f5db` ; réserves traitées à partir de `0fcbe29`, puis dernières corrections (santé des services, agrégations SQL, impression, CSV) à partir de `87551bc`. Seul le tableau de bord a changé, avec deux routes de lecture `GET /api/v1/dashboard/summary` (droit `invoices:read`) et `/processing` (`documents:read`), autorisées au relais. Livré sur 18091 ; la démonstration stable (18084) n'est pas modifiée. Commité localement sur `sauvegarde/soutenance-2026-12-26`, sans push. La validation visuelle par l'auteur reste à faire.

**Bilan : 54 GO, 0 réserve, 0 NO-GO** (27/12, clôture de DASH.16, 23 et 35).

## Preuves

| Contrôle | Résultat |
|---|---|
| Parcours du tableau de bord sur 18091, navigateur neuf (lecture seule) | **9/9** |
| Parcours P4 et P5 sur pile vierge | **28/28** |
| Suite backend, dans l'image du projet | **1113 passés, 19 ignorés, 0 échec** |
| Tests PostgreSQL (base jetable), dont les 15 ignorés ci-dessus qui l'exigent | **110 passés** |
| Restent ignorés | 4 tests exigent une police TrueType absente de l'image (`test_line_item_extraction.py`, module non modifié) |
| Frontend : types, lint, tests unitaires, build | OK, 41/41 |
| Parité SQL / référence Python | 0 écart : jeu synthétique varié (test) et 17 combinaisons de filtres sur les données de la démo |
| Recoupement SQL indépendant | anomalies par type (19), doublons (7), montants par devise : identiques |
| Impression et CSV | `captures-dashboard/final-impression.pdf` et `final-export.csv` |

Code : `frontend/app/src/pages/Dashboard.tsx`, `lib/dashboard.ts`, `lib/dashboard-export.ts`, `backend/app/services/dashboard_sql.py`, `dashboard_summary.py` et `dashboard_service.py`. Tests : `tests/test_dashboard.py`, `tests/test_dashboard_pg.py`, `tests/test_p5_security.py`, `lib/dashboard*.test.ts`, `e2e/dashboard.spec.ts`.

Au 26/12, le Python du poste ne charge plus SQLAlchemy (contrôle d'application Windows) ; la suite backend est exécutée dans l'image. La protection n'a pas été modifiée.

## DASH.47 : agrégations SQL et mesures

Sous PostgreSQL, chaque point d'accès exécute **une requête d'agrégation** : aucune facture n'est rapatriée dans l'application. L'ancienne implémentation Python reste la référence des tests et sert sous SQLite (tests).

Volumes synthétiques isolés (PostgreSQL 16 jetable, jamais la base de démonstration), médiane de 3 mesures sur ce portable :

| Documents | Synthèse SQL | Synthèse Python (avant) | Traitements SQL | Traitements Python (avant) |
|---|---|---|---|---|
| 100 | 19 ms | 57 ms | 22 ms | 34 ms |
| 1 000 | 66 ms | 206 ms | 36 ms | 50 ms |
| 10 000 | 0,54 s | 2,50 s | 0,32 s | 0,63 s |
| 50 000 | 2,78 s | 10,82 s | 1,48 s | 3,17 s |

- **Plans (`EXPLAIN ANALYZE`) :** les indicateurs portent sur tout le périmètre, donc les tables sont lues en entier ; la recherche de la dernière analyse utilise `ix_extraction_results_document_id`. **Aucun index ajouté** : aucun gain attendu.
- **Deux réglages nécessaires :** compilation à la volée désactivée pour ces requêtes (plusieurs secondes perdues), et normalisation des fournisseurs calculée une fois par nom distinct.
- **Pagination :** les résultats sont bornés (5 fournisseurs, 5 lots, 12 événements). La liste des fournisseurs du filtre ne l'est pas.
- **Limite :** tout est recalculé à chaque actualisation (20 s). Au-delà de quelques dizaines de milliers de documents, prévoir un cache ou des agrégats précalculés.
- **Différence voulue :** l'activité récente SQL prend tous les imports du périmètre ; l'ancienne version filtrait les 200 plus récents seulement et pouvait en oublier.

Rejouer : `python -m scripts.p7.bench_dashboard 100 1000 10000 50000`, contre un PostgreSQL temporaire nommé `veriflow_p11_test`.

## DASH.41 : droits sur la santé des services

| Rôle | `/system/status`, `/info`, `/metrics` | Panneau « État des services » |
|---|---|---|
| Administrateur, auditeur | 200 | détail complet |
| Opérateur, validateur | 403 | API en ligne seulement ; aucun appel aux routes système |
| Anonyme | 401 | écran de connexion ; `/health/ready` sans détail |

Testé côté API (`test_p5_security.py`) et dans le navigateur avec les quatre comptes. RBAC inchangé.

## Impression et CSV

- **Impression :** thème clair même si l'écran est sombre, filtres rappelés en tête, panneaux empilés et jamais coupés, graphiques redessinés à la largeur de la page (8 pages A4 avec les données actuelles). Vérifié par le bouton « Imprimer » ; l'impression par le menu du navigateur (Ctrl+P) n'a pas été vérifiée.
- **CSV :** toutes les valeurs de la page, filtres appliqués en tête, colonnes `section ; indicateur ; valeur ; unité`, montants et ratios à virgule sans séparateur de milliers. Ouvert dans Excel 16 (paramètres français) : 77 valeurs lues comme nombres, aucune en texte.

## Matrice

| Id | Exigence | Verdict | Remarque |
|---|---|---|---|
| DASH.01 | Design premium | **GO** |  |
| DASH.02 | Hiérarchie visuelle | **GO** | Contrôle d'accessibilité P4 (clair et sombre) réussi |
| DASH.03 | Cartes KPI sur une ligne | **GO** | Six cartes à partir de 1280 px |
| DASH.04 | Espace optimisé | **GO** | Une case vide subsiste en fin de grille |
| DASH.05 | Responsive | **GO** | 1440, 820 et 390 px sans défilement horizontal |
| DASH.06 | Thèmes | **GO** |  |
| DASH.07 | Animations, infobulles, chargement | **GO** | Animation jouée à la création des éléments ; graphiques vérifiés tracés après actualisations et redimensionnements |
| DASH.08 | Graphiques | **GO** |  |
| DASH.09 | Documents par type | **GO** |  |
| DASH.10 | Approuvées, rejetées, en attente | **GO** |  |
| DASH.11 | À corriger / à approuver | **GO** |  |
| DASH.12 | Anomalies par type et gravité | **GO** | Mêmes règles que le centre des anomalies |
| DASH.13 | Doublons et anomalies financières | **GO** |  |
| DASH.14 | Montants par devise | **GO** | Jamais additionnés entre devises |
| DASH.15 | Fournisseurs les plus signalés | **GO** | Fournisseur saisi à l'import |
| DASH.16 | Statistiques Smart Matching | **GO** | Dernier résultat enregistré de chaque facture ; vide tant que rien n'est enregistré |
| DASH.17 | Imports dans le temps | **GO** | Par jour, par mois au-delà de 62 jours |
| DASH.18 | Statuts de validation | **GO** |  |
| DASH.19 | Répartition des anomalies | **GO** |  |
| DASH.20 | Types de documents | **GO** |  |
| DASH.21 | Montants par période et devise | **GO** | Selon la date d'import |
| DASH.22 | OCR / texte natif | **GO** |  |
| DASH.23 | Rapprochement conforme, partiel, écart | **GO** | Conforme, partiel ou à revoir, avec écart, bloqué, non rapprochable ; lignes comparées |
| DASH.24 | Comparaison entre périodes | **GO** | Documents, factures, anomalies et montants par devise, contre la période précédente de même durée ; rien si elle est vide |
| DASH.25 | Réussite et échec | **GO** | Les fichiers refusés comptent comme échecs, et sont affichés à part |
| DASH.26 | Moyenne, médiane, P95 | **GO** | Dernière analyse de chaque facture |
| DASH.27 | Tesseract / EasyOCR | **GO** | Comparaison sur 24 images annotées communes : `P7-documents.md` (données synthétiques) |
| DASH.28 | En cours, terminés, échoués | **GO** |  |
| DASH.29 | Lots côté serveur | **GO** |  |
| DASH.30 | Complétude | **GO** |  |
| DASH.31 | Confiance, complétude, exactitude | **GO** | Exactitude déclarée non mesurée |
| DASH.32 | Filtres globaux | **GO** | Devise, statut et source appliqués côté serveur ; travaux, refus et lots masqués, faute de sens |
| DASH.33 | Périodes | **GO** |  |
| DASH.34 | Cartes cliquables | **GO** | Période, fournisseur, type, devise, statut et source transmis à la liste |
| DASH.35 | Graphiques interactifs | **GO** | Montants et sources filtrent ; le graphique des anomalies ouvre la liste filtrée, avec le même nombre |
| DASH.36 | Actualisation | **GO** | 20 s et manuelle |
| DASH.37 | Date d'actualisation | **GO** |  |
| DASH.38 | Événements cliquables | **GO** |  |
| DASH.39 | Raccourcis | **GO** |  |
| DASH.40 | Export du tableau de bord | **GO** | CSV complet et impression ; module Exports inchangé |
| DASH.41 | État des services et connecteurs | **GO** | Quatre rôles et anonyme testés ; détail réservé à `system:read` |
| DASH.42 | Alertes prioritaires | **GO** |  |
| DASH.43 | Activité en français | **GO** | Sans nom d'auteur (réservé à l'audit) |
| DASH.44 | Messages obsolètes | **GO** |  |
| DASH.45 | Vides, erreurs, indisponible | **GO** |  |
| DASH.46 | Cohérence avec PostgreSQL | **GO** | Anomalies, doublons et montants recalculés en SQL par PostgreSQL (`scripts/p7/verifier_dashboard_pg.py`) : identiques |
| DASH.47 | Requêtes | **GO** | Agrégations SQL, mesurées jusqu'à 50 000 documents |
| DASH.48 | RBAC et confidentialité | **GO** | Route classée documents:read, testée |
| DASH.49 | Tests | **GO** |  |
| DASH.50 | Filtres, compteurs, liens | **GO** |  |
| DASH.51 | Erreurs JavaScript, régressions | **GO** |  |
| DASH.52 | Captures avant/après | **GO** |  |
| DASH.53 | Documentation | **GO** |  |
| DASH.54 | Livraison sur 18091 | **GO** |  |

## Clôture des trois dernières exigences (27/12)

Deux raccordements hors du tableau de bord, limités à ce que ces exigences demandent.

- **Enregistrement des rapprochements** : table `matching_runs` (migration `f1b7d3a9c5e2`, ajout seul) et `POST /api/v1/matching/runs` (droit `matching:use`). Le serveur recalcule le résultat à partir des identifiants : rien de fourni par le navigateur n'est stocké. L'aperçu n'écrit toujours rien ; l'enregistrement est un bouton distinct ; aucune décision financière.
- **Statistiques** : dernier enregistrement de chaque facture, filtres du tableau de bord appliqués à la facture, pas de comparaison avec la période précédente.
- **Anomalies** : la page lit les filtres, le type et la gravité dans l'adresse, et restreint les données avant de calculer les anomalies, comme le serveur.

Preuves : suite backend 1163 réussis, 0 échec, 0 ignoré (dont la parité SQL et Python des statistiques) ; frontend 43/43 ; parcours tableau de bord 10/10 sur 18091, P4 et P5 28/28, P7 21/21. Captures : `captures-dashboard/clos-rapprochements.png` (pile de test) et `clos-anomalies-filtrees.png` (18091). Un premier passage P4 a dépassé le délai sur le parcours capture, PC sur batterie (analyse réussie, mais en 278 s) ; rejoué sur secteur : 28/28.

La base de 18091 ne contient encore aucun rapprochement enregistré. Retour à l'image précédente (`p7-20261226-avant-rapprochements`) : exécuter d'abord `alembic downgrade e8a2c5f1b9d4` avec l'image actuelle. Le retour à la démonstration stable n'est pas concerné.

Depuis le 27/12, les anomalies dues à un même écart de total ne sont comptées qu'une fois (voir `P7-documents.md`).

Le 27/12, la liste des documents liée aux cartes est passée à une pagination côté serveur ; les filtres transmis sont inchangés (parcours P7 et tableau de bord rejoués : 21/21 et 9/9).
