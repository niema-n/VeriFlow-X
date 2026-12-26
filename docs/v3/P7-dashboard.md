# Tableau de bord — refonte et qualification (2026-12-26)

Parti du commit `f42f5db`. Seul le tableau de bord a changé, avec une route de lecture `GET /api/v1/dashboard/processing` (et son autorisation au relais). Livré sur 18091 ; la démonstration stable (18084) n'est pas modifiée. Commité localement sur `sauvegarde/soutenance-2026-12-26`, sans push. **En attente de la validation visuelle de l'auteur.**

**Bilan : 43 GO, 9 GO avec réserve, 2 NO-GO.**

## Preuves

| Contrôle | Résultat |
|---|---|
| Parcours du tableau de bord (lecture seule, données réelles de la démo) | 4/4 |
| Parcours P4 et P5 sur pile vierge | 28/28 (un échec de capture lors d'un passage lancé en même temps que la suite backend ; réussi seul, sans modification) |
| Suite backend | 1108 passés, 14 ignorés (PostgreSQL non configuré), 0 échec |
| Frontend : types, lint, tests unitaires, build | OK, 39/39 |
| Recoupement SQL sur la base de démonstration | documents, factures, statuts, à corriger, montants par devise, travaux, refus, durées : identiques |
| Captures | `docs/v3/captures-dashboard/` (`avant-*`, `apres-*` ; clair et sombre ; ordinateur, tablette, téléphone) |

Code : `frontend/app/src/pages/Dashboard.tsx`, `lib/dashboard.ts`, `backend/app/services/dashboard_service.py`. Tests : `tests/test_dashboard.py`, `lib/dashboard.test.ts`, `e2e/dashboard.spec.ts`.

## Matrice

| Id | Exigence | Verdict | Remarque |
|---|---|---|---|
| DASH.01 | Design premium | **GO** |  |
| DASH.02 | Hiérarchie visuelle | **GO** | Contrôle d'accessibilité P4 (clair et sombre) réussi |
| DASH.03 | Cartes KPI sur une ligne | **GO** | Six cartes à partir de 1280 px |
| DASH.04 | Espace optimisé | **GO** | Une case vide subsiste en fin de grille |
| DASH.05 | Responsive | **GO** | 1440, 820 et 390 px sans défilement horizontal |
| DASH.06 | Thèmes | **GO** |  |
| DASH.07 | Animations, infobulles, chargement | **GO avec réserve** | Fondu des cartes ; animations des graphiques désactivées (elles les laissaient vides) |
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
| DASH.24 | Comparaison entre périodes | **GO avec réserve** | Nombre de documents seulement, si la période précédente en a |
| DASH.25 | Réussite et échec | **GO** | Les fichiers refusés comptent comme échecs, et sont affichés à part |
| DASH.26 | Moyenne, médiane, P95 | **GO** | Dernière analyse de chaque facture |
| DASH.27 | Tesseract / EasyOCR | **GO avec réserve** | Périmètre commun : un seul document à ce jour |
| DASH.28 | En cours, terminés, échoués | **GO** |  |
| DASH.29 | Lots côté serveur | **GO** |  |
| DASH.30 | Complétude | **GO** |  |
| DASH.31 | Confiance, complétude, exactitude | **GO** | Exactitude déclarée non mesurée |
| DASH.32 | Filtres globaux | **GO avec réserve** | Devise et statut ne s'appliquent pas aux traitements |
| DASH.33 | Périodes | **GO** |  |
| DASH.34 | Cartes cliquables | **GO avec réserve** | La période et la devise ne sont pas transmises aux listes |
| DASH.35 | Graphiques interactifs | **GO avec réserve** | Imports, statuts, types et fournisseurs filtrent ; les autres donnent le détail au survol |
| DASH.36 | Actualisation | **GO** | 20 s et manuelle |
| DASH.37 | Date d'actualisation | **GO** |  |
| DASH.38 | Événements cliquables | **GO** |  |
| DASH.39 | Raccourcis | **GO** |  |
| DASH.40 | Export du tableau de bord | **GO** | CSV et impression ; module Exports inchangé |
| DASH.41 | État des services et connecteurs | **GO avec réserve** | Détail des services réservé aux rôles administrateur et auditeur |
| DASH.42 | Alertes prioritaires | **GO** |  |
| DASH.43 | Activité en français | **GO** | Sans nom d'auteur (réservé à l'audit) |
| DASH.44 | Messages obsolètes | **GO** |  |
| DASH.45 | Vides, erreurs, indisponible | **GO** |  |
| DASH.46 | Cohérence avec PostgreSQL | **GO avec réserve** | Compteurs, statuts, montants, travaux et durées vérifiés en SQL ; les anomalies sont calculées dans le navigateur |
| DASH.47 | Requêtes | **GO avec réserve** | Un seul appel d'agrégation pour les traitements ; la liste des factures est chargée en entier (5000 au plus) |
| DASH.48 | RBAC et confidentialité | **GO** | Route classée documents:read, testée |
| DASH.49 | Tests | **GO** |  |
| DASH.50 | Filtres, compteurs, liens | **GO** |  |
| DASH.51 | Erreurs JavaScript, régressions | **GO** |  |
| DASH.52 | Captures avant/après | **GO** |  |
| DASH.53 | Documentation | **GO** |  |
| DASH.54 | Livraison sur 18091 | **GO** |  |

## Réserves : causes et corrections restantes

| Id | Cause | Correction restante | Touche un autre module ? |
|---|---|---|---|
| DASH.07 | Les animations de la bibliothèque de graphiques repartaient à chaque rendu et laissaient des graphiques vides ; elles sont désactivées | Animer au premier affichage seulement, avec un test que les graphiques restent tracés après actualisation | Non |
| DASH.24 | La comparaison n'a été écrite que pour le nombre de documents | Étendre aux factures, anomalies et montants par devise | Non |
| DASH.27 | Données insuffisantes : un seul document a été lu par les deux moteurs | Aucune correction de code ; réextraire davantage de documents avec les deux moteurs | Non (action sur les données) |
| DASH.32 | La route des traitements ne filtre que sur période, fournisseur et type | Ajouter devise et statut à la route, par jointure sur les factures | Non |
| DASH.34 | La liste des documents n'accepte ni période ni devise dans son adresse | Ajouter ces paramètres à la page Documents | **Oui : Documents** |
| DASH.35 | Anomalies, montants et source du texte ne filtrent pas au clic | Montants : filtrer sur la période. Anomalies : la page Anomalies doit accepter un filtre dans son adresse. Source du texte : pas de filtre global correspondant | **Oui en partie : Anomalies** |
| DASH.41 | Restriction volontaire : `/system/status` exige `system:read` | Aucune recommandée ; l'ouvrir à tous les rôles affaiblirait le contrôle d'accès | — |
| DASH.46 | Les anomalies et les doublons sont calculés dans le navigateur, donc non recoupés en SQL | Test qui recompte les anomalies depuis la base, ou calcul côté serveur | Non (calcul côté serveur : partagé avec Anomalies) |
| DASH.47 | La liste complète des factures est chargée (5000 au plus) | Agréger les indicateurs métier côté serveur | Non |

## Reporté au futur lot Smart Matching

**DASH.16 et DASH.23** (statistiques de rapprochement, conforme / partiel / écart). Préalable dans ce lot : enregistrer le résultat d'un rapprochement (table, migration, droits, historique), puis alimenter le tableau de bord. Verdict actuel inchangé : NO-GO.

