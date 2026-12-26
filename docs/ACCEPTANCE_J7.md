# Checklist d'acceptation J7

Chaque critère est mesurable : une commande, un résultat attendu, **PASS** ou **FAIL**. Un seul FAIL bloquant (⛔) rend la livraison NO-GO.
Commandes PowerShell, depuis la racine du dépôt, pile Docker démarrée sauf mention contraire.

## A. Dépôt Git

| # | Critère | Commande | PASS si |
|---|---|---|---|
| A1 ⛔ | Commit de référence créé | `git log --oneline -3` | Un commit de référence figure en tête (après accord explicite). |
| A2 ⛔ | Arbre propre | `git status --short` | Aucune sortie. |
| A3 ⛔ | Aucun secret suivi | `git ls-files \| Select-String -Pattern '(^\|/)\.env$','\.env\.docker$'` | Aucune ligne. |
| A4 ⛔ | Gabarits présents | `git ls-files .env.example .env.docker.example` | Les deux fichiers listés. |
| A5 | Aucun fichier volumineux | `git ls-files \| ForEach-Object { Get-Item $_ } \| Where-Object Length -gt 2MB` | Aucune ligne. |
| A6 ⛔ | Aucun push non voulu | `git status -sb` | La branche `main` est `[ahead N]` de `origin/main` tant que vous n'avez pas décidé du push : aucun `git push` n'a été exécuté par l'assistant. |

## B. Docker et PostgreSQL isolé

| # | Critère | Commande | PASS si |
|---|---|---|---|
| B1 | Configuration valide | `docker compose --env-file .env.docker config -q` | Code de sortie 0. |
| B2 ⛔ | Démarrage | `docker compose --env-file .env.docker up -d --build`, puis `... ps -a` | `db`, `api`, `ui` : `healthy` ; `migrate` : `Exited (0)` ; `worker` : `Up`. |
| B3 ⛔ | Migrations | `docker compose --env-file .env.docker exec -T db psql -p 5440 -U veriflow_demo -d veriflow_demo -Atc "select version_num from alembic_version"` | `f59a5de192bf`. |
| B4 ⛔ | Santé | `(Invoke-WebRequest http://127.0.0.1:18080/api/v1/health -UseBasicParsing).StatusCode` | `200`. |
| B5 ⛔ | API non exposée | `Invoke-WebRequest http://127.0.0.1:8000/api/v1/health -TimeoutSec 3` | Échec de connexion. |
| B6 ⛔ | Pas d'approbation par D1 | `Invoke-WebRequest http://127.0.0.1:18080/api/v1/invoices/1/approve -Method Post` | HTTP 404. |
| B7 ⛔ | Ports protégés intacts | `docker compose --env-file .env.docker ps --format '{{.Ports}}'` | Aucune publication sur 5432, 55432, 55433 ni 45434. |
| B8 ⛔ | Volumes conservés | `docker compose --env-file .env.docker stop`, puis `start` | Le nombre de documents (`GET /api/v1/documents/`) est identique avant et après. |
| B9 ⛔ | Autres projets Docker intacts | `docker ps -a --format '{{.Names}}' \| Select-String vq360,varpath` | Même liste qu'avant la livraison. |

## C. Tests automatisés

| # | Critère | Commande | PASS si |
|---|---|---|---|
| C1 ⛔ | Suite complète avec PostgreSQL isolé | Variables du [README](../README.md#tests-postgresql-isolés), puis `python -B -m pytest -q` | **818 passed, 0 failed, 0 skipped**. |
| C2 | Suite sans PostgreSQL | `python -B -m pytest -q` (sans variables) | 806 passed, 12 skipped, 0 failed. |
| C3 | Pas de régression de comptage | Comparer à C1 | Aucun test en moins. |

## D. Parcours navigateur (D1 sur PostgreSQL)

| # | Critère | Commande | PASS si |
|---|---|---|---|
| D1 ⛔ | Parcours complet | `python -B frontend\e2e_parcours.py --url http://127.0.0.1:18080 --pdf demo\data --raster demo\data --sortie $env:TEMP\e2e-j7` | Sortie `"etapes": 13, "echec": null, "erreurs_navigateur": []`, code 0. |
| D2 | Captures produites | `(Get-ChildItem $env:TEMP\e2e-j7\*.png).Count` | 12 fichiers. |

## E. Démonstration (voir [DEMO.md](DEMO.md))

| # | Critère | PASS si |
|---|---|---|
| E1 ⛔ | Durée | Le scénario se déroule en 7 minutes ou moins, sans manipulation hors D1. |
| E2 ⛔ | Facture nominale | HT 38,00, TVA 7,60, TTC 45,60 EUR, 2 lignes enregistrées, décision « en attente ». |
| E3 ⛔ | OCR incertain | Numéro, fournisseur et client affichés « Non lu (abstention) », lignes « non extraites pour ce format », revue requise. |
| E4 ⛔ | Correction humaine | Le fournisseur corrigé s'affiche, la décision reste « en attente », la revue reste requise tant que numéro et client manquent. |
| E5 ⛔ | Rapprochement | Nominal : « Cohérent ». Surfacturé : « Écarts démontrés » sur B-220 (250 facturées, 200 livrées). `financial_approval = false` dans les deux cas. |
| E6 ⛔ | Aucune approbation | Aucun libellé « approuvé » ou « approved » sur les écrans de rapprochement. |

## F. Documentation

| # | Critère | PASS si |
|---|---|---|
| F1 ⛔ | Commandes du README | Démarrage, vérification et arrêt exécutés tels quels, sans correction manuelle. |
| F2 | Liens | Tous les liens relatifs du README et de `docs/*.md` pointent vers un fichier existant. |
| F3 | Diagramme | Le diagramme Mermaid de [ARCHITECTURE.md](ARCHITECTURE.md) s'affiche (GitHub ou aperçu VS Code). |
| F4 | Captures | Les 8 captures de `docs/demo/captures/` existent et correspondent à l'application. |
| F5 ⛔ | Honnêteté | Le README déclare : démonstration locale, sans authentification, non prête pour la production. |

## Verdict

**GO** si tous les critères ⛔ sont PASS. Les autres critères non conformes sont consignés comme réserves.
