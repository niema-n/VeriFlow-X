# Flux de sécurité et RBAC

## 1. Chaîne de contrôle d'une requête (`authorize`, `backend/app/security/deps.py`)

```mermaid
flowchart TD
    A["Requête vers /api/v1/…"] --> B{"Route classée<br/>dans rbac.RULES ?"}
    B -- "non" --> X1["403 + audit access.unclassified_route<br/>(fermé par défaut)"]
    B -- "oui : PUBLIC (health, ready, login)" --> OK0["Traitée sans session"]
    B -- "oui" --> C{"Cookie vfx_session valide ?<br/>non révoqué · < 8 h · activité < 30 min · compte actif"}
    C -- "non" --> X2["401"]
    C -- "oui" --> D{"Méthode qui modifie l'état ?"}
    D -- "oui" --> E{"Origin = Host<br/>et X-CSRF-Token = jeton de CETTE session ?"}
    E -- "non" --> X3["403 + audit access.csrf_refused"]
    E -- "oui" --> F
    D -- "non" --> F{"Mot de passe provisoire ?"}
    F -- "oui (hors /auth/me, /auth/logout, /auth/password)" --> X4["403 : changement obligatoire"]
    F -- "non" --> G{"Rôle possède la permission ?"}
    G -- "non" --> X5["403 + audit access.denied"]
    G -- "oui" --> H{"Route coûteuse ?<br/>(import, OCR forcé, capture)"}
    H -- "au-delà de 60 / min / compte" --> X6["429 + audit access.rate_limited"]
    H -- "non ou dans la limite" --> I["Audit si accès sensible (export, téléchargement, import…)"] --> OK["Exécution de la route<br/>l'identité du principal alimente corrected_by / decided_by"]
```

## 2. Cycle de vie d'une session

```mermaid
stateDiagram-v2
    [*] --> Active: login réussi (jeton 256 bits ; seul SHA-256 stocké)
    Active --> Active: requête (last_seen mis à jour ≤ toutes les 30 s)
    Active --> Revoquee: déconnexion · changement de mot de passe (autres sessions)<br/>désactivation · changement de rôle · révocation par l'administrateur
    Active --> Expiree: inactivité > 30 min ou durée > 8 h
    Revoquee --> [*]
    Expiree --> [*]
    [*] --> Verrouille: 5 échecs en 15 min → compte verrouillé 15 min (même avec le bon mot de passe)
    Verrouille --> [*]: fin du verrou, ou réinitialisation par l'administrateur
```

## 3. Matrice de rôles

| Permission | admin | operator | validator | auditor |
|---|:-:|:-:|:-:|:-:|
| `documents:read`, `invoices:read` | ✔ | ✔ | ✔ | ✔ |
| `documents:write`, `documents:ocr`, `captures:use` | — | ✔ | — | — |
| `invoices:correct` | — | ✔ | ✔ | — |
| `invoices:decide` (approuver / rejeter) | — | — | ✔ | — |
| `exports:read` | ✔ | — | ✔ | ✔ |
| `matching:use` | — | ✔ | ✔ | — |
| `connectors:read` | ✔ | ✔ | ✔ | ✔ |
| `connectors:sync` | ✔ | ✔ | — | — |
| `connectors:manage` | ✔ | — | — | — |
| `users:manage` | ✔ | — | — | — |
| `audit:read`, `system:read` | ✔ | — | — | ✔ |

## 4. Protection des secrets et de l'audit

```mermaid
flowchart LR
    subgraph Base["PostgreSQL"]
        U["users : hash scrypt + sel"]
        S["auth_sessions : SHA-256 du jeton"]
        AE["audit_events : ajout seul<br/>chaîne de hachage + déclencheurs"]
    end
    subgraph Hors["Hors base"]
        K["CONNECTOR_TOKEN_KEY (environnement) ou fichier de clé"]
        T["tokens/ID-connecteur.json<br/>enveloppe Fernet"]
        C["clients OAuth (clients/*.json)"]
    end
    K --> T
    NAV["Navigateur"] -. "ne reçoit jamais : jeton OAuth, secret client, hash, clé" .- Hors
    LOG["Journaux (uvicorn, audit)"] -- "filtre : token, secret, password, code, state masqués" --> LOG
```
