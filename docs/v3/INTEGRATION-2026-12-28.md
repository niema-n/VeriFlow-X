# Intégration du 28/12/2026 — Documents, Capture, Généralisation, Smart Matching

Branche `integration/documents-capture-gen` : avance rapide de `6c42729` à `25debe9` (`dev/smart-matching`), puis ce
document. **Non poussée, non déployée** ; les démonstrations 18084 et 18091 n'ont pas changé.

## Statuts à ne pas requalifier

| Objet | Statut |
| --- | --- |
| **SM.36 — qualification indépendante** | **NO-GO** : 78/104 statuts exacts, 93/104 anomalies, 0 faux « cohérent » (antérieures : 56/104 et 58/104 ; diagnostics 103/104 et 102/104, non officiels) |
| **SM.CLOT.08 — suite complète** | **Validation partielle** (détail ci-dessous) |

### SM.CLOT.08

| Contrôle | Résultat |
| --- | --- |
| Suite serveur avec PostgreSQL (code de `4f78958`, identique à `25debe9` hors documents et un script) | 2 240 réussis, 0 échec |
| Frontend | 49 tests, typage, lint, compilation |
| Navigateur, Smart Matching | 7/7 |
| Navigateur, P4 | 10/12 ; non validés : recherche de documents, revue humaine |
| Navigateur, P5 | 10/12 ; non validés : approbation de facture, journal d'audit |
| Navigateur, P7, tableau de bord, capture, conteneurs | **non exécutés** |
| Migrations sur une copie de la base de démonstration | sans perte |

Les 4 parcours non validés attendent des données du laboratoire d'origine, non entièrement recréées ; diagnostic non
terminé.

## Vérification de l'avance rapide

- Aucun fichier supprimé ni renommé entre `6c42729` et `25debe9` ; `git fsck` sans erreur.
- `622582e`, `0e07970`, `524ee39`, `6c42729` sont ancêtres ; aucun commit de `dev/cloture-documents-capture`,
  `dev/generalisation-devises`, `sauvegarde/soutenance-2026-12-26` ou `main` ne manque.
- Les lignes ajoutées dans le dossier de travail non commité du lot Généralisation, sur les 5 fichiers qui diffèrent de
  l'instantané intégré, sont toutes présentes.
- Fichiers partagés modifiés par Smart Matching : `rbac.py`, `dashboard_sql.py`, `serveur_local.py`, page Anomalies,
  `queries.ts`, `schemas.ts`, `labels.ts`, configuration Playwright.

## Avant tout déploiement

1. Sauvegarder la base, puis appliquer `b8f4c2d9e1a7` et `c3a7f1d9e5b2` (la démonstration est en `a4c9e2f7b1d6`).
2. Reconstruire l'interface et l'image.
3. Faire valider les tolérances hors EUR par un comptable.

## Suites ouvertes

- `CHANTIER-extraction-tableaux.md` (lot Documents).
- Réserves SM.01 à SM.40 : `SM-smart-matching.md`.
- Le dossier principal (`sauvegarde/soutenance-2026-12-26`) contient une ligne de roadmap et deux documents sur la
  clôture Capture **non commités** : ils ne sont pas dans cette branche.

## Intégration du Centre des anomalies (`dev/anomalies`, avance rapide de `12d9c91` à `e5b594d`)

- Verdict conservé : **GO avec réserves**. SM.36 **NO-GO** et SM.CLOT.08 **partiel** inchangés.
- Aucun fichier supprimé ni renommé ; aucun moteur OCR, Capture, extraction ou Smart Matching modifié ; `git fsck` sans
  erreur ; aucun commit manquant des branches Documents/Capture, Généralisation, Smart Matching, Anomalies, `main`.
- Suite serveur complète : 2 278 réussis, 0 échec (code serveur et tests identiques à `e5b594d`).
- Transferts : `CHANTIER-documents-parcours.md` (six parcours), `CHANTIER-extraction-tableaux.md` (TAB-03).
- Migrations : `MIGRATIONS.md`. Non poussé, non déployé ; 18084 et 18091 inchangés.
