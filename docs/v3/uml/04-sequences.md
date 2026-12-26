# Diagrammes de séquence

Quatre scénarios, alignés sur le code (`backend/app/api/routes/*`, `backend/app/services/*`, `backend/app/security/*`). « Relais » = `frontend/serveur_local.py`.

## 1. Import d'un document et OCR hybride

```mermaid
sequenceDiagram
    actor Op as Opérateur
    participant UI as React (UploadPanel)
    participant R as Relais same-origin
    participant API as API FastAPI
    participant DB as PostgreSQL
    participant W as Worker d'ingestion
    participant X as Extraction hybride

    Op->>UI: choisit PDF / images, fournisseur
    UI->>R: POST /api/v1/batches (multipart, Idempotency-Key, X-CSRF-Token, cookie)
    R->>API: relais (liste fermée, contrôle d'origine, taille ≤ 51 Mio)
    API->>API: authorize() : session valide · CSRF · permission documents:write · audit batch.submit
    API->>DB: INSERT lot + travaux (clé d'idempotence ; rejeu = même lot, aucun doublon)
    API-->>UI: 202 + identifiant du lot
    loop sondage de l'interface (GET /batches/{id})
        UI->>API: état du lot
    end
    W->>DB: réserve un travail (bail), battement « worker »
    W->>X: extraire (fichier)
    alt PDF avec texte natif
        X->>X: PyMuPDF (aucun OCR)
    else page de PDF scanné
        X->>X: rendu 150 DPI → choose_engine("scanned_pdf_page") = Tesseract (repli EasyOCR)
    else image
        X->>X: choose_engine("image") = EasyOCR
    end
    X->>X: extraction des champs → contrôles financiers (HT + TVA = TTC, dates, devises)<br/>champ ambigu ⇒ abstention (aucune valeur inventée)
    X->>DB: Invoice (validation_status = pending, requires_review) + ExtractionResult (provenance)
    W->>DB: travail « succeeded »
    UI->>API: GET /invoices (lecture) puis document / champs / provenance
```

## 2. Capture vidéo ou webcam, quatre coins, correction de perspective

```mermaid
sequenceDiagram
    actor Op as Opérateur
    participant UI as React (page Capture)
    participant API as API FastAPI
    participant CS as capture_service (OpenCV)

    alt MP4
        Op->>UI: choisit un fichier MP4
        UI->>API: POST /captures/video (≤ 50 Mo, 60 s)
        API->>CS: analyze_video : échantillonnage 1 s, détection, netteté, luminosité, DPI estimé, déduplication
        CS-->>API: candidats (image JPEG d'origine + 4 coins) + motifs de rejet
    else Webcam
        Op->>UI: autorise la caméra (permission explicite)
        UI->>UI: résolution négociée vérifiée, déduplication (hachage perceptuel)
        UI->>API: POST /captures/analyze (trame)
        API->>CS: analyze_image : coins, qualité, avertissements
    end
    API-->>UI: review_required = true · financial_approval = false
    Op->>UI: confirme ou déplace les 4 coins (souris / clavier)
    UI->>API: POST /captures/rectify (image + coins + upscale)
    API->>CS: validate_corners (convexe, ≥ 2 % de l'image) · rectify_image<br/>(refus < 90 DPI ; ×1,5 entre 90 et 120 DPI)
    CS-->>API: PNG redressé + X-Capture-Info
    Op->>UI: valide la capture (original conservable)
    UI->>API: POST /batches (image redressée) → scénario « Import et OCR hybride »
    Note over Op,API: Aucune approbation financière n'est jamais déclenchée par la capture.
```

## 3. Connexion OAuth d'un connecteur et synchronisation

```mermaid
sequenceDiagram
    actor Adm as Administrateur
    participant UI as React (Intégrations)
    participant API as API FastAPI
    participant OA as oauth_service
    participant P as Fournisseur (Google / Microsoft)
    participant CC as connector_control_service
    participant DB as PostgreSQL

    Adm->>UI: « Connecter » (connectors:manage)
    UI->>API: POST /connectors/{id}/connect
    API->>OA: start_authorization : PKCE S256, state aléatoire lié à l'ID de SESSION
    API-->>UI: URL d'autorisation (portées en lecture seule)
    UI->>P: ouvre un nouvel onglet (consentement de l'utilisateur)
    P-->>API: GET /connectors/oauth/callback?code&state (navigation, cookie de session joint, SameSite=Lax)
    API->>OA: pop(state, session) → refus si absente ou différente (état brûlé)
    OA->>P: échange du code (hôte figé HTTPS, code_verifier)
    OA->>OA: SecretStore.write : jeton CHIFFRÉ (Fernet) hors base
    API->>DB: connected_at ; audit connector.oauth_callback

    Adm->>UI: « Synchroniser » (ou planification périodique)
    UI->>API: POST /connectors/{id}/sync
    API->>CC: begin_run : verrou de ligne + index unique « une seule exécution running »
    CC->>P: liste incrémentale (curseur), pagination, filtrage PDF/images, retry avec backoff borné (401 → renouvellement, 429/5xx)
    CC->>DB: lot d'ingestion idempotent (reçus : aucun import multiple) → suite : Import et OCR hybride
    CC->>DB: ConnectorSyncRun (pages, créés, rejoués, erreurs)
    Note over CC: Planificateur : désactivé par défaut (CONNECTOR_SCHEDULER_ENABLED) ET intervalle 15–1440 min par connecteur.<br/>Première synchronisation = ligne de base, sans import historique.
```

## 4. Correction humaine puis approbation (séparation des responsabilités)

```mermaid
sequenceDiagram
    actor Op as Opérateur
    actor V1 as Validateur A
    actor V2 as Validateur B
    participant API as API FastAPI
    participant CI as invoice_correction_service
    participant VS as invoice_validation_service
    participant DB as PostgreSQL
    participant AU as Journal d'audit

    Op->>API: PATCH /invoices/{id}/correct {champ, valeur, motif, expected_value}
    API->>API: authorize : session · CSRF · invoices:correct
    API->>CI: correct_invoice(actor = opérateur)
    CI->>DB: verrou de ligne ; valeur différente de expected_value ⇒ 409 (modification concurrente)
    CI->>DB: Invoice mise à jour + InvoiceCorrection(corrected_by = opérateur, motif)
    API->>AU: invoice.correct (succès / conflit)

    V1->>API: POST /invoices/{id}/approve {motif}
    API->>API: authorize : invoices:decide (validateur uniquement) ; l'identité vient de la session
    API->>VS: decide_invoice(actor = validateur A, four_eyes)
    VS->>DB: facture « pending » ? revue requise, champs invalides, montants incohérents, alertes non résolues ?
    alt contrôle financier non satisfait
        VS-->>API: 422 (approbation bloquée) → audit « blocked »
    else A est l'auteur d'une correction de cette facture
        VS-->>API: 422 « Séparation des tâches » → audit « blocked »
    else A n'a pas corrigé la facture
        VS->>DB: Invoice.validation_status = approved + InvoiceValidationEvent(decided_by = A) — transactionnel
        API->>AU: invoice.approve (succès)
    end
    V2->>API: POST /invoices/{id}/approve (si A était l'auteur de la correction)
    API->>VS: decide_invoice(actor = validateur B) ⇒ décision enregistrée
    Note over API,VS: Opérateur, administrateur et auditeur reçoivent 403. Une décision est définitive (409 à la seconde tentative).
```
