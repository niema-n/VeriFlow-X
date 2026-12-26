# Architecture globale et déploiement

Diagrammes Mermaid (rendus nativement par GitHub). Ils décrivent le code **réellement implémenté** (noms de modules et de routes vérifiables dans le dépôt).

## 1. Architecture logique

```mermaid
flowchart LR
    subgraph Navigateur["Navigateur (127.0.0.1)"]
        SPA["Application React<br/>React 19 · TypeScript · Vite · TanStack Query<br/>session par cookie HttpOnly + jeton CSRF"]
        D1["Interface de secours D1<br/>(JavaScript natif)"]
    end

    subgraph Relais["Relais same-origin — frontend/serveur_local.py"]
        R["Liste fermée de routes · contrôle Host/Origin/Sec-Fetch-Site<br/>CSP stricte · limites de corps · cookies filtrés (vfx_session, vfx_csrf)"]
    end

    subgraph API["API FastAPI — backend/app/main.py (create_app)"]
        MW["RequestContextMiddleware<br/>X-Request-ID · en-têtes · métriques"]
        AUTHZ["authorize() sur chaque routeur<br/>session · CSRF · RBAC (rbac.RULES) · audit"]
        ROUTES["Routes : documents · batches · invoices · exports<br/>matching · captures · connectors · auth · users · audit · system"]
        SVC["Services : OCR hybride · extraction · contrôles financiers<br/>rapprochement · capture OpenCV · OAuth · connecteurs"]
    end

    subgraph Worker["Worker d'ingestion"]
        W["ingestion_worker<br/>bail (lease) · reprise · battements"]
    end

    subgraph OCR["Moteurs de texte"]
        PYM["PyMuPDF<br/>PDF natifs"]
        TESS["Tesseract 5<br/>PDF scannés"]
        EASY["EasyOCR (CPU)<br/>images · repli"]
        CV["OpenCV<br/>détection, redressement"]
    end

    DB[("PostgreSQL 16<br/>15 tables · audit en ajout seul")]
    FS[("Fichiers téléversés<br/>/data/uploads")]
    SEC[("Dossier de secrets<br/>clients OAuth · jetons chiffrés Fernet")]
    EXT["Fournisseurs externes (réels : P6)<br/>Google Drive · OneDrive · Outlook"]

    SPA --> R
    D1 --> R
    R --> MW --> AUTHZ --> ROUTES --> SVC
    SVC --> DB
    SVC --> FS
    SVC --> SEC
    SVC -. "HTTPS, hôtes figés" .-> EXT
    ROUTES -- "enfile un lot (idempotent)" --> DB
    W -- "réserve un travail" --> DB
    W --> SVC
    SVC --> PYM
    SVC --> TESS
    SVC --> EASY
    SVC --> CV
```

## 2. Architecture de déploiement Docker (`compose.v3.yaml`, projet `veriflowx-v3`)

```mermaid
flowchart TB
    Hote["Hôte Windows — navigateur"] -- "127.0.0.1:18082 (seul port publié)" --> NS

    subgraph NS["Espace réseau partagé « api » (boucle locale du conteneur)"]
        UI["ui<br/>serveur_local.py --ui spa<br/>0.0.0.0:18082 dans le conteneur"]
        API["api<br/>uvicorn 127.0.0.1:8000<br/>AUTH_ENABLED=true"]
        UI -- "http://127.0.0.1:8000" --> API
    end

    MIG["migrate (une fois)<br/>alembic upgrade head"]
    WK["worker<br/>ingestion_worker"]
    DB[("db — PostgreSQL 16<br/>port interne 5441, non publié")]

    API -- "réseau Docker veriflowx-v3_default" --> DB
    WK --> DB
    MIG --> DB

    V1[("volume pgdata")]
    V2[("volume uploads")]
    V3[("volume connector-secrets")]
    V4[("volume models<br/>EasyOCR (copié en lecture seule)")]
    DB --- V1
    API --- V2
    WK --- V2
    API --- V3
    API --- V4
    WK --- V4
```

Points de conception : l'interface partage l'espace réseau de l'API, de sorte que la garde « client en boucle locale » des routes locales reste **vraie** sans élargissement ; PostgreSQL n'est joignable que par les conteneurs du projet ; l'image est la surcouche `veriflowx-demo:p1-tesseract` (aucune dépendance lourde retéléchargée) ; la démonstration historique (port 18080, volumes `veriflowx-demo_*`) n'est jamais montée. **Limite** : le retour OAuth n'est pas relayé (l'API n'est pas publiée) ; les connexions OAuth réelles se font avec la pile locale de développement (port 18090).
