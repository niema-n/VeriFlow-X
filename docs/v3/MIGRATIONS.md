# Registre des migrations (28/12/2026)

Chaîne Alembic **linéaire**, une seule tête sur `dev/exports` : `e5c9f3b7a012`. La branche intégrée n'est pas modifiée par cette livraison locale.

| n° | Révision | Fichier | Remarque |
| --- | --- | --- | --- |
| 1 | `48f96112a2c3` | `48f96112a2c3_create_documents_table.py` |  |
| 2 | `2cc824d53a8e` | `2cc824d53a8e_add_invoice_data_tables.py` |  |
| 3 | `30fcb9a394b0` | `30fcb9a394b0_create_invoice_corrections_table.py` |  |
| 4 | `0957f1ca8158` | `0957f1ca8158_create_invoice_validation_events.py` |  |
| 5 | `7c2a91d4e5b3` | `7c2a91d4e5b3_add_invoice_item_traceability.py` |  |
| 6 | `be3e1f7c2a10` | `be3e1f7c2a10_create_ingestion_jobs.py` |  |
| 7 | `e42fe19a7b8c` | `e42fe19a7b8c_create_ingestion_batches.py` |  |
| 8 | `f59a5de192bf` | `f59a5de192bf_add_ingestion_sources.py` |  |
| 9 | `a3c0de517f21` | `a3c0de517f21_create_connector_control.py` |  |
| 10 | `b5d7e2a91c44` | `b5d7e2a91c44_add_connector_sync_schedule.py` |  |
| 11 | `c6e8f3a1d2b7` | `c6e8f3a1d2b7_create_auth_audit.py` |  |
| 12 | `d1e4b7a9c3f2` | `d1e4b7a9c3f2_add_ocr_run_to_extraction_results.py` |  |
| 13 | `e8a2c5f1b9d4` | `e8a2c5f1b9d4_create_line_reviews.py` |  |
| 14 | `f1b7d3a9c5e2` | `f1b7d3a9c5e2_create_matching_runs.py` |  |
| 15 | `a4c9e2f7b1d6` | `a4c9e2f7b1d6_create_anomaly_acceptances.py` | **état de la base de démonstration (18091)** |
| 16 | `b8f4c2d9e1a7` | `b8f4c2d9e1a7_widen_amount_precision.py` | en attente de déploiement — Généralisation : précision des montants ; retour arrière refusé si perte |
| 17 | `c3a7f1d9e5b2` | `c3a7f1d9e5b2_extend_matching_runs.py` | en attente de déploiement — Smart Matching : détail et décisions ; retour arrière refusé si une décision existe |
| 18 | `d4b8e2a6f9c1` | `d4b8e2a6f9c1_create_anomaly_register.py` | en attente de déploiement — Centre des anomalies : tables nouvelles ; retour arrière refusé si une décision humaine existe |
| 19 | `e5c9f3b7a012` | `e5c9f3b7a012_export_runs.py` | branche Exports non fusionnée ; historique persistant, migration testée sur copie PostgreSQL, retour arrière refusé si historique présent (**tête locale**) |

## Déploiement (non effectué)

1. Sauvegarder la base et vérifier la restauration.
2. `alembic upgrade head` : applique `b8f4c2d9e1a7`, `c3a7f1d9e5b2`, `e5c9f3b7a012`.

Vérifié le 28/12 sur une **copie** de la base de démonstration : effectifs, totaux des montants, empreintes des
corrections et des preuves identiques après montée, retour arrière et remontée. Le retour arrière n'est plus possible
dès que des décisions existent : la voie de repli est alors la restauration de la sauvegarde.

## Intégration INTG (28/12/2026)

Aucune migration de schéma ajoutée par INTG. La tête Alembic reste d4b8e2a6f9c1; les migrations listées plus haut restent en attente d'autorisation de déploiement. Aucun changement de statut pour SM.36 (NO-GO), SM.CLOT.08 (partiel) ou la qualification Google Drive réelle (réservée).

## EXP.FIN — historique des exports (28/12/2026)

Nouvelle tête sur `dev/exports` : `e5c9f3b7a012`, parent `e5c9f3b7a012`. Table additive `export_runs` (auteur, date, format, filtres, nombre, résultat, erreur). La branche d'intégration conserve sa tête antérieure jusqu'à fusion autorisée.

Montée/descente/remontée validées sur la copie PostgreSQL `veriflow_exp_fin_copy`. Les empreintes des documents, factures, lignes, corrections, Matching et extractions sont inchangées. Retour arrière refusé dès qu'un historique existe ; restauration de sauvegarde nécessaire. Aucune modification des bases de démonstration ni déploiement. Les réserves et statuts des migrations précédentes restent applicables.

Après fast-forward de 3beb483, e5c9f3b7a012 est l'unique tête Alembic intégrée. Vérifié par lembic heads. Aucune migration appliquée à une base de démonstration.

## FINAL.GLOBAL — contrôle final (29/12/2026)

Tête unique e5c9f3b7a012 conservée, aucune nouvelle migration. Sept cas PostgreSQL de concurrence/décisions/migrations des modules Matching et Anomalies exécutés, sans skip. Bases P7 et vitrine sauvegardées et restaurées sur l'instance isolée dans leur schéma historique, sans migration de la source. Base candidate intégrée restaurée séparément à e5c9f3b7a012. Les règles de refus de perte et les réserves de déploiement précédentes demeurent applicables.
