> **Document historique (avant P5/P6).** Référence technique conservée telle quelle depuis l'ancien `README.md`. Plusieurs passages décrivent l'état antérieur à l'authentification (par exemple les routes locales sans session, la démonstration Docker du port 18080) ; pour l'état actuel, voir `README.md`, `docs/v3/INSTALLATION.md` et `docs/v3/API.md`.

# VeriFlow X

**Plateforme de vérification et de rapprochement des documents d'achat : factures, bons de commande, bons de livraison.**

> **Démonstration locale, non prête pour la production.** Aucune authentification, aucun contrôle d'accès, OCR lent et peu
> fiable sur les numéros, extraction des lignes limitée aux PDF à texte natif. Aucune décision financière n'est jamais
> prise automatiquement.

## Présentation

Dans un processus achats / comptabilité fournisseurs, une facture ne doit être payée que si elle correspond à la
commande et à ce qui a réellement été livré. VeriFlow X lit les documents, en extrait les champs et les lignes, puis
compare facture, bon de commande et bons de livraison pour **démontrer** les écarts (quantité facturée supérieure à la
quantité livrée, prix différent, référence inconnue…).

Principes de conception :

- **S'abstenir plutôt qu'inventer** : un champ incertain (OCR douteux, date ambiguë, montant incohérent, négatif ou aberrant)
  reste vide, avec un avertissement et une revue humaine demandée.
- **Preuves** : chaque ligne et chaque écart renvoie au texte du document d'origine.
- **L'humain décide** : un rapprochement « cohérent » n'est pas une approbation. L'interface n'expose ni approbation ni rejet.
- **Traçabilité** : toute correction humaine est enregistrée avec son motif et la valeur précédente.

## Fonctionnalités opérationnelles

Statuts mesurés lors des validations J1 à J5 (voir [docs/ACCEPTANCE_J7.md](docs/ACCEPTANCE_J7.md)).

| Fonction | Statut | Précision |
|---|---|---|
| Import PDF, JPG, JPEG, PNG (10 Mo max) | Opérationnel | Contrôle du type et de la taille, nom de stockage aléatoire. |
| Extraction texte natif (PyMuPDF) | Opérationnel | Instantanée. |
| OCR (EasyOCR, CPU) | Partiel | 20 à 40 s par image. Numéro de facture, fournisseur et client souvent en abstention. |
| Champs de facture et garde-fous | Opérationnel | HT, TVA, TTC, date, devise, numéro. Retenue des valeurs douteuses. |
| Lignes de facture | Partiel | **PDF à texte natif uniquement.** Images et scans : « non pris en charge », aucune ligne devinée. |
| Bons de commande et de livraison | Opérationnel | PDF à texte natif. |
| Enregistrement et correction humaine | Opérationnel | 8 champs corrigeables, motif obligatoire, historique. |
| Smart Matching facture / commande / livraisons | Opérationnel | Lecture seule, preuves par ligne, PDF à texte natif. |
| Interface D1 | Opérationnel | Import, fiche document, correction, rapprochement, lots. |
| Batch (lot de fichiers) | Opérationnel | Lots persistants traités par le worker. |
| Streaming local (dossier surveillé) | Code et tests seulement | `ingestion_stream.py` n'est pas lancé par Docker. D1 n'affiche que les réceptions récentes. |
| Connecteurs Hugging Face, Google Drive, Microsoft Graph | Partiel | Hugging Face validé sur l'API réelle. Drive et Graph validés en simulation, OAuth réel non testé. Non lancés par Docker. |
| Approbation / rejet d'une facture | API locale seulement | Non relayée par D1 (404). |

## Architecture

```mermaid
flowchart LR
    nav["Navigateur"] --> ui["ui : D1 et relais<br/>liste fermée de routes"]
    ui --> api["api : FastAPI<br/>(non publiée)"]
    api --> db[("PostgreSQL")]
    api --> ai["Document AI<br/>PyMuPDF, EasyOCR,<br/>champs, garde-fous"]
    api --> sm["Smart Matching<br/>lecture seule"]
    worker["worker<br/>file de jobs"] --> db
    worker --> ai
    api --- files[("fichiers importés")]
```

Diagramme détaillé, fidèle au code : [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Technologies

Python 3.11 · FastAPI · SQLAlchemy · Alembic · Pydantic · PostgreSQL 16 · PyMuPDF · EasyOCR (torch CPU) · Pytest ·
HTML/CSS/JavaScript natifs (aucun framework front) · Docker Compose.

## Démarrage Docker

Environnement isolé : PostgreSQL 16 dans un conteneur (port interne 5440, volume dédié), projet Compose `veriflowx-demo`.
Les clusters 5432, 55432, 55433 et 45434 ne sont jamais utilisés. Seule l'interface est publiée, sur `127.0.0.1:18080`.
L'API, sans authentification, n'écoute que dans la boucle locale partagée par `api` et `ui` : elle n'est joignable ni
depuis le réseau ni depuis l'hôte.

**Prérequis** : Docker Desktop démarré. La première construction télécharge `python:3.11-slim`, `postgres:16-alpine` et les
dépendances Python (image finale d'environ 2,6 Go, dont torch CPU). Les modèles EasyOCR (environ 100 Mo) se téléchargent à
la première lecture d'une image, dans le volume `veriflowx-demo_models`.

```powershell
# 1. Configuration (une seule fois). .env.docker est ignoré par Git.
Copy-Item .env.docker.example .env.docker
$pw = -join ((1..24) | ForEach-Object { '{0:x2}' -f (Get-Random -Maximum 256) })
(Get-Content .env.docker) -replace '^POSTGRES_PASSWORD=.*', "POSTGRES_PASSWORD=$pw" | Set-Content .env.docker -Encoding ascii

# 2. Démarrer : construit l'image, migre la base (8 migrations), lance api, worker et interface
docker compose --env-file .env.docker up -d --build

# 3. Vérifier : db, api et ui « healthy », migrate « Exited (0) », worker « Up »
docker compose --env-file .env.docker ps -a
Invoke-WebRequest http://127.0.0.1:18080/api/v1/health -UseBasicParsing | Select-Object StatusCode, Content

# 4. Utiliser l'interface : http://127.0.0.1:18080/

# 5. Arrêter (conserve les volumes : base, fichiers importés, modèles)
docker compose --env-file .env.docker stop

# 6. Reprendre
docker compose --env-file .env.docker start
```

N'ajoutez jamais l'option `-v` à `docker compose down` : elle supprimerait les volumes. `down` sans option retire seulement
les conteneurs. Ports et sous-réseau se changent dans `.env.docker` (`UI_PORT`, `DB_HOST_PORT`, `DEMO_SUBNET`).

## Démonstration

Scénario de 6 minutes avec données synthétiques ([demo/data/](demo/data/)) : [docs/DEMO.md](docs/DEMO.md).

| Facture nominale | OCR incertain | Rapprochement : écart démontré |
|---|---|---|
| [![Facture nominale](docs/demo/captures/02-facture-nominale.png)](docs/demo/captures/02-facture-nominale.png) | [![OCR et abstentions](docs/demo/captures/04-image-ocr-abstentions-revue.png)](docs/demo/captures/04-image-ocr-abstentions-revue.png) | [![Rapprochement](docs/demo/captures/07-rapprochement-ecart-demontre.png)](docs/demo/captures/07-rapprochement-ecart-demontre.png) |

Captures réelles issues de `frontend/e2e_parcours.py` sur la pile Docker, sans retouche.

## Tests

```powershell
# Suite complète (SQLite en mémoire, OCR simulé) : les 12 tests PostgreSQL sont ignorés sans cible isolée
& "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe" -B -m pytest -q

# Parcours navigateur complet (Edge sans interface) sur la pile Docker : 13 étapes
python -B frontend\e2e_parcours.py --url http://127.0.0.1:18080 --pdf demo\data --raster demo\data --sortie "$env:TEMP\e2e"
```

Les 12 tests PostgreSQL s'exécutent contre le PostgreSQL Docker isolé : voir la section suivante. Avec eux, la suite
complète donne **818 passés, 0 ignoré**. `pytest.ini` limite la découverte à `tests/`.

### Tests PostgreSQL isolés

```powershell
$env:PGPASSWORD = ((Get-Content .env.docker) | Where-Object { $_ -match '^POSTGRES_PASSWORD=' }) -replace '^POSTGRES_PASSWORD=', ''
docker compose --env-file .env.docker exec -T db createdb -p 5440 -U veriflow_demo veriflow_p11_test
$env:VERIFLOW_P11_TEST_POSTGRES_CLUSTER_ID = (docker compose --env-file .env.docker exec -T db psql -p 5440 -U veriflow_demo -d veriflow_p11_test -Atc "select system_identifier from pg_control_system()").Trim()
$env:VERIFLOW_P11_TEST_POSTGRES_URL = "postgresql+psycopg://veriflow_demo@127.0.0.1:55440/veriflow_p11_test"
# Le test vérifie l'adresse vue par le serveur : derrière la publication de port, c'est celle du conteneur (port 5440).
$ip = (docker compose --env-file .env.docker exec -T db sh -c "hostname -i").Trim()
$env:VERIFLOW_P11_TEST_POSTGRES_SERVER = "${ip}:5440"
& "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe" -B -m pytest -q
```

`createdb` échoue si la base existe déjà : l'erreur est sans conséquence. Le test crée son propre schéma temporaire.

## Limitations connues

- **Pas d'authentification** : démonstration locale uniquement. Ne jamais exposer l'API ou l'interface sur un réseau.
- **OCR** : 20 à 40 s par image, 4,8 Go de mémoire au pic, confusions 0/O et 4/A. Numéro, fournisseur et client souvent non lus.
- **Lignes d'articles** : PDF à texte natif uniquement. Aucune ligne extraite sur les scans et images (fiabilité non démontrée).
- **Matching** : une facture à la fois, PDF à texte natif ; les autres factures d'une même commande ne sont pas cumulées.
- **Avoirs** : montants négatifs non pris en charge (retenus et envoyés en revue).
- **Dates** : fenêtre de vraisemblance de 2000 à l'année suivante.
- **Streaming et connecteurs externes** : présents dans le code et testés, non lancés par la pile Docker.
- **Document AI avancé** : généralisation hors du périmètre synthétique non démontrée (verdict NO-GO de P1.9).
- Pas de CI/CD, pas de sauvegarde automatisée, pas de test de charge.

## Dépannage

| Symptôme | Cause et remède |
|---|---|
| `failed to connect to the docker API` | Docker Desktop n'est pas démarré : le lancer, attendre `docker info`. |
| `required variable POSTGRES_PASSWORD is missing` | Étape 1 non faite, ou `--env-file .env.docker` oublié. |
| `all predefined address pools have been fully subnetted` | Docker n'a plus de plage libre : fixer `DEMO_SUBNET` dans `.env.docker` (ex. `10.213.78.0/24`). |
| `port is already allocated` | Changer `UI_PORT` ou `DB_HOST_PORT` dans `.env.docker` (éviter 5432, 55432, 55433, 45434). |
| D1 répond `421 Hôte non autorisé` | Ouvrir exactement `http://127.0.0.1:18080/` (pas `localhost` ni une autre adresse). |
| 404 sur correction ou rapprochement | Les routes locales exigent `APP_ENV=local` et `ENABLE_LOCAL_INVOICE_CORRECTIONS=true` (défaut de `compose.yaml`). |
| Première lecture d'image très lente | Téléchargement des modèles EasyOCR dans le volume `models` ; les lectures suivantes sont plus rapides. |
| `Identité du PostgreSQL de test inattendue` | Variable `VERIFLOW_P11_TEST_POSTGRES_SERVER` absente ou erronée : voir « Tests PostgreSQL isolés ». |
| Voir les journaux | `docker compose --env-file .env.docker logs --tail 50 api worker migrate` |

## Documentation

| Document | Contenu |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Diagramme Mermaid et points de conception |
| [docs/DEMO.md](docs/DEMO.md) | Scénario de démonstration de 6 minutes |
| [docs/ACCEPTANCE_J7.md](docs/ACCEPTANCE_J7.md) | Checklist d'acceptation PASS/FAIL |
| [docs/v2/](docs/v2/) | Mesures de la Phase 0 et garde-fous P1.5 |
| [docs/backlog.md](docs/backlog.md) | Limite OCR-01 et pistes |
| [frontend/README.md](frontend/README.md) | Interface D1 et relais local |

---

# Référence technique

Sections détaillées sur l'API, la correction, la décision humaine et l'ingestion. Elles supposent une installation locale
sans Docker (ci-dessous) ou l'API de la pile Docker.

## Installation locale sans Docker

Réservée au développement. L'application refuse par conception les ports PostgreSQL 5432, 55432 et 55433.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Créer `.env` à partir de [.env.example](.env.example) en renseignant `DATABASE_URL` (PostgreSQL de développement sur un
port non protégé), puis :

```powershell
python -m alembic upgrade head
python -m uvicorn backend.app.main:app --reload
```

Documentation interactive : http://127.0.0.1:8000/docs

## Arrivées locales et suivi d’ingestion

Utilisez une configuration `VERIFLOW_ENV_FILE` externe au projet, une instance PostgreSQL locale isolée
et un `UPLOAD_DIR` de développement distinct et hors OneDrive. Définissez les mêmes paramètres pour
l’API, le connecteur et le worker. Réservez le dossier d’arrivée à des producteurs de confiance.

- Démarrer le worker avec `python -B -m backend.app.services.ingestion_worker`.
- Démarrer le connecteur avec
  `python -B -m backend.app.services.ingestion_stream "$env:LOCALAPPDATA\VeriFlow-Inbox" --supplier "Démo"`.
  Le dossier doit exister. Pour un bon de commande ou de livraison, utiliser `--document-type purchase_order`
  ou `--document-type delivery_note`.
- Écrire le fichier sous un nom de staging comme `facture.pdf.part`, terminer et fermer le fichier,
  puis effectuer un renommage atomique vers `facture.pdf.ready` sur le même système de fichiers.
  Ne jamais écrire directement dans une publication `.ready` ni la modifier ensuite.
- Ouvrir l’écran Import de D1 via `python -B frontend/serveur_local.py`. Le suivi des lots et des
  réceptions repose sur des lectures périodiques. La liste des réceptions atteste ce qui a été enregistré
  en base. L’état courant du processus de surveillance reste inconnu depuis D1.

Le connecteur conserve les fichiers source. Une publication identique, avec le même nom, le même type et
le même fournisseur, correspond au même lot après redémarrage. La suppression ou l’archivage des sources
après exploitation relève du producteur.

Un arrêt brutal entre le stockage d’un fichier et la confirmation du lot peut laisser un fichier orphelin
dans le stockage de l’API. Le durcissement prévu consiste à journaliser les fichiers préparés, puis à les
rapprocher des références `documents.filename` après confirmation de l’issue de la transaction. Un premier
outil devrait rester en lecture seule et lister les candidats anciens après arrêt de tous les écrivains.
La mise en quarantaine serait une opération distincte, limitée au stockage isolé et vérifiée à nouveau.

## Connecteurs externes

Lancer les collecteurs dans le même environnement de développement isolé que l’API et le worker.
Appliquer la migration `f59a5de192bf` sur cette base. Fournir un `VERIFLOW_ENV_FILE` et un
`UPLOAD_DIR` explicites. Garder les fichiers de configuration source et les jetons hors dépôt et
hors OneDrive, dans un dossier privé. Utiliser un chemin absolu.

```powershell
python -B -m backend.app.services.external_ingestion huggingface "$env:LOCALAPPDATA\VeriFlowX\hf-source.json" --supplier "Dataset public"
python -B -m backend.app.services.external_ingestion google_drive "$env:LOCALAPPDATA\VeriFlowX\drive-source.json" --supplier "Google Drive" --token-file "$env:LOCALAPPDATA\VeriFlowX\drive.token" --poll 30
python -B -m backend.app.services.external_ingestion graph_drive "$env:LOCALAPPDATA\VeriFlowX\onedrive-source.json" --supplier "OneDrive" --token-file "$env:LOCALAPPDATA\VeriFlowX\graph.token" --poll 30
python -B -m backend.app.services.external_ingestion graph_mail "$env:LOCALAPPDATA\VeriFlowX\outlook-source.json" --supplier "Outlook" --token-file "$env:LOCALAPPDATA\VeriFlowX\mail.token" --poll 30
```

Paramètres JSON par source.

```json
{"dataset":"alamgirqazi/invoice-ocr-synthetic","revision":"673ff85be462eb7f3715ec188a295dd17ca11115","config":"default","split":"train","page_size":4,"max_rows":8}
```

```json
{"folder_id":"ID_DOSSIER_GOOGLE_AUTORISE"}
```

```json
{"drive_id":"ID_LECTEUR_AUTORISE","folder_id":"ID_DOSSIER_AUTORISE","allowed_download_hosts":["tenant.sharepoint.com"]}
```

```json
{"mailbox_id":"ID_BOITE_DE_TEST","folder_id":"ID_DOSSIER_AUTORISE"}
```

Le connecteur public Hugging Face sélectionne les factures `clean` du jeu autorisé, publié sous
CC BY 4.0 par alamgirqazi. Le Viewer doit confirmer la révision sur chaque page. Le plafond est
de 20 lignes et de 2,5 Mio par fichier. Les annotations de référence sont conservées dans la
provenance interne du lot. La réponse Batch destinée à D1 ne relaie pas cette provenance.

Google Drive limite la collecte aux enfants directs du dossier configuré. Pour un Drive partagé,
renseigner aussi `drive_id`. Vérifier `drive.file` avec l’application et les fichiers de test
explicitement autorisés. Ce périmètre OAuth dépend de l’autorisation par fichier. L’usage de
`drive.readonly` nécessite une autorisation couvrant sa portée plus large.

Pour OneDrive, vérifier la permission déléguée `Files.Read` sur un compte de test et configurer
le nom de téléchargement Microsoft exact. Pour Outlook, les pièces jointes nécessitent `Mail.Read`.
Le connecteur Outlook lit les métadonnées minimales du dossier choisi et les pièces jointes fichier
PDF ou image. Les fichiers intégrés au corps, les liens et les pièces jointes de type message sont ignorés.

Utiliser un client OAuth autorisé pour renouveler le fichier de jeton d’accès et protéger ses ACL.
Sur une réponse 401, le collecteur relit ce fichier et tente une fois avec le nouveau jeton s’il a
changé. Un jeton indisponible suspend l’avancement du curseur. Seul le domaine de l’API reçoit
le jeton. Une redirection de fichier Microsoft exige un hôte configuré.

Le premier passage Google et OneDrive initialise un curseur pour les prochains événements.
Outlook parcourt les pages initiales de métadonnées pour établir son curseur, sans importer les
pièces historiques. Les trois sources utilisent du polling incrémental. Arrêter avec Ctrl+C et
relancer la même commande pour reprendre au dernier curseur durable. Sur une expiration de
curseur HTTP 410, le collecteur s’arrête et conserve le curseur pour une reprise supervisée.

Chaque identité et révision distante produit une réception Batch durable. Un même événement rejoué
retrouve cette réception. Les résultats d’extraction restent soumis à la revue habituelle.

## Importation et extraction multiformat

Depuis la racine du projet, avec PostgreSQL et le fichier `.env` déjà configurés :

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

Ouvrir <http://127.0.0.1:8000/docs>, puis :

1. Dans `POST /api/v1/documents/upload`, cliquer sur **Try it out**.
2. Choisir un fichier `.pdf`, `.jpg`, `.jpeg` ou `.png`, renseigner `supplier`
   et `document_type` (`invoice`, `purchase_order` ou `delivery_note`).
3. Cliquer sur **Execute** et récupérer l'`id` de la réponse HTTP 201.
4. Utiliser cet identifiant dans les routes de consultation, téléchargement et extraction.

| Route | Formats et comportement |
| --- | --- |
| `GET /api/v1/documents/{id}` | Métadonnées uniquement ; aucune extraction |
| `GET /api/v1/documents/{id}/download` | Fichier original avec son type MIME PDF, JPEG ou PNG |
| `GET /api/v1/documents/{id}/extract` | Choix automatique, page par page pour les PDF ; OCR pour les images |
| `GET /api/v1/documents/{id}/fields` | Champs de facture après extraction hybride, avec avertissements et validation humaine |
| `GET /api/v1/documents/{id}/text` | Texte natif des PDF uniquement ; HTTP 415 pour une image |
| `GET /api/v1/documents/{id}/ocr` | OCR forcé pour les PDF et les images |

`/extract` retourne les métadonnées et un objet `extraction` contenant
`page_count`, `ocr_pages`, `extraction_mode`, `text` et `pages`.
Chaque page contient `page_number`, `method` (`pymupdf` ou `easyocr`) et `text`.
Une image représente une page. Pour les PDF, une page sans texte natif ou avec
moins de 50 caractères et une image passe par l'OCR. Un court texte natif sans
image reste traité par PyMuPDF. `/text` conserve son indicateur `requires_ocr`.

`/fields` conserve les métadonnées et l'objet `extraction`, puis ajoute `fields` :
`invoice_number`, `invoice_date` (ISO), `supplier`, `customer`, `subtotal_ht`,
`vat_amount`, `total_ttc`, `currency`, `amounts_consistent`, `warnings` et
`requires_review`. Les montants sont des chaînes décimales à deux chiffres
(`"2450.00"`) afin de préserver leur précision en JSON. Le contrôle HT + TVA = TTC
utilise `Decimal` et signale même un écart d'un centime. `amounts_consistent` vaut
`null` lorsqu'un montant ou la devise manque ; sa valeur `true` ne valide pas les
lignes de prestations ni l'identité des parties.

Les champs absents, contradictoires ou ambigus restent à `null`, avec avertissement.
Le fournisseur et le client ne sont retenus qu'avec un rôle explicitement libellé
dans le texte ; le fournisseur saisi à l'importation n'est jamais utilisé pour les
compléter. La date doit être associée à un libellé de date de facture/émission.
EUR/€ et MAD/DH/DHS sont reconnus. Les nombres suspects comme `0oo €` sont signalés
sans correction ni déduction. Les formats ambigus comme `1,234` sont refusés.
Cette extraction par règles peut laisser des champs manquants sur des mises en page
complexes et ne modifie aucun enregistrement en base.

Le stockage utilise des noms UUID dans le répertoire `uploads/` à la racine du
projet. Les anciens noms UUID PDF restent compatibles. Aucun changement de schéma
ni nouvelle migration n'est nécessaire pour cette évolution.

La validation compare l'extension au contenu réel, vérifie l'intégrité avec
Pillow/PyMuPDF et refuse les fichiers vides, corrompus, chiffrés avec mot de passe,
les images animées et les PDF avec pièces jointes ou actions exécutables détectées.
Les images sont limitées à 20 millions de pixels et 10 000 pixels par dimension.
Le rendu OCR des PDF est également borné pour limiter la mémoire utilisée.
Ces contrôles ne remplacent pas un antivirus ou une isolation du traitement.

Les erreurs utilisent HTTP 400 (fichier invalide), 413 (plus de 10 Mo),
415 (format incompatible avec `/text`), 422 (champs invalides ou extraction échouée),
404 (document/fichier absent) ou 500 (stockage/base indisponible), sans détail interne.
Un échec d'enregistrement entraîne l'annulation SQL et le nettoyage du fichier.

EasyOCR est importé au premier traitement OCR et son lecteur français/anglais est
réutilisé par processus. Le premier traitement réel peut télécharger ses modèles
si ceux-ci ne sont pas déjà en cache ; il nécessite alors un accès réseau.
Les inférences sont sérialisées par processus pour limiter la mémoire. Les résultats
restent dépendants de la qualité des scans ; la sélection des pages PDF est heuristique.

## Correction humaine des factures (développement local)

`PATCH /api/v1/invoices/{invoice_id}/correct` corrige un seul champ d'une facture
`pending`. `invoice_id` désigne la clé de `invoices`, et non celle de `documents`.
La table `invoice_corrections` doit déjà exister via sa migration Alembic : cette
fonctionnalité ne crée pas de table au démarrage et n'applique aucune migration.

La route est absente de l'API et de Swagger par défaut. Son activation exige les
deux paramètres `APP_ENV=local` et `ENABLE_LOCAL_INVOICE_CORRECTIONS=true`.
Elle vérifie également l'adresse cliente de bouclage, l'hôte local et l'origine
si présente ; les requêtes relayées avec des en-têtes de proxy sont refusées.
Ne pas publier ce serveur sur Internet, via un tunnel ou un reverse proxy.
Ce mode n'est pas une authentification : une application locale peut l'appeler.
Une authentification et une autorisation par utilisateur sont nécessaires avant
toute mise à disposition en production. `APP_ENV=production` désactive cette route,
même si le drapeau d'activation est présent.

Pour un premier essai manuel **après autorisation explicite**, utiliser une base
PostgreSQL de test déjà migrée et une facture fictive au statut `pending`.
Ne pas employer `veriflow_db` ni les factures réelles 6, 7 et 8 pour cet essai.
Depuis la racine du projet, adapter uniquement l'URL de cette base isolée :

```powershell
$env:DATABASE_URL = "postgresql+psycopg://UTILISATEUR:MOT_DE_PASSE@127.0.0.1:5432/veriflow_test"
$env:DEBUG = "false"
$env:APP_ENV = "local"
$env:ENABLE_LOCAL_INVOICE_CORRECTIONS = "true"
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Dans <http://127.0.0.1:8000/docs>, ouvrir **Corrections locales**, sélectionner le
PATCH, cliquer sur **Try it out**, saisir l'identifiant de la facture fictive puis
un corps tel que celui-ci (adapter les valeurs aux données de test) :

```json
{
  "field_name": "total_ttc",
  "new_value": "120.00",
  "expected_value": "110.00",
  "reason": "Montant vérifié sur la facture fictive"
}
```

Les champs autorisés sont `invoice_number`, `invoice_date`, `supplier_name`,
`customer_name`, `subtotal_ht`, `vat_amount`, `total_ttc` et `currency`.
Les valeurs sont des chaînes ou `null` pour effacer explicitement un champ.
Les montants utilisent un point décimal, au plus deux décimales et la plage
`0` à `9999999999999999.99`. Les nombres JSON, valeurs négatives, exposants,
valeurs non finies et arrondis implicites sont refusés. Les dates suivent
`AAAA-MM-JJ`, les devises autorisées sont EUR et MAD. Un motif non vide est requis.
Les champs supplémentaires, notamment `corrected_by`, sont rejetés ; l'auteur
enregistré reste `null` tant qu'aucune identité authentifiée n'est disponible.

Une réponse HTTP 200 contient `invoice_id`, `changed`, `correction`, `checks`,
`validation_status` et `requires_review`. `correction` contient l'identifiant de
l'historique, les anciennes/nouvelles valeurs, le motif et l'horodatage UTC.
`checks` expose les champs manquants/invalides, `amounts_consistent`,
`totals_delta` (HT + TVA - TTC, en chaîne décimale) et les avertissements.
Les contrôles portent sur les huit champs et les totaux de la facture ; ils ne
valident pas les prestations détaillées ni les avertissements OCR d'origine.
Une facture complète et cohérente peut avoir `requires_review=false`, mais son
statut reste obligatoirement `pending`. Une valeur identique retourne
`changed=false` et `correction=null`, sans modifier la facture ni créer d'historique.
Dans ce cas, les contrôles sont recalculés pour la réponse et l'indicateur stocké
`requires_review` reste inchangé.

La modification et l'historique utilisent une seule transaction. Les erreurs
annulent les deux écritures, sans modifier `extraction_results`. PostgreSQL utilise
`SELECT ... FOR UPDATE NOWAIT` ; un verrou concurrent renvoie HTTP 409. Une mise
à jour conditionnelle vérifie aussi les valeurs et le statut lus. Le paramètre
optionnel `expected_value` permet de refuser une requête fondée sur une ancienne
valeur ; il est recommandé pour toute interface de correction. Sans lui, deux
corrections successives valides peuvent se remplacer une fois la première terminée.
Le service d'analyse refuse désormais toute réanalyse d'une facture ayant au moins
une correction humaine, même si son statut est encore `pending`. Il renvoie HTTP
409 sans modifier la facture ni ajouter d'extraction. Les factures `pending` sans
correction peuvent toujours être réanalysées ; leurs extractions antérieures restent
conservées. Un verrou et une mise à jour conditionnelle protègent aussi cette règle
lorsqu'une correction et une réanalyse arrivent simultanément.

Les erreurs sont HTTP 404 (route désactivée ou facture absente), 422 (requête
invalide), 409 (statut non `pending`, valeur obsolète ou conflit concurrent) et
500 (échec de transaction, détails internes masqués).

Après arrêt du serveur, retirer l'activation locale avant de le redémarrer :

```powershell
$env:ENABLE_LOCAL_INVOICE_CORRECTIONS = "false"
$env:APP_ENV = "production"
Remove-Item Env:DATABASE_URL
```

Les tests réutilisent les fixtures isolées existantes. Une copie des métadonnées
adapte uniquement les clés primaires BIGINT en INTEGER pour l'auto-incrément SQLite,
sans modifier les modèles PostgreSQL. Un test de concurrence utilise deux connexions
SQLite à un fichier temporaire. Les verrous et codes d'erreur PostgreSQL sont
vérifiés par compilation SQL et simulation ; aucune correction réelle n'est exécutée.

## Approbation et rejet explicites (développement local)

Les routes `POST /api/v1/invoices/{invoice_id}/approve` et
`POST /api/v1/invoices/{invoice_id}/reject` utilisent les mêmes restrictions que
les corrections : `APP_ENV=local`, `ENABLE_LOCAL_INVOICE_CORRECTIONS=true`, adresse
de bouclage, hôte local et contrôles d'origine/proxy. Ce même drapeau active les
trois routes de modification. Elles sont absentes de l'API et de Swagger en
production et lorsque le drapeau est désactivé. Ce mode local n'est pas une
authentification : aucune publication, tunnel ou exposition par reverse proxy.

Seules les transitions `pending → approved` et `pending → rejected` sont permises.
Une décision répétée ou contradictoire est refusée avec HTTP 409, sans nouvel
événement. Aucun endpoint ne rouvre une facture. Un motif explicite et non vide est
obligatoire dans les deux cas ; le client ne peut fournir ni identité, ni statut,
ni montants dans cette requête.

L'approbation exige les huit champs métier valides, `requires_review=false` et une
égalité exacte HT + TVA = TTC calculée avec `Decimal`. Ces contrôles sont recalculés
dans la transaction ; un indicateur de revue obsolète ne suffit pas à approuver.
Les anomalies de la dernière extraction sont également examinées :

- Une incohérence de totaux connue est considérée résolue si les totaux actuels
  passent les contrôles financiers.
- Un champ signalé manquant ou ambigu ne devient fiable qu'après une correction
  tracée, postérieure à l'extraction et correspondant à sa valeur actuelle.
- Les avertissements OCR de lignes, les avertissements inconnus, les métadonnées
  d'anomalies invalides et une revue demandée sans explication restent bloquants,
  même si `requires_review` est passé à `false` après une correction.

Il n'existe pas encore de workflow d'acquittement de ces anomalies résiduelles.
L'approbation reste alors bloquée avec HTTP 422 ; ne pas effacer les avertissements
pour contourner cette règle. Le rejet reste possible avec un motif, même si la
facture est incomplète ou incohérente. Une décision ne change ni les champs
financiers ni l'indicateur `requires_review`, et ne supprime aucun historique.

Le changement de statut et l'événement `InvoiceValidationEvent` sont enregistrés
dans la même transaction, avec rollback sur erreur. Le verrou PostgreSQL
`FOR UPDATE NOWAIT` et la comparaison atomique des champs/statut/indicateur de revue
protègent les décisions concurrentes et les courses avec une correction ou une
réanalyse. L'historique contient l'ancien statut, le nouveau, le motif et l'heure UTC.
`decided_by` reste `null` : il s'agit d'un audit de décision, pas d'une preuve complète
de l'identité de l'auteur. Une authentification et des droits d'approbation restent
nécessaires pour la production.

La migration `0957f1ca8158_create_invoice_validation_events.py`, enfant de
`30fcb9a394b0`, ajoute uniquement `invoice_validation_events`, son index sur
`invoice_id`, sa clé étrangère BIGINT vers `invoices.id` et des contraintes sur les
transitions/motifs. Le retour arrière supprime uniquement cette table et son index
(et donc les décisions qui y seraient enregistrées). `decided_at` a une valeur
par défaut Python UTC ; une insertion SQL directe doit fournir l'horodatage.
La migration a été générée sans accès PostgreSQL et son SQL est audité hors ligne.
Elle n'est pas appliquée automatiquement.

Pour un futur essai Swagger, **après autorisation de la migration et du test manuel** :

1. Préparer une base PostgreSQL isolée et migrée à `0957f1ca8158`, avec de nouvelles
   factures fictives dédiées à cet essai. Ne pas utiliser les factures réelles ni
   modifier la facture fictive déjà présente dans `veriflow_test`.
2. Démarrer le serveur avec les variables et la commande de la section précédente,
   en remplaçant `DATABASE_URL` par l'URL de cette base dédiée.
3. Dans <http://127.0.0.1:8000/docs>, sous **Corrections locales**, ouvrir `/approve`
   ou `/reject`, cliquer sur **Try it out** et saisir l'identifiant de la facture.
4. Envoyer, pour une nouvelle facture fictive seulement :

```json
{
  "decision_reason": "Vérification complète de la facture fictive et de ses montants"
}
```

La réponse contient `invoice_id`, `event_id`, `previous_status`, `validation_status`,
`decision_reason`, `decided_by`, `decided_at` et `requires_review`.
HTTP 404 indique une facture absente ou un accès local désactivé ; HTTP 422 un motif
invalide ou une approbation bloquée ; HTTP 409 une décision déjà prise ou un conflit
concurrent ; HTTP 500 un échec transactionnel sans détails internes.

La suite automatique emploie exclusivement SQLite temporaire et les fixtures
existantes. Elle couvre les décisions, les anomalies résiduelles, les rollbacks,
les courses entre décisions/corrections/réanalyses et la conservation des données.
La migration est comparée au modèle et compilée en SQL PostgreSQL avec les
connexions interdites. Les verrous PostgreSQL sont contrôlés par compilation et
simulation ; aucune migration ni décision n'est exécutée sur PostgreSQL pendant ces tests.

## Reproduire le benchmark P1.7

Pour reproduire P1.7 depuis la racine, lancer
`python -B scripts/v2_phase0/benchmark_p17.py <dossier-neuf-hors-OneDrive>` avec le cache EasyOCR CPU
déjà en place. Le rapport `evaluation-p17.json` référence les sources publiques à des révisions fixes,
les empreintes des PDF, annotations et images dérivées, ainsi que les scores par langue et format.
Le mode `--batch` sur ce dossier utilise la base temporaire attestée `veriflow_p11_test`, avec les
mêmes variables PostgreSQL que les tests, une configuration vide `VERIFLOW_ENV_FILE` et
`DATABASE_URL=sqlite://` pour l’import des modules. Il compare un et deux workers CPU déjà chargés
avant le début de la mesure et complète le même rapport.

## Confidentialité

Les documents importés et les variables d'environnement sont exclus du dépôt Git. Le projet est actuellement destiné au développement et aux tests locaux.
