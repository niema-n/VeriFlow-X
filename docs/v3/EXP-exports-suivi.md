# EXP — Exports et suivi (reprise fonctionnelle)

Date : 2026-12-28. Branche `dev/exports`, base `52f06a2`.

## Verdict général

GO technique limité pour les téléchargements CSV/JSON/XLSX ciblés et testés. **Pas de GO fonctionnel complet ni de qualification volumétrique** : sélection de documents, historique persistant d'exports, suppression de la borne 5 000 et reprise/historique de lots ne sont pas finalisés dans cette passe. Les statuts, données humaines et anomalies conservent leur source persistante existante. Lignes d'articles incluses au JSON et en feuille XLSX dédiée. Aucune modification des moteurs OCR, Capture ou Smart Matching; SM.36 reste NO-GO et SM.CLOT.08 partiel.

| ID | Verdict de cette reprise | Preuve / limite |
|---|---|---|
| EXP.01 | Fait | Worktree `dev/exports` depuis `29d2153`, base de reprise `52f06a2`. |
| EXP.02 | Fait | Python 3.11 issu du runtime P4 validé; Node 26 et npm ci depuis lock; PostgreSQL de test et stack P4 réutilisés. |
| EXP.03 | Fait | Revue du service, routes, UI, RBAC, relais same-origin et E2E. |
| EXP.04 | Corrigé et vérifié | Le navigateur conserve maintenant le corps Blob reçu au lieu du détour texte→Blob. CSV/JSON téléchargés et relus en Playwright. |
| EXP.05 | Fait partiel | XLSX OOXML standard ajouté sans dépendance; endpoint autorisé RBAC et relais same-origin. |
| EXP.06 | Partiel | Filtre de statut existant maintenu; sélection individuelle/multiple dédiée non ajoutée. |
| EXP.07 | Partiel | Champs facture existants + lignes persistées ajoutées au JSON; feuille Lignes XLSX inclut quantité, unité, prix, remise, taxe et total. CSV reste résumé sans détail tabulaire des lignes. |
| EXP.08 | Vérifié par code et suites ciblées | Décimaux gardés en chaînes, devises conservées, UTF-8 CSV/BOM, XLSX inline strings, accentuation XML échappée. |
| EXP.09 | Vérifié par données existantes | Provenance, champs retenus/absents, corrections humaines et anomalies maintenus dans le JSON; XLSX ne présente pas toute cette provenance. |
| EXP.10 | Partiel | JSON et CSV continuent d'utiliser l'annotation persistante Centre des anomalies; Smart Matching n'est pas ajouté comme export dédié. |
| EXP.11 | Partiel | Sources persistantes communes réutilisées; pas de campagne de comparaison de chaque vue métier. |
| EXP.12 | Non fait | Aucun nouvel historique persistant d'exports ni utilisateur/résultat d'export stocké. |
| EXP.13–14 | Partiel | Suivi existant conservé; pas de changement des reprises/compteurs de lots. |
| EXP.15 | Partiel | Filtre de statut seulement dans l'export; recherche/tri/pagination restent dans Documents, pas reliés à la sélection d'export. |
| EXP.16–17 | Vérifié | Design system existant; RBAC `exports:read`, garde locale, relais fermé, endpoints GET et formules CSV neutralisées. XLSX cellules inline textuelles. |
| EXP.18 | Non qualifié | Les routes et le client gardent une limite `limit=5000`; aucune mesure multi-volume. Pas de preuve d'absence de troncature au-delà. |
| EXP.19 | Vérifié sur pile locale | Playwright a reçu CSV/JSON/XLSX; CSV relu, JSON parsé, XLSX signature ZIP `PK`; route XLSX testée avec workbook/feuilles. |
| EXP.20 | Partiel | Tests existants CSV/JSON plus nouveau test XLSX; pas de matrice complète multidevise/corrections/lignes et cas vides depuis navigateur. |
| EXP.21 | Ciblé exécuté | Pytest `test_exports.py` 17 passés; Vitest 49/49, lint, typecheck, build; Playwright P4 ciblé 5 passés. Pas de suite complète. |
| EXP.22 | En clôture | Capture 13 renouvelée; rapport/roadmap, commit et bundle à terminer. |

Aucun fichier ne rend les réserves précédentes des autres modules obsolètes. Aucun déploiement, push ou fusion.
