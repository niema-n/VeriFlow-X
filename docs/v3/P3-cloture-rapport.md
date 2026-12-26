# P3 — Acquisition documentaire et connecteurs : rapport consolidé

**Clôture du développement de P3 : 2026-12-23. Verdict : GO avec réserves (réserve unique : aucune connexion réelle à Google ou Microsoft, reportée à P6).** Il ne reste **aucune tâche de développement P3**.
Périmètre respecté : P1 et P2 préservés (pipeline OpenCV, NO-GO scientifique du modèle neuronal), TEST/QUAL et bases existantes intacts, aucun entraînement, aucun téléchargement lourd, aucun accès cloud, aucune approbation financière automatique, ni commit ni push, P4 et P5 non commencés. **Tout ce qui touche un fournisseur a été testé avec des simulations (`httpx.MockTransport`) : aucun connecteur n'a été synchronisé pour de vrai.** Docker Desktop a été relancé et seul le conteneur isolé `veriflowx-p3-test-pg` (port 55460) a été démarré.

## 0. Verdicts par tâche (numérotation de la roadmap)

| Tâche | Verdict | Preuve exécutée |
|---|---|---|
| **P3.1–P3.6 Acquisition** (PDF/images, lots, dossiers surveillés, Hugging Face, webcam, MP4 ; métadonnées, provenance, déduplication, persistance, états asynchrones, erreurs) | **GO** | Réutilisation sans changement de logique : `test_ingestion_batches/jobs/worker/stream`, `test_external_ingestion` (Hugging Face inclus), `test_live_capture` ; nouveau parcours simulé de bout en bout (P3.13). Webcam physique : **reportée à P6** |
| **P3.7 Configuration et cycle de vie des connexions** | **GO** (simulé) | `test_connector_control` (21) ; état réel jamais « connecté » sans jeton |
| **P3.8 OAuth** (PKCE, `state` à usage unique et TTL, renouvellement avant expiration et après 401, jeton révoqué/absent/expiré, déconnexion, révocation) | **GO avec réserves** : mocks seulement ; Microsoft n'a pas de révocation distante (suppression locale, signalé `remote_revoked: null`) | idem + `test_p3_oauth_guided` (6) |
| **P3.9 Permissions minimales et filtrage** | **GO** | nouveau `test_scopes_are_read_only_and_minimal` (`drive.readonly`, `Files.Read`, `Mail.Read`, `offline_access`, aucun droit d'écriture) ; filtrage PDF/images et pièces jointes non incorporées : `test_external_ingestion` |
| **P3.10 Protection des secrets** | **GO** | nouveau `test_no_token_or_client_secret_reaches_the_logs_whatever_happens` (connexion, 429, 401, jeton expiré/révoqué, déconnexion : aucun jeton ni secret client dans les journaux) ; aucun secret dans les réponses API (test existant) |
| **P3.11 Synchronisation incrémentale et résilience** (curseur, pagination, reprise, 401/429/5xx, backoff borné, idempotence, concurrence, redémarrage, première synchronisation = ligne de base, traçabilité) | **GO** | `test_external_ingestion` (34, dont PostgreSQL : redémarrage, reprise, pollers concurrents, replay) ; `test_connector_control` ; ligne de base sans import historique vérifiée (aussi dans le nouveau parcours de bout en bout) |
| **P3.12 Synchronisation périodique configurable, désactivée par défaut** | **GO** (ajoutée dans ce lot) | voir §0.1 ; `test_p3_scheduler_and_hygiene` (8) |
| **P3.13 Qualification globale** | **GO avec réserves** (fournisseurs simulés) | `test_p3_end_to_end` ; smoke HTTP réel sur PostgreSQL isolé ; suite complète (§0.4) |

### 0.1 Ce qui a été ajouté dans ce lot (seul vrai défaut identifié : la synchronisation périodique n'existait pas)

- `ConnectorConfig.sync_interval_minutes` (NULL = désactivée) et migration `b5d7e2a91c44` (appliquée sur la base isolée `veriflow_p3_local`).
- Réglages `CONNECTOR_SCHEDULER_ENABLED` (**faux par défaut**) et `CONNECTOR_SCHEDULER_TICK_SECONDS` (60). **Double verrou** : rien ne tourne sans le réglage global **et** un intervalle de 15 à 1440 minutes sur le connecteur.
- Route `PUT /api/v1/connectors/{id}/schedule` ; l'état d'un connecteur expose `sync_interval_minutes` et `periodic_sync_active`.
- `connector_control_service.run_due` : exécute séquentiellement les connecteurs échus et connectés avec **la même garde de concurrence** que le déclenchement manuel (`begin_run`), historique `trigger = "scheduled"`, aucune nouvelle infrastructure (une tâche asyncio démarrée par l'application seulement si le réglage est vrai). Une exécution échouée compte dans l'intervalle : pas de martèlement d'un fournisseur en erreur. La boucle n'écrit dans les journaux que le **type** d'une exception.
- Contrat TypeScript : `sync_interval_minutes`, `periodic_sync_active`, `ScheduleRequest`, `routes.connectorSchedule` (types seulement ; `tsc` non exécutable ici, un test Python vérifie la correspondance des champs).

### 0.2 Preuves nouvelles
- **Parcours simulé de bout en bout** (`tests/test_p3_end_to_end.py`) : connecteur Google Drive simulé → 1re synchronisation (ligne de base, 0 document, 0 job) → 2e synchronisation (2 documents) → worker → OCR → extraction → 2 factures **« pending »** avec anomalies exposées (`customer` non fiable), `requires_review: true`, `financial_approval: false`, provenance `google_drive` → exports JSON et CSV (même nombre de lignes, filtre `approved` vide) ; aucun jeton dans les sorties.
- **API réelle** (uvicorn, PostgreSQL isolé, planificateur activé à 5 s) : création sans client OAuth → `connection: oauth_client_not_configured` ; intervalle 5 refusé (422), 30 accepté (`periodic_sync_active: true`) ; 12 s de planificateur : **0 exécution** (connecteur non connecté, rien n'est forcé) ; origine étrangère → 404 ; ligne de test supprimée, API arrêtée, port libre.
- Découverte écartée : la couverture 429/503/401/410/réseau/timeout, le redémarrage, la concurrence et la reprise existaient déjà et passent sur PostgreSQL ; je ne les ai pas réécrits.

### 0.3 Limites restantes (aucune n'est une tâche de développement P3)
1. Aucun échange réel avec Google, Microsoft, leurs consentements, quotas, formats de réponse, révocation et expiration réelles, pièces jointes d'une vraie boîte : **P6**.
2. Webcam physique et factures réelles : **P6**.
3. Une indisponibilité fournisseur supérieure à 3 s (`Retry-After`) n'est pas attendue : l'exécution échoue proprement (`provider_rate_limit`) et reprend à l'intervalle suivant, au lieu de dormir longtemps (choix de conception documenté, bornant le backoff).
4. Le planificateur est un seul processus (une instance de l'API locale) ; plusieurs instances sont protégées par `begin_run` mais non testées en concurrence.
5. Les extractions simulées signalent « customer » non fiable sur les PDF de test : comportement d'abstention attendu.

### 0.4 Tests exécutés
- Ciblés : 124 passés (contrats, connecteurs, planificateur, ingestion sur PostgreSQL isolé, assistant OAuth), puis `test_p3_end_to_end` (1).
- **Suite complète finale unique** avec la base PostgreSQL isolée : voir la ligne « Suite complète finale » en §0.5.

### 0.5 Suite complète finale
**982 passés, 0 ignoré, 0 échec** (11 min) : `tests/` en entier avec la base PostgreSQL isolée active (les 12 tests auparavant ignorés inclus) et les tests de scripts P2 (`test_live_capture` avec la matrice fonctionnelle, `test_p215_218`, `test_p212_guided`, `test_p212_campaign`). Une seule suite complète a été lancée dans ce lot.

## 0.6 Checklist des validations réelles reportées à P6 (aucune n'est lancée)
1. Créer les clients OAuth : `.\scripts\p3_oauth_guided.ps1 setup google` puis `setup microsoft` (étapes : `P3-oauth-configuration.md`).
2. Connexion réelle avec des comptes et dossiers **de test** : `connect google_drive`, `connect graph_drive`, `connect graph_mail`.
3. Première synchronisation (ligne de base), dépôt d'un document de test, seconde synchronisation : `created = 1` ; vérifier le filtrage (un `.txt` ignoré) et une pièce jointe PDF Outlook.
4. Vérifier le renouvellement (attendre l'expiration d'un jeton), la révocation (`disconnect`, puis refus d'accès côté fournisseur) et la gestion d'un 429 réel si rencontré.
5. Activer la synchronisation périodique sur un connecteur de test (`CONNECTOR_SCHEDULER_ENABLED=true` et `PUT …/schedule` à 15 minutes), vérifier une exécution `scheduled` puis la désactiver.
6. Campagne webcam physique : `.\scripts\v3_cv\p212_webcam_guided.ps1`.
7. Pilote de factures réelles et ≈ 150 négatives réelles (P2).

## 0.7 Contrats et dépendances pour le frontend P4 (non commencé)
- **Contrats prêts** (`frontend/contracts/veriflow-api.ts`) : exports JSON/CSV (`InvoiceExport`, provenance OCR), métadonnées de capture, `ConnectorState` (dont `connection`, `sync_interval_minutes`, `periodic_sync_active`), `SyncRun`, `ConnectorStats`, `ScheduleRequest`, routes `connectors`, `connectorConnect/Disconnect/Sync/Runs/Stats/Schedule`.
- **À traiter au démarrage de P4** : proxy `frontend/serveur_local.py` (liste blanche sans `/exports` ni `/connectors`) ; compilation `tsc` (pas de Node ici) ; URI de redirection OAuth joignable (API locale 18090 ou route proxifiée) ; démonstration Docker sans `CONNECTOR_SECRETS_DIR` ni volume de secrets ; état du planificateur à afficher.
- Critères d'acceptation P4 : voir §6.

---

# Détail de la phase (rapport du 2026-12-22, conservé)

## 1. Verdict P3 : **GO technique (testé avec fournisseurs simulés), connexion réelle EN ATTENTE de vos identifiants**

| Exigence | État | Preuve exécutée |
|---|---|---|
| 1. Upload, lots, dossiers surveillés, Hugging Face | Réutilisés sans modification de logique | 919 tests verts |
| 2. Pipeline webcam / MP4 | Finalisé (voir §2) | tests `test_live_capture` (11), vidéo e2e réelle |
| 3. Captures basse résolution | Mesuré puis intégré (voir §3) | `data/p3_capture_resolution/` |
| 4. Drive / OneDrive / Outlook | OAuth PKCE, renouvellement, révocation ajoutés ; synchronisation incrémentale, pagination, reprise, backoff, idempotence, filtrage PDF/images **réutilisés** | 21 tests `test_connector_control` + 34 `test_external_ingestion` (**fournisseurs simulés**) |
| 5. Routes de pilotage | Ajoutées (local uniquement) | `/api/v1/connectors…`, smoke HTTP réel sur PostgreSQL isolé |
| 6. PostgreSQL de test isolé | Créé | `veriflowx-p3-test-pg`, port 55460, volume `veriflowx-p3-test-pgdata`, bases `veriflow_p11_test` / `veriflow_p3_local` ; aucune base existante modifiée |
| 7. Les 12 tests ignorés | **Exécutés : 12/12 verts** ; suite complète **919 passés, 0 ignoré, 0 échec** (PostgreSQL isolé activé) | `pytest -rs` |
| 8. Accès OAuth réels | Préparés ; étapes exactes dans [P3-oauth-configuration.md](P3-oauth-configuration.md) | état réel `oauth_client_not_configured` |
| 9. Parcours complet | Exécuté avec OCR réel (voir §4) | `data/p3_full_path/p3-full-path.json` |
| 10. Contrats TypeScript | Mis à jour, sans React | `frontend/contracts/veriflow-api.ts`, `tests/test_ts_contracts.py` (4) |
| 11. Critères d'acceptation et dépendances P4 | Rédigés (voir §6) | ce document |

## 2. Pipeline webcam / MP4 (`scripts/v3_cv/live_capture.py`)
- **Résolution configurable** : `--width/--height` (webcam). **Vérification de la résolution négociée** : lue sur la première image reçue, pas sur la propriété demandée ; la réponse contient `negotiated_resolution {requested, actual, matched, warning}`. Un pilote qui refuse 1920×1080 et livre 640×480 est signalé.
- **Contrôle de résolution** : `estimated_dpi` et `low_resolution` par capture ; refus automatique (motif `resolution`) sous 90 DPI (`--min-dpi`), la capture manuelle (touche `s`) restant possible. Un refus de résolution ne « consomme » plus la déduplication (défaut corrigé en passant).
- Acquisition continue, détection et correction de perspective OpenCV, qualité (netteté, luminosité), déduplication, capture manuelle, publication `.ready` ou soumission au lot local : **inchangés** et toujours testés ; chaque capture porte `review_required=true`, `financial_approval=false`.
- Limite : la négociation n'est testée que par test unitaire de la fonction de rapport ; **aucune webcam physique n'a été utilisée** dans cette session.

## 3. Captures basse résolution : mesure et décision
Banc : 8 factures synthétiques V2 posées en perspective, filmées à 480p, 720p, 1080p et 1440p (page ≈ 87 % de la hauteur), redressées par OpenCV (42, 64, 97 et 129 DPI), agrandies ×1, 1,5, 2, 3 (et un facteur « auto ») puis lues par Tesseract (8 documents) et EasyOCR (3 documents, 720p et 1080p seulement : latence 5 à 48 s par page), champs notés avec les gardes P1.5.

| Résolution (DPI) | Tesseract ×1 → meilleur facteur | EasyOCR ×1 → ×1,5 | Valeurs fausses |
|---|---|---|---|
| 480p (43) | 0 → 0 | non mesuré | 0 |
| 720p (64) | 0 → 0,14 (×1,5/×2/×3) | 0 → 0 | **Tesseract agrandi : 7 à 29 % de champs faux** ; EasyOCR 0 |
| 1080p (97) | 0,61 → 0,77 (×1,5) / 0,80 (×3) | 0,14 → 0,57 | **0** |
| 1440p (129) | 0,86 → 0,86 | non mesuré | 0 |

**Décision (seule amélioration démontrée intégrée)** : refuser les captures automatiques < 90 DPI (aucun agrandissement ne les rend lisibles et il fabrique des valeurs fausses avec Tesseract) ; agrandir ×1,5 entre 90 et 120 DPI (la capture enregistrée porte `upscale_factor`) ; ne rien faire au-delà. ×2 et ×3 ne font pas mieux et coûtent 2 à 4 fois plus de temps. **Rien n'est ajouté ni complété** : un champ illisible reste une abstention.
Réserves : 8 documents synthétiques (3 pour EasyOCR), un seul gabarit de page, sensibilité forte au facteur exact (EasyOCR : ×1,5 donne 0,57 mais le facteur « auto » 1,55 donne 0,14, ce qui montre un effet fragile) ; l'intégration retient donc un facteur **fixe** ; à confirmer sur de vraies captures de caméra.

## 4. Parcours complet réel (OCR réel, aucune décision humaine)
MP4 synthétique → capture → `POST /batches` → worker → OCR → extraction → contrôles financiers → `pending` → export JSON/CSV (3 documents, 3 lignes CSV, **aucune approbation automatique**) :

| Entrée | Date | HT / TVA / TTC | N° facture | Fournisseur | Moteur | Revue |
|---|---|---|---|---|---|---|
| Capture 1440p (129 DPI) | juste | 38,00 / 7,60 / 45,60 (justes) | absent | absent | easyocr | requise |
| Capture 1080p (97 DPI, ×1,5) | absente | 38,00 / 7,60 / 45,60 (justes) | absent | absent | easyocr | requise |
| PDF natif | juste | juste | `F2026P0001` | juste | aucun (texte natif) | non requise par les gardes, statut `pending` |

Les captures donnent des montants exacts mais abstiennent sur numéro et fournisseur (limite connue d'EasyOCR en mode paragraphes, OCR-01) : la revue humaine reste le garde-fou. L'export expose la provenance (moteur, champs retenus). Limite : synthétique, un seul gabarit.

## 5. Connecteurs : ce qui est testé et ce qui ne l'est pas
**Testé avec simulation (httpx.MockTransport)** : PKCE S256 et état à usage unique/TTL ; échange de code ; refus d'un redirect non local ; hôtes OAuth figés ; jeton écrit atomiquement hors base ; renouvellement avant expiration et après un 401 ; jeton révoqué → `reauthorization_required` (puis 409 sur synchronisation) ; révocation Google distante et Microsoft locale seulement ; configuration invalide (identifiants, champs inconnus) ; synchronisation incrémentale (la première exécution pose la ligne de base sans importer l'existant), curseur durable, rien recréé à la relance ; échec amont classé (`provider_permission`) puis reprise ; synchronisation concurrente refusée, exécution abandonnée récupérée après 15 min ; **aucun jeton, secret client ni curseur dans aucune réponse API**.
**Testé sur HTTP réel** (uvicorn + PostgreSQL isolé) : migration, liste, création, refus `409` de connexion et de synchronisation sans client OAuth, 404 si l'origine est étrangère.
**Non testé / non réalisé** : toute interaction avec Google, Microsoft, les consentements, les quotas et les formats de réponse réels ; la révocation réelle ; l'expiration réelle des jetons ; les pièces jointes Outlook sur une vraie boîte. **Statut : « testé avec mocks », jamais « synchronisé ».**

Modifications du code existant : `external_ingestion.ProviderHTTP` appelle `after_refusal` si le fournisseur de jeton le propose (comportement inchangé pour un simple callable) ; ajouts : `models/connector.py`, migration `a3c0de517f21`, `oauth_service.py`, `connector_control_service.py`, `api/routes/connectors.py` (enregistré uniquement en mode local), réglage `CONNECTOR_SECRETS_DIR`.

## 6. Critères d'acceptation et dépendances de P4 (interface React ; non commencé)
**Dépendances satisfaites** : contrats TypeScript à jour ; routes de pilotage, d'export, de lots et de décision humaine stables ; états honnêtes (`connection`, `error_code`) ; revue humaine obligatoire.
**Dépendances à traiter au démarrage de P4** : (a) le proxy local `frontend/serveur_local.py` n'autorise ni `/exports` ni `/connectors` (liste blanche) ; (b) compiler les types avec `tsc` (aucun Node dans cet environnement) ; (c) le callback OAuth exige que l'API soit joignable sur l'URI de redirection déclarée (API locale `18090` ou route proxifiée) ; (d) identifiants OAuth réels pour tout test de bout en bout ; (e) la démonstration Docker n'a ni `CONNECTOR_SECRETS_DIR` ni volume de secrets.
**Critères d'acceptation P4** : 1) affichage de l'état réel de chaque connecteur (jamais « connecté » sans jeton) avec bouton connecter/déconnecter/synchroniser, historique, statistiques et codes d'erreur lisibles ; 2) aucune donnée secrète dans le DOM, les journaux ni les URLs (hors URL d'autorisation à usage unique) ; 3) file de revue : valeurs retenues (`withheld_fields`) visibles, comparaison avec l'image, correction puis décision humaine explicite ; aucune approbation automatique ; 4) prévisualisation de capture avec résolution négociée, DPI, rejets (`resolution`, `quality`, `duplicate`, `no_document`) et capture manuelle ; 5) export CSV/JSON avec statut et provenance ; 6) accessibilité clavier et états de chargement/erreur ; 7) tests e2e sur la pile Docker locale ; 8) aucune régression des 919 tests.

## 7. Blocages et décisions qui vous reviennent
1. **Identifiants OAuth** (Google Cloud, Microsoft Entra) : **reportés à P6** (checklist §0.6) ; sans eux, les connecteurs restent « testés avec mocks ».
2. Validation de la politique de capture (refus < 90 DPI, ×1,5 entre 90 et 120 DPI) sur de **vraies** captures caméra.
3. Décision de clôture de P3 avant tout démarrage de P4.
4. Rien d'autre n'est lancé : le conteneur `veriflowx-p3-test-pg` reste actif (arrêt : `docker stop veriflowx-p3-test-pg`) ; l'API locale que j'avais démarrée pour le smoke est arrêtée.

## 8. Fichiers
Créés : `backend/app/models/connector.py`, `backend/alembic/versions/a3c0de517f21_create_connector_control.py`, `backend/app/services/{oauth_service,connector_control_service}.py`, `backend/app/api/routes/connectors.py`, `tests/{test_connector_control,test_ts_contracts}.py`, `scripts/v3_cv/p3_capture_resolution.py`, `scripts/p3_full_path.py`, `scripts/p3_local_api.ps1`, `data/p3_capture_resolution/`, `data/p3_full_path/`, `docs/v3/{P3-oauth-configuration,P3-cloture-rapport}.md`, dossier de secrets vide `%LOCALAPPDATA%\VeriFlowX-Secrets\connectors\`.
Modifiés : `backend/app/main.py`, `backend/app/models/__init__.py`, `backend/app/core/config.py`, `backend/app/services/external_ingestion.py` (une ligne), `scripts/v3_cv/live_capture.py`, `scripts/v3_cv/test_live_capture.py`, `frontend/contracts/veriflow-api.ts` (types seulement), `VERIFLOW_X_ROADMAP_FINALE.md`.
