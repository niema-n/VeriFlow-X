# Sauvegarde et restauration (pile Docker V3)

Procédure **rejouée** pendant P5 puis P6 : sauvegarde d'une base de 4 documents / 25 événements d'audit, restauration dans une base jetable, effectifs identiques et **chaîne d'audit valide (25/25)**.

## Ce qu'il faut sauvegarder

| Élément | Où | Comment |
|---|---|---|
| Base PostgreSQL (comptes, sessions, documents, factures, corrections, décisions, audit) | volume `pgdata` | `pg_dump -Fc` |
| Fichiers importés | volume `uploads` (`/data/uploads`) | `docker compose cp` |
| Clients OAuth et jetons chiffrés | volume `connector-secrets` | `docker compose cp` |
| **Clé `CONNECTOR_TOKEN_KEY`** | fichier d'environnement (`.env.v3`) | copie **séparée et protégée** : sans elle les jetons sauvegardés sont illisibles |
| Modèles EasyOCR | volume `models` | optionnel (retéléchargeables, ≈ 95 Mo) |

## Sauvegarde

```powershell
$env = "$env:LOCALAPPDATA\VeriFlowX-P5\v3.env"
$dc  = @("compose", "-f", "compose.v3.yaml", "--env-file", $env)
$date = Get-Date -Format "yyyyMMdd-HHmmss"; New-Item -ItemType Directory "$HOME\Sauvegardes-VeriFlow\$date" | Out-Null
cmd /c "docker $($dc -join ' ') exec -T db pg_dump -p 5441 -U veriflow_v3 -d veriflow_v3 -Fc > `"$HOME\Sauvegardes-VeriFlow\$date\base.dump`""   # redirection binaire : cmd, pas la redirection PowerShell 5.1
docker @dc cp api:/data/uploads "$HOME\Sauvegardes-VeriFlow\$date\uploads"
docker @dc cp api:/data/connector-secrets "$HOME\Sauvegardes-VeriFlow\$date\connector-secrets"
```
Stockez les sauvegardes **hors OneDrive** si elles contiennent des documents réels ; elles contiennent des données personnelles et des secrets chiffrés.

## Restauration — toujours dans une base vierge, jamais par-dessus la base en service

```powershell
docker @dc exec -T db psql -p 5441 -U veriflow_v3 -d postgres -c "CREATE DATABASE veriflow_restauree"
cmd /c "docker $($dc -join ' ') exec -T db pg_restore -p 5441 -U veriflow_v3 -d veriflow_restauree --no-owner < `"$HOME\Sauvegardes-VeriFlow\$date\base.dump`""
# contrôle 1 : effectifs
docker @dc exec -T db psql -p 5441 -U veriflow_v3 -d veriflow_restauree -Atc "select (select count(*) from users), (select count(*) from documents), (select count(*) from invoices), (select count(*) from audit_events)"
# contrôle 2 : intégrité de la chaîne d'audit de la base restaurée
docker @dc exec -T api python -c "import os; os.environ['DATABASE_URL']=os.environ['DATABASE_URL'].rsplit('/',1)[0]+'/veriflow_restauree'; from backend.app.db.database import SessionLocal; from backend.app.security import audit; db=SessionLocal(); print(audit.verify_chain(db))"
```
Si les contrôles sont bons, pour **basculer** : arrêter `api`, `worker`, `ui`, renommer les bases (`ALTER DATABASE … RENAME TO …`) ou pointer `POSTGRES_DB` sur la base restaurée, restaurer `uploads` et `connector-secrets` (`docker compose cp` dans l'autre sens), puis redémarrer. Une base jetable de contrôle se supprime avec `DROP DATABASE veriflow_restauree` (uniquement celle-là).

## Reprise après arrêt ou recréation

`docker compose … stop` / `start` conserve tout. `up -d --force-recreate api worker ui` recrée les conteneurs sans toucher aux volumes (vérifié : mêmes comptes, documents, factures, audit ; connexion toujours possible). **`docker compose down -v` supprime les volumes (donc la base) : à ne jamais exécuter sans sauvegarde.**
