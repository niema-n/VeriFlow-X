# Architecture de VeriFlow X (démonstration locale)

Diagramme établi d'après le code : routes de `backend/app/api/routes/`, services de `backend/app/services/`,
relais `frontend/serveur_local.py` et `compose.yaml`. Les flèches pleines sont des appels exécutés dans la pile Docker ;
les flèches pointillées désignent des composants qui existent dans le code mais **ne sont pas lancés** par `compose.yaml`.

```mermaid
flowchart LR
    nav["Navigateur<br/>127.0.0.1:18080"]

    subgraph docker["Docker Compose : projet veriflowx-demo"]
        direction LR

        subgraph ns["Conteneurs api et ui : même réseau, boucle locale partagée"]
            direction TB
            ui["ui : serveur_local.py<br/>D1 (HTML, CSS, JS) et relais<br/>liste fermée de routes"]
            api["api : FastAPI, port 8000<br/>sans authentification<br/>non publié sur l'hôte"]
            ui -->|"HTTP 127.0.0.1:8000<br/>GET, POST, PATCH .../correct"| api
        end

        worker["worker<br/>ingestion_worker.py<br/>1 tâche OCR à la fois"]
        db[("PostgreSQL 16<br/>port interne 5440<br/>volume pgdata")]
        files[("volume uploads<br/>fichiers importés")]
        models[("volume models<br/>modèles EasyOCR")]
        migrate["migrate<br/>alembic upgrade head<br/>8 migrations, sortie 0"]
    end

    nav -->|"HTTP"| ui
    migrate -->|"schéma"| db
    api -->|"SQLAlchemy"| db
    worker -->|"file de jobs, baux"| db
    api -->|"écrit"| files
    worker -->|"lit"| files
    api -.->|"charge à la demande"| models
    worker -.->|"charge à la demande"| models

    subgraph routes["Routes FastAPI (api/routes)"]
        direction TB
        r_doc["documents<br/>import, extraction, champs,<br/>analyze-and-save, saved-fields"]
        r_line["line_items<br/>lignes extraites, enregistrées"]
        r_proc["procurement<br/>lignes BC et BL"]
        r_batch["batches<br/>lots, éléments, stream/recent"]
        r_local["Routes locales gardées<br/>APP_ENV=local et ENABLE_LOCAL_INVOICE_CORRECTIONS<br/>invoices : correct, approve, reject<br/>line-items/save, matching/preview"]
    end

    subgraph docai["Document AI : extraction et vérification"]
        direction TB
        dfile["document_file_service<br/>type, taille 10 Mo, stockage"]
        hybrid["hybrid_extraction_service"]
        pymupdf["PyMuPDF<br/>texte natif"]
        ocr["ocr_service<br/>EasyOCR CPU"]
        layout["document_layout_service<br/>géométrie libellé / valeur"]
        fields["field_extraction_service<br/>numéro, date, tiers, montants"]
        verif["field_verification_service<br/>garde-fous : abstention, retenue"]
        items["line_item_extraction_service<br/>A1 : PDF natif uniquement"]
        procx["procurement_extraction_service<br/>BC et BL"]
        hybrid --> pymupdf
        hybrid --> ocr
        hybrid --> layout
        fields --> verif
    end

    subgraph valid["Persistance et revue humaine"]
        direction TB
        persist["invoice_persistence_service<br/>analyze-and-save"]
        lines["invoice_line_item_service<br/>A2 : lignes enregistrées"]
        corr["invoice_correction_service<br/>correction avec motif et historique"]
        dec["invoice_validation_service<br/>approbation ou rejet humain"]
    end

    subgraph match["Smart Matching : lecture seule, aucune écriture"]
        direction TB
        msrc["matching_source_service<br/>C1 : choix de la source des lignes"]
        mcore["matching_service<br/>B2 : facture, commande, livraisons"]
        msrc --> mcore
    end

    api --- routes
    r_doc --> dfile
    r_doc --> hybrid
    r_doc --> fields
    r_doc --> items
    r_doc --> persist
    r_line --> items
    r_line --> lines
    r_proc --> procx
    r_local --> corr
    r_local --> dec
    r_local --> lines
    r_local --> msrc
    r_batch --> jobsvc["ingestion_batch_service<br/>ingestion_job_service"]
    jobsvc --> db
    worker --> hybrid
    worker --> fields
    worker --> items
    worker --> procx
    worker --> persist
    msrc --> items
    persist --> db
    lines --> db
    corr --> db
    dec --> db
    msrc --> db

    stream["ingestion_stream.py<br/>dossier local *.ready"]
    ext["external_ingestion.py<br/>Hugging Face, Google Drive, Microsoft Graph"]
    stream -.->|"hors compose : à lancer à la main"| jobsvc
    ext -.->|"hors compose : à lancer à la main"| jobsvc
```

Lecture : les blocs « Routes FastAPI », « Document AI », « Persistance et revue humaine » et « Smart Matching » sont des
**modules de code**, pas des conteneurs. Ils s'exécutent dans le conteneur `api`, et dans `worker` pour les services
d'extraction (Document AI) et la persistance.

## Points de conception à retenir

| Sujet | Comportement dans le code |
|---|---|
| Exposition réseau | Seule l'interface est publiée, sur `127.0.0.1`. L'API écoute dans la boucle locale partagée par `api` et `ui`. |
| Relais D1 | Liste fermée de routes. `PATCH` n'est accepté que sur `/api/v1/invoices/{id}/correct`. `approve` et `reject` ne sont jamais relayés (404). Contrôles Host, Origin et `Sec-Fetch-Site` avant tout relais. |
| Routes locales | `invoices`, `line-items/save` et `matching` sont montées seulement si `APP_ENV=local` et `ENABLE_LOCAL_INVOICE_CORRECTIONS=true`, puis refusent tout client hors boucle locale. |
| Abstention | Un champ OCR douteux est retenu (valeur `null`, avertissement, revue demandée). Un montant négatif, une date invraisemblable ou un total nul ne sont jamais présentés comme fiables. |
| Lignes | Extraites des PDF à texte natif seulement. Images et scans : réponse 415 explicite, aucune ligne devinée. |
| Matching | `matching/preview` ne persiste rien et ne décide rien : `financial_approval=false`, `automatic_decision=null`. |
| Décision financière | Jamais automatique. Seule une décision humaine explicite (API locale) change `validation_status`, et D1 n'expose pas cette action. |
| Base | Une seule base PostgreSQL. L'application refuse par conception les ports 5432, 55432 et 55433. |
