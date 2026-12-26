# Tableau de bord — refonte et qualification (2026-12-26)

Parti du commit `f42f5db` ; réserves traitées à partir de `0fcbe29`. Seul le tableau de bord a changé, avec deux routes de lecture `GET /api/v1/dashboard/summary` (droit `invoices:read`) et `/processing` (`documents:read`), autorisées au relais. Livré sur 18091 ; la démonstration stable (18084) n'est pas modifiée. Commité localement sur `sauvegarde/soutenance-2026-12-26`, sans push. **En attente de la validation visuelle de l'auteur.**

**Bilan : 47 GO, 5 GO avec réserve, 2 NO-GO.**

## Preuves

| Contrôle | Résultat |
|---|---|
| Parcours du tableau de bord (lecture seule, données de la démo) | **6/6** |
| Parcours P4 et P5 sur pile vierge | **28/28** |
| Suite backend, dans l'image du projet | **1109 passés, 18 ignorés, 0 échec** |
| Ignorés | 14 exigent un PostgreSQL de test ; 4 exigent une police TrueType absente de l'image (`test_line_item_extraction.py`, module non modifié) |
| Frontend : types, lint, tests unitaires, build | OK, 39/39 |
| Recoupement SQL indépendant | anomalies par type (19), doublons (7), montants par devise : identiques, 2 factures corrigées comprises |
| Données chargées par la page | 1,5 Ko d'indicateurs au lieu des listes complètes des factures et documents (17 Ko sur la démo) |
| Captures | `docs/v3/captures-dashboard/` (`avant-*`, `apres-*`, `servi-*`, `final-*`) |

Code : `frontend/app/src/pages/Dashboard.tsx`, `lib/dashboard.ts`, `backend/app/services/dashboard_summary.py` et `dashboard_service.py`. Tests : `tests/test_dashboard.py`, `lib/dashboard.test.ts`, `e2e/dashboard.spec.ts`.

Au 26/12, le Python du poste ne charge plus SQLAlchemy (contrôle d'application Windows) ; la suite backend est exécutée dans l'image. La protection n'a pas été modifiée.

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
| DASH.16 | Statistiques Smart Matching | **NO-GO** | Les rapprochements ne sont pas enregistrés ; aucun chiffre affiché |
| DASH.17 | Imports dans le temps | **GO** | Par jour, par mois au-delà de 62 jours |
| DASH.18 | Statuts de validation | **GO** |  |
| DASH.19 | Répartition des anomalies | **GO** |  |
| DASH.20 | Types de documents | **GO** |  |
| DASH.21 | Montants par période et devise | **GO** | Selon la date d'import |
| DASH.22 | OCR / texte natif | **GO** |  |
| DASH.23 | Rapprochement conforme, partiel, écart | **NO-GO** | Non enregistré (voir 16) |
| DASH.24 | Comparaison entre périodes | **GO** | Documents, factures, anomalies et montants par devise, contre la période précédente de même durée ; rien si elle est vide |
| DASH.25 | Réussite et échec | **GO** | Les fichiers refusés comptent comme échecs, et sont affichés à part |
| DASH.26 | Moyenne, médiane, P95 | **GO** | Dernière analyse de chaque facture |
| DASH.27 | Tesseract / EasyOCR | **GO avec réserve** | Reporté à la qualification OCR finale : un seul document commun |
| DASH.28 | En cours, terminés, échoués | **GO** |  |
| DASH.29 | Lots côté serveur | **GO** |  |
| DASH.30 | Complétude | **GO** |  |
| DASH.31 | Confiance, complétude, exactitude | **GO** | Exactitude déclarée non mesurée |
| DASH.32 | Filtres globaux | **GO** | Devise, statut et source appliqués côté serveur ; travaux, refus et lots masqués, faute de sens |
| DASH.33 | Périodes | **GO** |  |
| DASH.34 | Cartes cliquables | **GO avec réserve** | Reporté au module Documents |
| DASH.35 | Graphiques interactifs | **GO avec réserve** | Montants et sources filtrent le tableau de bord ; navigation vers les anomalies reportée au module Anomalies |
| DASH.36 | Actualisation | **GO** | 20 s et manuelle |
| DASH.37 | Date d'actualisation | **GO** |  |
| DASH.38 | Événements cliquables | **GO** |  |
| DASH.39 | Raccourcis | **GO** |  |
| DASH.40 | Export du tableau de bord | **GO** | CSV et impression ; module Exports inchangé |
| DASH.41 | État des services et connecteurs | **GO avec réserve** | Permissions conservées à dessein : détail des services réservé à `system:read` |
| DASH.42 | Alertes prioritaires | **GO** |  |
| DASH.43 | Activité en français | **GO** | Sans nom d'auteur (réservé à l'audit) |
| DASH.44 | Messages obsolètes | **GO** |  |
| DASH.45 | Vides, erreurs, indisponible | **GO** |  |
| DASH.46 | Cohérence avec PostgreSQL | **GO** | Anomalies, doublons et montants recalculés en SQL par PostgreSQL (`scripts/p7/verifier_dashboard_pg.py`) : identiques |
| DASH.47 | Requêtes | **GO avec réserve** | Agrégation côté serveur ; le serveur lit encore toutes les factures en mémoire, et interroge la base par facture corrigée |
| DASH.48 | RBAC et confidentialité | **GO** | Route classée documents:read, testée |
| DASH.49 | Tests | **GO** |  |
| DASH.50 | Filtres, compteurs, liens | **GO** |  |
| DASH.51 | Erreurs JavaScript, régressions | **GO** |  |
| DASH.52 | Captures avant/après | **GO** |  |
| DASH.53 | Documentation | **GO** |  |
| DASH.54 | Livraison sur 18091 | **GO** |  |

## Réserves restantes

| Id | Réserve | Où la traiter |
|---|---|---|
| DASH.27 | Comparaison Tesseract / EasyOCR sur un seul document commun | Qualification OCR finale |
| DASH.34 | La période et la devise ne sont pas transmises aux listes | Module Documents |
| DASH.35 | Le graphique des anomalies ne mène pas à une liste filtrée | Module Anomalies |
| DASH.41 | Détail des services réservé aux rôles administrateur et auditeur | Aucune : protection voulue |
| DASH.47 | Agrégation en Python sur toutes les factures (une requête de plus par facture corrigée) | À revoir si le volume atteint des milliers de factures |

## Reporté au futur lot Smart Matching

**DASH.16 et DASH.23** (statistiques de rapprochement, conforme / partiel / écart). Préalable dans ce lot : enregistrer le résultat d'un rapprochement (table, migration, droits, historique), puis alimenter le tableau de bord. Verdict actuel inchangé : NO-GO.

