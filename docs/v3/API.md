# API VeriFlow X — référence

Générée par `scripts/p6_gen_api_doc.py` depuis l'OpenAPI de l'application (`create_app(local=True)`) et la matrice de rôles `backend/app/security/rbac.py`. Préfixe : `/api/v1`. En développement, Swagger est disponible sur `/docs` (jamais en production).

## Authentification et conventions

- **Session** : `POST /auth/login` (`{"username","password"}`) pose deux cookies : `vfx_session` (HttpOnly, SameSite=Lax, jeton opaque) et `vfx_csrf`. Aucun jeton n'apparaît dans le corps des réponses.
- **CSRF** : toute requête autre que `GET` doit porter l'en-tête `X-CSRF-Token` = valeur du cookie `vfx_csrf`. Une origine étrangère (`Origin`, `Sec-Fetch-Site`) est refusée.
- **Codes** : `401` session absente/expirée · `403` permission insuffisante, CSRF/origine invalide, mot de passe provisoire à changer · `404` ressource absente ou route réservée au mode local · `409` conflit (modification concurrente, décision déjà prise, exécution déjà en cours) · `413` fichier trop volumineux · `415` format refusé · `422` données invalides ou approbation bloquée · `429` trop de tentatives ou de requêtes coûteuses (`Retry-After`).
- **Corrélation** : chaque réponse porte `X-Request-ID` (réutilisé dans le journal d'audit). Les envois de lots acceptent `Idempotency-Key`.
- **Routes locales** (`APP_ENV=local` et `ENABLE_LOCAL_INVOICE_CORRECTIONS=true`, client en boucle locale, même origine) : factures, exports, connecteurs, captures, rapprochement.
- Le relais same-origin (`frontend/serveur_local.py`) n'expose qu'une liste fermée de ces routes (`GET /docs`, `DELETE`, appel d'OCR forcé, retour OAuth… ne sont pas relayés).

## Rôles → permissions

| Rôle | Permissions |
|---|---|

| `admin` | `audit:read`, `connectors:manage`, `connectors:read`, `connectors:sync`, `documents:read`, `exports:read`, `invoices:read`, `system:read`, `users:manage` |
| `operator` | `captures:use`, `connectors:read`, `connectors:sync`, `documents:ocr`, `documents:read`, `documents:write`, `invoices:correct`, `invoices:read`, `matching:use` |
| `validator` | `connectors:read`, `documents:read`, `exports:read`, `invoices:correct`, `invoices:decide`, `invoices:read`, `matching:use` |
| `auditor` | `audit:read`, `connectors:read`, `documents:read`, `exports:read`, `invoices:read`, `system:read` |

## Audit

| Méthode | Chemin | Accès | Description | Autres codes |
|---|---|---|---|---|
| GET | `/audit/events` | `audit:read` (admin, auditor) | Lister les événements d'audit (les plus récents d'abord) | 422 |
| GET | `/audit/verify` | `audit:read` (admin, auditor) | Vérifier l'intégrité de la chaîne de hachage |  |

## Authentification

| Méthode | Chemin | Accès | Description | Autres codes |
|---|---|---|---|---|
| POST | `/auth/login` | public | Ouvrir une session | 422 |
| POST | `/auth/logout` | session valide | Fermer la session (révocation immédiate) |  |
| GET | `/auth/me` | session valide | Session courante |  |
| POST | `/auth/password` | session valide | Changer son mot de passe (révoque les autres sessions) | 422 |

## Captures (local)

| Méthode | Chemin | Accès | Description | Autres codes |
|---|---|---|---|---|
| POST | `/captures/analyze` | `captures:use` (operator) | Détecter le document, mesurer la qualité et la résolution d'une image | 422 |
| POST | `/captures/rectify` | `captures:use` (operator) | Redresser l'image selon quatre coins confirmés par l'opérateur | 422 |
| POST | `/captures/video` | `captures:use` (operator) | Sélectionner des captures dans un MP4 (qualité, résolution, déduplication) | 422 |

## Connecteurs externes

| Méthode | Chemin | Accès | Description | Autres codes |
|---|---|---|---|---|
| GET | `/connectors` | `connectors:read` (admin, operator, validator, auditor) | Lister les connecteurs et leur état réel |  |
| POST | `/connectors` | `connectors:manage` (admin) | Configurer un connecteur (sans secret) | 201, 422 |
| GET | `/connectors/oauth/callback` | session liée à l'état OAuth | Retour OAuth (navigateur, boucle locale) | 422 |
| GET | `/connectors/{connector_id}` | `connectors:read` (admin, operator, validator, auditor) | État réel d'un connecteur | 422 |
| POST | `/connectors/{connector_id}/connect` | `connectors:manage` (admin) | Démarrer l'autorisation OAuth (PKCE) | 422 |
| POST | `/connectors/{connector_id}/disconnect` | `connectors:manage` (admin) | Révoquer l'accès et supprimer le jeton local | 422 |
| GET | `/connectors/{connector_id}/runs` | `connectors:read` (admin, operator, validator, auditor) | Historique des synchronisations | 422 |
| PUT | `/connectors/{connector_id}/schedule` | `connectors:manage` (admin) | Configurer la synchronisation périodique (désactivée par défaut) | 422 |
| GET | `/connectors/{connector_id}/stats` | `connectors:read` (admin, operator, validator, auditor) | Statistiques et codes d'erreur | 422 |
| POST | `/connectors/{connector_id}/sync` | `connectors:sync` (admin, operator) | Déclencher une synchronisation incrémentale bornée | 202, 422 |

## Corrections locales

| Méthode | Chemin | Accès | Description | Autres codes |
|---|---|---|---|---|
| GET | `/invoices` | `invoices:read` (admin, operator, validator, auditor) | Lister les factures structurées (flux de lecture de l'interface ; l'export téléchargeable est /exports, audité) | 422 |
| POST | `/invoices/{invoice_id}/approve` | `invoices:decide` (validator) | Approuver une facture pending (local uniquement) | 404, 409, 422, 500 |
| PATCH | `/invoices/{invoice_id}/correct` | `invoices:correct` (operator, validator) | Corriger une facture pending (développement local uniquement) | 404, 409, 422, 500 |
| POST | `/invoices/{invoice_id}/reject` | `invoices:decide` (validator) | Rejeter une facture pending avec motif (local uniquement) | 404, 409, 422, 500 |

## Documents

| Méthode | Chemin | Accès | Description | Autres codes |
|---|---|---|---|---|
| GET | `/documents/` | `documents:read` (admin, operator, validator, auditor) | List Documents |  |
| POST | `/documents/` | `documents:write` (operator) | Create Document | 201, 422 |
| POST | `/documents/upload` | `documents:write` (operator) | Importer un PDF, JPG, JPEG ou PNG (10 Mo maximum) | 201, 400, 413, 422, 500 |
| GET | `/documents/{document_id}` | `documents:read` (admin, operator, validator, auditor) | Get Document | 422 |
| POST | `/documents/{document_id}/analyze-and-save` | `documents:write` (operator) | Analyser une facture et sauvegarder ses données | 422 |
| GET | `/documents/{document_id}/download` | `documents:read` (admin, operator, validator, auditor) | Télécharger un PDF, JPG, JPEG ou PNG | 422 |
| GET | `/documents/{document_id}/extract` | `documents:read` (admin, operator, validator, auditor) | Extraction automatique PDF, JPG, JPEG et PNG | 422 |
| GET | `/documents/{document_id}/fields` | `documents:read` (admin, operator, validator, auditor) | Champs de facture depuis un PDF ou une image | 422 |
| GET | `/documents/{document_id}/line-items` | `documents:read` (admin, operator, validator, auditor) | Prévisualiser les lignes d'articles d'une facture PDF à texte natif (lecture seule) | 415, 422 |
| GET | `/documents/{document_id}/line-items/saved` | `documents:read` (admin, operator, validator, auditor) | Consulter les lignes de facture enregistrées | 422 |
| GET | `/documents/{document_id}/ocr` | `documents:ocr` (operator) | OCR forcé sur PDF, JPG, JPEG et PNG | 422 |
| GET | `/documents/{document_id}/procurement-lines` | `documents:read` (admin, operator, validator, auditor) | Prévisualiser un bon de commande ou de livraison PDF à texte natif (lecture seule) | 415, 422 |
| GET | `/documents/{document_id}/saved-fields` | `documents:read` (admin, operator, validator, auditor) | Consulter les données financières enregistrées | 422 |
| GET | `/documents/{document_id}/text` | `documents:read` (admin, operator, validator, auditor) | Texte natif des PDF uniquement (sans OCR) | 422 |

## Export (local)

| Méthode | Chemin | Accès | Description | Autres codes |
|---|---|---|---|---|
| GET | `/exports/invoices.csv` | `exports:read` (admin, validator, auditor) | Export CSV des factures structurées (formules neutralisées) | 422 |
| GET | `/exports/invoices.json` | `exports:read` (admin, validator, auditor) | Export JSON des factures structurées | 422 |

## Lots d'ingestion

| Méthode | Chemin | Accès | Description | Autres codes |
|---|---|---|---|---|
| POST | `/batches` | `documents:write` (operator) | Accepter un lot de PDF, JPG, JPEG ou PNG | 202, 422 |
| GET | `/batches/{batch_id}` | `documents:read` (admin, operator, validator, auditor) | Consulter l'état d'un lot | 422 |
| GET | `/batches/{batch_id}/items` | `documents:read` (admin, operator, validator, auditor) | Lister les éléments d'un lot | 422 |

## Rapprochement (local, lecture seule)

| Méthode | Chemin | Accès | Description | Autres codes |
|---|---|---|---|---|
| POST | `/matching/preview` | `matching:use` (operator, validator) | Prévisualiser le rapprochement facture / commande / livraisons (local, sans écriture ni décision) | 404, 415, 422 |

## Streaming local

| Méthode | Chemin | Accès | Description | Autres codes |
|---|---|---|---|---|
| GET | `/stream/recent` | `documents:read` (admin, operator, validator, auditor) | Consulter les dernières réceptions locales | 422 |

## System

| Méthode | Chemin | Accès | Description | Autres codes |
|---|---|---|---|---|
| GET | `/health` | public | Health Check |  |
| GET | `/health/ready` | public | Disponibilité : la base répond (sans détail pour un appelant anonyme) |  |
| GET | `/system/info` | `system:read` (admin, auditor) | System Info |  |
| GET | `/system/metrics` | `system:read` (admin, auditor) | Métriques de requêtes du processus API (comptes, p50 et p95 par route) |  |
| GET | `/system/status` | `system:read` (admin, auditor) | État réel : API, base, migrations, worker, planificateur, file d'attente |  |

## Utilisateurs (admin)

| Méthode | Chemin | Accès | Description | Autres codes |
|---|---|---|---|---|
| GET | `/users` | `users:manage` (admin) | Lister les comptes |  |
| POST | `/users` | `users:manage` (admin) | Créer un compte (mot de passe provisoire à changer à la première connexion) | 201, 422 |
| PATCH | `/users/{user_id}` | `users:manage` (admin) | Changer le rôle ou activer/désactiver un compte | 422 |
| POST | `/users/{user_id}/reset-password` | `users:manage` (admin) | Définir un mot de passe provisoire (révoque les sessions, débloque le compte) | 422 |
| POST | `/users/{user_id}/revoke-sessions` | `users:manage` (admin) | Révoquer toutes les sessions d'un compte | 422 |

## Écritures locales

| Méthode | Chemin | Accès | Description | Autres codes |
|---|---|---|---|---|
| POST | `/documents/{document_id}/line-items/save` | `documents:write` (operator) | Enregistrer les lignes extraites d'une facture (local uniquement, pas une approbation) | 201, 404, 409, 415, 422, 500 |

Total : **55 opérations**, toutes classées dans `rbac.RULES` (une route non classée est refusée, test `test_every_route_is_classified_and_none_is_left_open`).
