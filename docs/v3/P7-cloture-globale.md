# VeriFlow X V3 — Clôture globale avant soutenance (2026-12-26)

Version auditée : branche `sauvegarde/soutenance-2026-12-26`, image `veriflowx-demo:p7-20261226`, port 18091. La démonstration stable (18084) conserve l'ancien code et n'a pas été migrée. Rien n'est poussé.

## 1. Verdict global

**Prêt pour la soutenance, avec réserves. Pas apte à la production** (verdict P6 inchangé). Aucun défaut bloquant connu. Le moteur P7 reste **expérimental** : son critère sur les valeurs fausses échoue et aucune facture réelle n'a été évaluée. Les résultats sur documents synthétiques ne sont pas une validation sur factures réelles.

## 2. Matrice des 52 exigences P7.B

**Source des intitulés.** B.19 à B.32 : intitulés exacts du complément P7 (rapport P7, §8). B.1 à B.18 et B.33 à B.52 : **la transcription historique n'est pas disponible.** Le périmètre vient d'une synthèse fournie par l'auteur le 2026-12-26 ; l'attribution d'un numéro à un thème suit l'ordre de cette synthèse et est **incertaine** (marquée `?`). La matrice de ces 38 lignes est donc une matrice **fonctionnelle complémentaire**, pas une preuve de couverture de la roadmap historique.

Statuts : **T** terminée et testée · **R** terminée avec réserves · **P** partiellement implémentée · **N** non réalisée. Aucune exigence n'est déclarée non applicable.

| Id | Thème | Statut | Preuve ou manque |
|---|---|---|---|
| B.1 ? | Détection documentaire | **N** | Le type est choisi par l'opérateur ; seul le format du fichier est contrôlé |
| B.2 ? | Identification du fournisseur | **P** | Lu à l'extraction ; saisi obligatoirement à l'import, jamais proposé |
| B.3 ? | Lots mixtes | **R** | Fournisseur et type par fichier (un lot technique par couple) ; ajouté le 26/12 |
| B.4 ? | Suivi persistant | **R** | Lots et travaux persistés ; la liste « suivis » est propre au navigateur |
| B.5 ? | Relance | **P** | Nouvelles tentatives automatiques du worker ; pas de relance manuelle d'un travail en échec |
| B.6 ? | Doublons | **R** | Même fichier dans un lot et lot rejoué dédoublonnés ; doublon probable signalé ; le même fichier dans un autre lot crée un document |
| B.7 ? | Filtres | **T** | Recherche, type, validation, « à revoir » (P4) |
| B.8 ? | Tri et pagination | **T** | Pagination 10/25/50 ; tri ajouté le 26/12 (PW « lot mixte … tri ») |
| B.9 ? | Opérations groupées | **N** | Aucune action sur une sélection ; seul l'export est global |
| B.10 ? | Métadonnées | **T** | Liste et onglet Texte et provenance |
| B.11 ? | Prévisualisation | **R** | Visionneuse après import ; pas d'aperçu avant envoi |
| B.12 ? | Non-régression (documents) | **T** | §4 |
| B.13 ? | Diagnostic OCR PNG | **T** | Rapport P7 §1 |
| B.14 ? | Tesseract alternatif | **T** | P7 : moteur principal en `p7`, réextraction explicite |
| B.15 ? | Faux positifs | **R** | Gardes et abstentions ; critère P2 non atteint |
| B.16 ? | Traitement terminé ≠ extraction réussie | **T** | États de l'onglet texte ; mention « à revoir » / « sans alerte » par fichier (26/12) |
| B.17 ? | Bilan par fichier | **R** | Détail du lot (Exports) et motifs de refus sous la zone d'import ; pas de bilan exportable |
| B.18 ? | Non-régression (OCR) | **T** | §4 |
| B.19 | Conservation du texte brut | **T** | Rapport P7 §8 |
| B.20 | Preuves visuelles | **R** | Zones avec le moteur `p7` seulement |
| B.21 | Surlignage OCR | **R** | Non vérifié sur photo réelle |
| B.22 | Moteur alternatif | **R** | Asynchrone depuis le 26/12 ; un essai ne devient pas la référence |
| B.23 | Anomalies métier en français | **R** | Traduction par table |
| B.24 | Scores OCR | **T** | Scores natifs, non calibrés |
| B.25 | Visualiseur | **T** | Ajusté à la largeur |
| B.26 | États des champs | **R** | « Calculé » limité à la somme des lignes |
| B.27 | Onglet Texte et provenance | **T** | Cause corrigée |
| B.28 | Métadonnées OCR | **R** | Complètes avec `p7` ou réextraction |
| B.29 | États de l'interface | **R** | Certains états simulés dans le test |
| B.30 | Durée réelle | **R** | Attente sur horloge murale |
| B.31 | Copie et export | **T** | UTF-8, RBAC, audit |
| B.32 | Playwright | **R** | Aucun cloisonnement par utilisateur à tester |
| B.33 ? | Reconstruction spatiale | **T** | `structured_extraction_service` |
| B.34 ? | Normalisation OCR | **T** | Texte brut et normalisé distincts |
| B.35 ? | Extraction des numéros | **R** | 1 numéro faux sur les photos réelles de l'évaluation |
| B.36 ? | Fournisseur / client | **R** | Fournisseur affirmé à tort sur une lettre non-facture |
| B.37 ? | Montants | **R** | Rappel faible sur photos réelles (0,34, tous champs) |
| B.38 ? | Corroboration | **T** | HT + TVA = TTC, taux, somme des lignes |
| B.39 ? | Coordonnées | **R** | Moteur `p7` seulement |
| B.40 ? | Rejets et abstentions | **T** | Motifs affichés |
| B.41 ? | Provenance | **T** | Par exécution, page et moteur |
| B.42 ? | Correction groupée | **P** | Plusieurs cellules d'une ligne en une fois ; champs de facture un par un |
| B.43 ? | Audit | **T** | Journal chaîné, actions de revue et d'export |
| B.44 ? | Recalcul des anomalies | **T** | Corrigé le 26/12 : une anomalie levée par correction sort du centre ; l'historique reste |
| B.45 ? | Preuves | **R** | Voir B.20 |
| B.46 ? | Reconstruction des tableaux | **R** | 31 % des lignes proposées justes sur photos réelles |
| B.47 ? | Extraction des lignes | **R** | 66/66 sur la recette synthétique ; voir B.46 |
| B.48 ? | Correction des lignes | **T** | Revue humaine, historique, validation séparée |
| B.49 ? | Contrôles arithmétiques | **T** | Par ligne et somme contre sous-total ; pas de TVA par ligne |
| B.50 ? | Smart Matching | **R** | Lignes non validées bloquées ; PDF uniquement |
| B.51 ? | Sécurité | **R** | RBAC, CSRF, contrôle des fichiers ; HTTP local |
| B.52 ? | Non-régression (globale) | **T** | §4 |

**Total :** 23 terminées, 24 avec réserves, 3 partielles (B.2, B.5, B.42), 2 non réalisées (B.1, B.9).

## 3. Verdict par module

| Module | Verdict | Preuve principale | Réserve |
|---|---|---|---|
| Tableau de bord | **GO** | P4 : indicateurs égaux à l'API | — |
| Gestion documentaire | **GO avec réserves** | P4, P7 | B.1, B.5, B.9 |
| OCR et extraction | **GO avec réserves (expérimental)** | Rapport P7 §4 et §9 | Critère P2 en échec ; photos réelles faibles |
| Capture webcam et vidéo | **GO avec réserves** | P4 « capture » | Caméra simulée et vidéo synthétique ; aucun essai physique |
| Bons de commande | **GO avec réserves** | Tests et P4 Smart Matching | Extraction structurée sur PDF natif seulement |
| Bons de livraison | **GO avec réserves** | idem | idem |
| Smart Matching | **GO avec réserves** | P4, `test_matching_*` | PDF uniquement, une facture à la fois, aucune approbation |
| Anomalies | **GO** | P4, test de levée après correction | — |
| Connecteurs | **GO avec réserves** | P4, tests P3 | **Aucune connexion OAuth réelle** : fournisseurs simulés |
| Exports | **GO** | P4, P5 | — |
| Utilisateurs | **GO** | P5 | — |
| Sécurité et RBAC | **GO avec réserves** | P5 | HTTP local ; réserve Pillow ; aucun cloisonnement par utilisateur |
| Audit et observabilité | **GO avec réserves** | P5, P7 | Pas d'ancrage externe du journal |

## 4. Tests et preuves

| Exécution | Résultat |
|---|---|
| Suite backend (SQLite) | **1094 passés, 14 ignorés, 0 échec** |
| Les 14 ignorés, sur PostgreSQL jetable | **passés** (6 fichiers concernés : 109/109) |
| Frontend : types, lint, tests unitaires, build | OK, 36/36 |
| Playwright P7 (image, moteur `p7`) | **11/11** (10 en une passe, puis le scénario « lot mixte » ajouté, seul) |
| Playwright P4 et P5 (image, moteur historique) | **28/28** |
| Sauvegarde : restauration des deux bases | sans erreur, effectifs identiques |
| Retour arrière de la démo | conteneurs stables inchangés (mêmes identifiants) |

Preuves : `docs/v3/captures-p7/`, `docs/v3/captures-p4/`, `docs/v3/captures-p5/`.

**Les 14 tests ignorés** exigent un PostgreSQL temporaire déclaré explicitement (protection contre toute exécution sur une base réelle) ; ils portent sur la concurrence des travaux, des lots et du planificateur.

**Tests existants modifiés** (aucune protection retirée) :
1. `p4.spec.ts`, rapprochement : code technique → libellé français de la même anomalie.
2. `p4.spec.ts`, texte natif : nouvelle désignation du moteur, plus une assertion rétablissant « aucun pourcentage de confiance ».
3. `p4.spec.ts`, navigation mobile : sélecteur « Documents » rendu exact.
4. `test_matching_b2.py` : la « limite connue » des lignes de totaux est corrigée ; la garantie (ligne parasite → rien de confirmé) est conservée avec un libellé non reconnu, et un cas couvre le comportement corrigé.

## 5. Livraison et sauvegarde

- Démarrage, arrêt, retour : `scripts/p7_demo.ps1 start | stop | rollback` ; comptes : `scripts/p6_demo.ps1 accounts`. Les scripts n'agissent que sur les projets `veriflowx-p7` et `veriflowx-vitrine` ; `clone` lit la base et les fichiers stables (un fichier temporaire est écrit puis effacé dans le conteneur de la base).
- Sauvegarde hors dépôt : `%LOCALAPPDATA%\VeriFlowX-Sauvegarde-2026-12-26\` (bases `.dump`, fichiers importés, fichiers d'environnement et comptes, factures de test, archive Git). **Elle contient des secrets et reste sur le même disque : la copier sur un support externe.**
- Restauration d'une base : `pg_restore -U <utilisateur> -d <base vide> base-p7.dump`. Code : `git clone veriflow-x.bundle`.
- Non versionnées (images tierces, voir `.gitignore`) : images SmartDoc et Open Images de `data/p212_public_proxy_*`.

## 6. Tâches et réserves restantes

Avant la soutenance : répéter le scénario `docs/v3/P7-demonstration.md`.
Après : B.1, B.5, B.9, propositions de fournisseur (B.2), fournisseur retenu sur les non-factures, évaluation sur factures réelles, OAuth et webcam réels, HTTPS.
