# VeriFlow X 2.0 — Phase 0 — Livrable 1 : inventaire technique de la V1

Audit statique du dépôt, sans aucune réécriture, fait le 2026-12-10 sur le commit `bf3b95d`. Une grande partie du code V1 est **non commitée** : elle apparaît comme modifiée ou non suivie dans `git status`.

Légende de la colonne « Validé » :

| Code | Sens |
|---|---|
| **T** | Tests automatisés SQLite (suite pytest, 618 verts le 2026-12-10). |
| **PG** | Exécuté sur PostgreSQL réel, cluster de dev 45434, campagne P2 (43/43 lancée par l'utilisateur). |
| **E2E** | Parcours navigateur réel (Edge headless), SQLite seulement. |
| **B** | Mesuré par le benchmark de Phase 0. |
| — | Implémenté mais non validé au-delà de la lecture du code. |

## 1. API (FastAPI, préfixe `settings.API_PREFIX`)

| Routeur | Routes | Montage | Validé |
|---|---|---|---|
| health | `GET /health`, `GET /system/info` | toujours | T |
| documents | Upload `POST /`.<br>Liste et lecture `GET /`, `GET /{id}`.<br>`extract` (hybride), `fields`, `line-items`, `ocr` (forcé), `saved-fields`, `POST analyze-and-save`, `text` (natif), `download`. | toujours | T, PG (upload, analyse) |
| line_items (lecture) | `GET /{id}/line-items/saved` | toujours | T, PG |
| procurement (B1) | `GET procurement-lines` (BC / BL, lecture seule) | toujours | T, PG |
| invoices | `PATCH correct`, `POST approve`, `POST reject` | **seulement si** `APP_ENV=local` et `ENABLE_LOCAL_INVOICE_CORRECTIONS` | T, PG |
| line_items (écriture) | `save` | idem | T, PG |
| matching (B2/C1) | `POST preview` (lecture seule) | idem | T, PG |

Toutes les routes d'écriture et de rapprochement passent par `require_local_corrections`. Elle répond 404 à toute requête cross-origin, et il n'y a pas de CORS. Il n'existe **aucune authentification** : la sécurité repose sur l'écoute exclusive sur 127.0.0.1. C'est voulu en V1, et bloquant pour un Streaming multi-source exposé.

## 2. Services (15 fichiers, 3 223 lignes)

| Domaine | Fichiers | Comportement clé | Validé |
|---|---|---|---|
| Fichiers | `document_file_service` | Valide les PDF et les images, avec bornes de dimensions et de pixels. | T, B |
| Texte PDF | `pdf_extraction_service`, `hybrid_extraction_service` | PyMuPDF par page. Bascule en OCR si le texte fait moins de 50 caractères **et** que la page contient des images, ou si la page n'a aucun texte. | T, B |
| OCR | `ocr_service` | EasyOCR `Reader(["fr","en"], gpu=False)`, singleton protégé par verrou, `readtext(detail=0, paragraph=True)`. | T, B |
| Champs | `field_extraction_service` | Expressions régulières FR : n°, date, fournisseur, client, HT, TVA, TTC, devise EUR/MAD. Abstention (`None`) en cas d'ambiguïté, pas de float, contrôle HT + TVA = TTC. | T, B |
| Lignes (A1) | `line_item_extraction_service` | Lecture de mise en page native : colonnes, formats numériques, contrôles arithmétiques, statut `complete`/`partial`/`abstained`, 50 pages maximum. **PDF natif uniquement** : aucune lecture de lignes depuis l'OCR. | T, PG, B |
| Persistance (A2) | `invoice_line_item_service`, `invoice_persistence_service` | Enregistrement traçable des lignes et des champs. | T, PG |
| Corrections et validation | `invoice_correction_service`, `invoice_validation_service` | Corrections journalisées. Approbation et rejet explicites, avec événements. | T, PG |
| Achats (B1) | `procurement_extraction_service`, `matching_source_service` | Lignes de BC et de BL. | T, PG |
| Rapprochement (B2/C1) | `matching_service` | Rapprochement 3 voies en lecture seule. Instantané double lecture. **matched ≠ approved**. | T, PG (P2 : un instantané déchiré est détecté et bloqué) |

## 3. Données (SQLAlchemy 2.1, Alembic 1.20)

| Élément | Détail |
|---|---|
| Modèles | `document`, `extraction_result`, `invoice`, `invoice_item`, `invoice_correction`, `invoice_validation_event`. |
| `validation_status` | Seule source de l'approbation financière. |
| Migrations | Chaîne linéaire de 5 révisions : `48f96112a2c3` → `2cc824d53a8e` → `30fcb9a394b0` → `0957f1ca8158` → `7c2a91d4e5b3`.<br>Appliquées sur le cluster de dev 45434 (M1). Aucune migration n'a été appliquée en Phase 0. |
| Configuration | `check_settings` interdit les ports protégés (5432, 55432, 55433) ainsi que le port PG implicite, et vérifie la cible et le rôle imposés.<br>Pas de mot de passe dans l'URL en mode cible.<br>`hide_parameters=True`. |

## 4. Interface (D1)

L'interface est en HTML/CSS/JS sans build. Elle est servie par `frontend/serveur_local.py`, un relais same-origin qui :

- contrôle l'en-tête `Host` (421) et les en-têtes `Origin` / `Sec-Fetch-Site` (403) ;
- refuse les en-têtes `X-Forwarded-*` ;
- limite les routes à une liste fermée qui exclut approve, reject et correct ;
- applique une CSP stricte et un corps de requête de 11 Mo maximum.

Elle compte quatre écrans : tableau de bord, import, document et rapprochement.

Validation : **T** (53 tests serveur) et **E2E** (11/11 étapes, aucune erreur JS ni CSP, **SQLite seulement**). Mise à jour du 2026-12-11 : démonstration fonctionnelle sur PostgreSQL réalisée par l'utilisateur dans le navigateur (information de l'utilisateur, mise à jour du 2026-12-11). Il s'agit d'une démonstration, pas d'une campagne de tests : aucun test de production, de charge ou de sécurité n'a été réalisé, et aucun journal de cette démonstration n'a été versé aux preuves de la Phase 0.

Limites de l'interface :

- pas de traitement par lot ni de file d'attente ;
- pas de suivi de progression ;
- pas de multi-utilisateur ;
- l'interface ne peut ni approuver ni rejeter (c'est voulu).

## 5. Mécanismes de test

| Élément | Détail |
|---|---|
| Suite | 15 fichiers `tests/test_*.py` et `tests/conftest.py` : SQLite en mémoire, schéma BIGINT adapté pour l'autoincrément.<br>302 fonctions de test, 618 cas collectés (paramétrage). |
| Données de test | PDF construits en code dans `test_line_item_extraction.Builder` et `test_matching_b2`.<br>Aucune donnée réelle. |
| Hors dépôt | Outils `%LOCALAPPDATA%\VeriFlowX-Dev\outils`, dont la campagne P2 sur PG réel et `test_veriflow_dev.py`. |
| Non couvert | Exactitude OCR sur un corpus annoté.<br>Performance et mémoire.<br>Concurrence de charge au-delà du test de première analyse.<br>Documents non francophones. C'est ce que mesure le benchmark de Phase 0. |

## 6. Limites connues

| Limite | Origine |
|---|---|
| OCR-01 : le mode paragraphe perd le n° de facture et les parties ; le mode boîte confond « 4 » et « A ». Comportement actuel conservé par décision. | `docs/backlog.md` |
| Aucune extraction de lignes sur les documents OCR : A1 s'abstient avec `no_native_text`. | Code, confirmé par le benchmark |
| Devises reconnues par les champs : EUR et MAD seulement ; A1 reconnaît en plus USD et GBP. | Code |
| Traitement synchrone dans la requête HTTP : pas de file d'attente, pas de reprise, pas d'idempotence de job. | Code |
| `ai/` et `data/` sont vides. | Dépôt |
