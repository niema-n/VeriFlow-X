# EXP — Exports et suivi

Date : 2026-12-28. Branche `dev/exports`, base `29d2153`.

## Audit et verdicts

| ID | Verdict | Preuve / réserve |
|---|---|---|
| EXP.01–03 | Fait | Worktree isolé créé; audit routes `/exports`, service `export_service`, écran `Exports.tsx` et E2E P4 existants. |
| EXP.04 | Non reproduit comme défaut dans le code | UI appelle `requestText` sur `/exports/invoices.csv|json`, crée un Blob et déclenche le téléchargement; relais local autorise exactement ces routes. Les routes renvoient attachment, no-store et erreurs HTTP explicites. Le parcours navigateur existant vérifie JSON/CSV. Aucune correction spéculative appliquée. |
| EXP.05 | CSV/JSON disponibles; XLSX absent | Aucun générateur XLSX ni dépendance Excel existants. Aucune nécessité fonctionnelle établie dans les contrats actuels; pas de format ajouté sans spécification. |
| EXP.06, .15 | Partiel | Filtre de statut à l'export, pagination/recherche/tri dans l'écran Documents, mais export multiple/filtré par sélection et historique dédié d'exports non observés. |
| EXP.07–11 | Partiel à vérifié par contrat existant | JSON/CSV incluent fournisseur/client/référence/date/devise/montants, statut, provenance, corrections, anomalies; lignes d'articles non incluses au schéma. Registre persistant annoté par service anomalies. Cohérence couverte par tests existants. |
| EXP.08–09 | Vérifié par code/tests existants | Décimaux sérialisés en chaînes, currency ISO, UTF-8 BOM CSV, neutralisation des formules; absences et corrections explicites. Valeurs contestées via anomalies. |
| EXP.12–14 | Partiel | Suivi lots et synchronisations existe; historique par export individuel absent. Compteurs écran calculés depuis la liste factures (limite 5000), progression par lots. |
| EXP.16–17 | Vérifié par architecture existante | Design system français/thèmes; export protégé par garde locale et RBAC `exports:read`, lecture seule, CSV neutralisé. |
| EXP.18–20 | Réserve de qualification | Construction actuelle charge jusqu'à 5000 factures avec lectures associées; pas de mesure volumétrique dans cette passe. CSV/JSON testés par suites existantes; pas de nouveau navigateur exécuté. XLSX non applicable. |
| EXP.21 | Non relancé | Consigne d'absence de campagne lourde; l'E2E P4 et tests d'export préexistants sont référencés, pas requalifiés ici. |
| EXP.22 | Rapport/roadmap faits; commit et bundle en clôture | Capture P4 historique référencée; aucune nouvelle capture navigateur, car aucune campagne n'a été lancée. |

Décision : GO technique avec réserves pour CSV/JSON existants; aucun GO de volumétrie ni de XLSX. Aucun moteur OCR, Capture ou Smart Matching modifié. Les NO-GO et réserves des autres modules restent en vigueur.
