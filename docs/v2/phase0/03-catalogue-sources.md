# VeriFlow X 2.0 — Phase 0 — Livrable 3 : catalogue des API et jeux de données vérifiés

Vérifications faites le 2026-12-10 par des requêtes HTTP non authentifiées : API Hugging Face, API Kaggle (vue publique), API GitHub, documentation officielle.
Aucun compte, jeton ou OAuth n'a été utilisé.

## Niveaux de preuve

| Niveau | Sens |
|---|---|
| **V3 téléchargé** | Contenu récupéré et intégrité contrôlée (SHA-256). |
| **V2 métadonnées** | Métadonnées officielles lues (HTTP 200) : taille, licence, fichiers. Contenu non téléchargé. |
| **V1 documenté** | Doc officielle lue, mais l'accès exige un compte ou un jeton que nous n'avons pas utilisé. |
| **NV** | Non vérifié. |

## A. Jeux de données Batch

| Source | Ce qu'il contient | Accès / auth / licence | Annotations et pertinence | Intégration et taille | Niveau |
|---|---|---|---|---|---|
| **Invoice Extraction Benchmark v1**<br>`drew-ipp/invoice-extraction-benchmark` (HF), miroir de github.com/DrewKraken/invoice-extraction-benchmark | 181 documents : 113 PDF à couche texte, 53 JPEG (photos, manuscrits), 15 PNG (scans), 220 pages | HTTP public, sans auth.<br>Données CC-BY-4.0, code MIT.<br>Réalisé par l'éditeur InvoiceParser Pro : **benchmark non indépendant**. | Clé de réponse par document : fournisseur, n°, dates, devise, HT, taxe, TTC, lignes, `should_flag`.<br>**Factures** : forte pertinence.<br>Pas de BC ni de BL. | Facile.<br>37,3 Mo, révision figée `446bab0866…`. | **V3** (181/181 SHA-256 OK) |
| Copie `sudiptaigi/invoice-extraction-benchmark` | Même taille (37,4 Mo) et même liste de fichiers que l'original | Public | Doublon de l'IEB | Ne pas utiliser : préférer l'original. | V2 |
| **CORD-v2**<br>`naver-clova-ix/cord-v2` | Tickets de caisse indonésiens (format « 60.000 ») | Public, non restreint (non gated).<br>CC-BY-4.0. | `gt_parse` : menu, sous-total, total.<br>**Tickets, pas factures** : pertinence faible à moyenne, utile surtout pour la robustesse OCR photo. | Parquet de 2,3 Go en tout (split test 234 Mo).<br>Accès ligne par ligne via l'API datasets-server vérifié. | V2 (+1 ligne lue) |
| **High Quality Invoice Images for OCR**<br>Kaggle osamahosamabdellatif | Images de factures | **Compte et jeton Kaggle requis** pour télécharger : non vérifié.<br>Licence affichée : « Open Database, Contents: Database Contents ». | Pertinence factures : forte en apparence. | 2 388 507 343 octets.<br>Au-dessus du plafond de 50 Mo. | V2 (vue publique) |
| Miroir `Voxel51/high-quality-invoice-images-for-ocr` (HF) | 8 111 fichiers au format FiftyOne | Public, non restreint (non gated).<br>ODbL. | 1 489 échantillons annotés (`json_annotation`).<br>**Provenance contradictoire** : la fiche dit « synthetic », Kaggle dit « professionally scanned ». À clarifier avant tout usage. | 2,38 Go, au-dessus du plafond. | V2 |
| **DocILE**<br>Rossum, github rossumai/docile | Factures annotées : KILE (champs) et LIR (lignes) | Code MIT.<br>**Données derrière un jeton secret** obtenu sur docile.rossum.ai (`download_dataset.sh TOKEN …`).<br>Conditions d'usage des données **NV** : elles ne figurent pas dans le texte statique du site. | Très pertinent pour les factures (champs et lignes). | Grand volume, au-dessus du plafond.<br>Seuls des dérivés non officiels existent sur HF. | V1 |

## B. Sources Streaming

| Source | Réception et auth | Contraintes vérifiées | Recommandation | Niveau |
|---|---|---|---|---|
| **MinIO** (notifications de bucket S3) | Notifications vers AMQP, Kafka, MQTT, NATS, PostgreSQL, Redis ou Webhook (doc AIStor). | Le dépôt GitHub `minio/minio` est **archivé** (`archived: true`). Son README dit « THIS REPOSITORY IS NO LONGER MAINTAINED ».<br>L'édition communautaire est fournie en source seulement, sans binaires.<br>AGPL-3.0. | **À éviter comme dépendance neuve.**<br>Alternatives maintenues : SeaweedFS (Apache-2.0), Garage (AGPL-3.0), Versity Gateway (Apache-2.0). Toutes trois sont non archivées, avec un push en décembre 2026.<br>Leur support des notifications est **NV**. | V2 |
| **Google Drive API** | OAuth 2.0.<br>Push `changes.watch` : exige un webhook HTTPS **public** avec un certificat valide (pas auto-signé), et des canaux qui expirent.<br>Polling : `changes.getStartPageToken` puis `changes.list`. | Le push est incompatible avec l'API locale 127.0.0.1. | **Polling** avec jeton de page. | V1 |
| **Microsoft Graph** (OneDrive / SharePoint) | OAuth 2.0 (Entra ID).<br>Webhooks : point d'entrée HTTPS public, jeton de validation, expiration.<br>Delta : `driveItem/delta` avec `deltaLink`. | Le push exige une exposition publique. | **Polling delta**. | V1 |
| **Gmail API** (optionnel) | OAuth 2.0.<br>Push via Cloud Pub/Sub (projet GCP), `watch` à renouveler au moins tous les 7 jours.<br>Polling : `history.list` / `historyId`. | La doc recommande encore la synchronisation par polling.<br>Une boîte mail ramène un risque de pièces confidentielles. | Optionnel, en dernier. Polling. | V1 |
| **Dossier local surveillé** (proposition) | Système de fichiers, sans auth réseau. | Aucune dépendance cloud. | Premier connecteur Streaming recommandé : il sert à tester le moteur de jobs. | — |

## C. Modèle évalué hors environnement validé : PaddleOCR-VL-1.6

| Élément | Constat vérifié (fiche HF et config.json lues) |
|---|---|
| Dépôt | `PaddlePaddle/PaddleOCR-VL-1.6`, licence Apache-2.0, publié le 2026-05-28 |
| Taille | Environ 0,9 milliard de paramètres. `model.safetensors` pèse 1 917 Mo en bf16.<br>Architecture `PaddleOCRVLForConditionalGeneration` : texte 18 couches, h = 1024 ; vision 27 couches, patch 14. |
| Voie officielle | PaddlePaddle ≥ 3.2.1 avec `paddleocr[doc-parser]` ≥ 3.6.0, plus une version spéciale de safetensors.<br>L'exemple d'installation cible CUDA 12.6 ; une version CPU est renvoyée vers la page d'installation Paddle. |
| Voie serveur | Image Docker vLLM **`--gpus all` / nvidia-gpu** : impossible ici (pas de GPU NVIDIA). |
| Voie transformers | Exige `transformers` ≥ 5.0.0, **absent** du venv validé.<br>L'exemple bascule sur `cpu` sans CUDA.<br>Il est limité à la reconnaissance **par élément** (« OCR: », « Table Recognition: »…), sans analyse de page complète. |
| Voie GGUF | `PaddleOCR-VL-1.6-GGUF` : 935,8 Mo pour le gguf, plus 881,8 Mo pour le mmproj.<br>Exécution llama.cpp sur CPU : plausible, **NV**. |
| Versions voisines | 1.5 (compatible) et 1.8 (plus récente) existent sur HF.<br>La consigne vise la 1.6. |

Aucun téléchargement de poids ni installation n'a été fait (consigne Phase 0).
