# Clôture P1 / P2 et préparation P3 — rapport consolidé

Date : 2026-12-22. **Le document maître `VERIFLOW_X_ROADMAP_FINALE.md` est introuvable** sur cette machine (dépôt, Bureau, Téléchargements, Documents, recherche sur le profil) : je n'ai donc pas pu mettre à jour votre version.
J'ai créé `VERIFLOW_X_ROADMAP_FINALE.md` à la racine du dépôt, **reconstitué à partir des rapports existants** ; si vous avez l'original, fusionnez-y la section « Statuts » ci-dessous.
Rien de lourd n'a été lancé : pas d'entraînement, pas de téléchargement lourd (la reconstruction complète de l'image Docker, ≈ 1,8 Go, a été **interrompue par moi**, voir A3), pas d'accès cloud, TEST scellé intact, ni commit ni push, frontend non touché.

## Lot A — Clôture P1 : **GO**

| Point | Résultat | Preuve |
|---|---|---|
| A1 Intégration effective | Hybride Tesseract/EasyOCR : sur l'image Docker finale, 6 PDF scannés → méthode `tesseract`, **3,9 s contre 96,5 s** en politique `easyocr` ; images toujours EasyOCR. Extracteur amélioré et exports : couverts par les tests (voir A4), routes enregistrées seulement en mode local | `data/p1_ocr/final/image-smoke-p1-tesseract.json` ; `tests/test_ocr_engine.py`, `test_extraction_generalisation.py`, `test_exports.py` |
| A2 Rapport de prétraitement | **Corrigé** : « jamais pire » était faux (auto : 0,161 → 0,166 en faible contraste) ; bénéfice qualifié de synthétique ; limites des métriques CORD ajoutées (CER pessimiste, « total retrouvé » optimiste, 30 tickets, écarts non significatifs) | `P1-7-a-10-finalisation.md` |
| A3 Docker | Le cache BuildKit d'origine n'existe plus : un `docker build` complet retélécharge torch/EasyOCR (≈ 1,8 Go) → **interrompu, à autoriser**. Livré à la place : `Dockerfile` réordonné (Tesseract et `OCR_ENGINE_POLICY` **après** `pip install`, pour que les futures reconstructions réutilisent le cache) et `Dockerfile.overlay-tesseract` (surcouche de 31 Mo sur `veriflowx-demo:local` + code backend courant). Image `veriflowx-demo:p1-tesseract` (2,77 Go) construite, vérifiée : Tesseract 5.5.0, langues fra/eng/osd, politique `hybrid`. **`veriflowx-demo:local` et les conteneurs de démo en cours n'ont pas été modifiés** | `docker images`, smoke ci-dessus |
| A4 Tests ignorés | Les 12 sont tous « PostgreSQL isolé P1.1 non autorisé/configuré » (ingestion : jobs, lots, flux, worker, connecteurs ; concurrence `SKIP LOCKED`). Justifiés : exigent une base PostgreSQL isolée, interdite par la règle de séparation des projets ; non exécutés donc **non qualifiés**. Un 13e test est ignoré seulement si le corpus V2 local est absent | `pytest -rs` : 882 passés, 12 ignorés (avant ajout des tests vidéo) |
| A5 Prétraitement | **Désactivé par défaut**, module non appelé par les services | code inchangé |

## Lot B — Clôture P2.15–P2.18

**Validation technique** (ce qui fonctionne) et **limites scientifiques** (ce qui n'est pas démontré) sont séparées.

### B1. Ressources Colab réellement disponibles
Seuls les **résultats P2.14** (déjà exploités) existent. **Aucun résultat, checkpoint ou ONNX de la campagne P2.15 n'est présent** (ni sur le Bureau, ni dans les Téléchargements, ni dans `VeriFlowX-P215`, qui ne contient que l'entrée). P2.15 reste donc **non exécutée** ; la porte P2.17 n'a pas de qualification et P2.18 répond `opencv_manual_confirmation` (`python -m scripts.v3_cv.p218_integration_gate`, raison « no P2.17 qualification yet »). Je n'ai pas relancé d'entraînement.

### B2. ONNX CPU (P2.16, mesuré sur le candidat P2.14 figé)
512 INT8 statique : latence médiane 0,093 s / p95 0,124 s, IoU VAL 0,874 (−0,013), rappel 0,960 (−0,007), modèle 1,9 Mo ; 384 et 256 sans réentraînement coûtent 0,055 et 0,22 d'IoU. Aucune nouvelle mesure : les résultats de `p216-cpu-optimisation.json` suffisent. **Limite** : latence instable d'une session à l'autre (0,166 s contre 0,294 s en P2.14), donc le verdict de latence P2.14 reste à réviser sous le protocole à trois répétitions de P2.17, pas à effacer. Seuils inchangés (150/300 ms).

### B3. Décision modèle neuronal : **NO-GO maintenu**
Candidat P2.14 NO-GO (fond encombré, contours, distracteurs, faux positifs) ; aucun nouveau candidat ; seuils non modifiés. **Solution opérationnelle : OpenCV avec correction de perspective et confirmation humaine, capture manuelle en secours** (contrat P2.18). Un GO opérationnel exigerait ≈ 150 négatives réelles et un pilote de factures réelles.

### B4. Pipeline MP4/webcam : **GO technique, avec limites**
Chaîne existante réutilisée (`live_capture.py`) et vérifiée de bout en bout sur une **vidéo synthétique reproductible** (187 images, 1920×1080, 15 fps, facture V2 en perspective) :

| Étape | Résultat |
|---|---|
| Sélection / qualité | 2 images floues ou sombres rejetées (`quality`) |
| Déduplication | 7 doublons rejetés ; 1 capture retenue |
| Absence de document | 3 rejetées (`no_document`) |
| Perspective | corrigée par OpenCV (aucun U-Net) |
| Revue humaine | `review_required=true`, `financial_approval=false` sur chaque capture |
| Capture manuelle | conservée (image complète, test existant) |
| OCR + contrôles financiers | EasyOCR : champs non fiables → **abstention** (garde P1.5), warnings explicites ; aucune valeur inventée |

**Constat important, nouveau** : la capture rectifiée ne fait que 799×938 px (≈ 97 DPI équivalents). À cette résolution **aucun champ n'est extrait** ; un agrandissement ×3 permet à Tesseract (conteneur) de lire **n° de facture et date**, pas encore fournisseur ni montants (`data/p2_product_captures/tesseract-capture.json`). Conséquence : la qualité de l'OCR sur captures dépend de la **distance caméra** (la page doit occuper la frame). J'ai ajouté aux métadonnées de capture `estimated_dpi` et `low_resolution` (< 120 DPI), indicateurs pour l'opérateur, sans décision automatique. Non fait : agrandissement automatique avant OCR (à mesurer sur captures réelles avant de l'ajouter). **Limite scientifique** : scène synthétique, une facture, aucune vidéo réelle ; la déduplication par hachage de l'image entière a fusionné deux poses légèrement différentes (comportement prudent, non qualifié sur vidéo réelle).

### B5. Tests exécutés
- Suite complète `tests/` : **882 passés, 12 ignorés** (PostgreSQL isolé).
- Ciblés après modifications : **123 passés** (capture dont le nouveau test vidéo de bout en bout, vidéo, P2.13–P2.18, qualification IA P2.12, prétraitement, moteur OCR, exports, extraction).

## Lot C — Préparation P3

**Déjà en place (ne pas refaire)** : connecteurs Google Drive (changes), OneDrive (delta) et Outlook (`GraphMail`), orchestrateur `external_ingestion.py` (jeton lu depuis un fichier externe renouvelable, GET bornés, redirections non autorisées refusées, curseur durable, idempotence par ID/version, erreurs classées), surveillance de dossier, lots, worker, export CSV/JSON. Contrats API frontend : `frontend/contracts/veriflow-api.ts`.

**Vérifications** : `tests/test_external_ingestion.py` : 34 passés, 5 ignorés (PostgreSQL isolé) ; aucune synchronisation réelle, aucun jeton lu (aucun accès cloud tenté).

**Manques P3 identifiés (à planifier)** :
1. **Accès OAuth/portées réels** fournis par vous (jeton + JSON de portée hors projet et hors OneDrive) : *blocage externe*.
2. **Base PostgreSQL isolée** pour exécuter les 12 tests ignorés (concurrence des poseurs, reprise, curseurs) avant toute activation.
3. **Contrôle des connecteurs** : aucun parcours API/UI ; seule la CLI (`external_ingestion.main`) existe ; `connector_status` du contrat vaut toujours `"unknown"`.
4. **Contrat frontend incomplet** : aucune route d'export (`/api/v1/exports/invoices.{json,csv}`) ni état de provenance OCR dans `veriflow-api.ts` — à ajouter **au démarrage du frontend**, pas avant.
5. Plan de test d'intégration par fournisseur sur compte de test dédié (Drive, OneDrive, Outlook : pièces jointes, taille, types), jamais sur des comptes réels sans autorisation.
6. Reconstruction complète de l'image avec cache (A3) à autoriser.

## Décisions nécessitant votre autorisation
1. Reconstruction Docker complète (≈ 1,8 Go) ou adoption de la surcouche `p1-tesseract`.
2. Campagne Colab P2.15 (cellule `AUTH_PROGRESSIVE`) pour obtenir enfin des résultats ; rapporter ensuite les fichiers.
3. Option `OCR_PREPROCESS=auto` et agrandissement automatique des captures (à mesurer d'abord).
4. Mise à disposition d'une base PostgreSQL isolée, et des accès OAuth pour P3.
5. Démarrage du frontend : seulement après votre confirmation de clôture P1/P2.

## Fichiers
Créés : ce rapport, `VERIFLOW_X_ROADMAP_FINALE.md`, `Dockerfile.overlay-tesseract`, `scripts/v3_cv/p2_video_e2e.py`, `data/p2_product_captures/{video-e2e-report,tesseract-capture}.json`, `data/p1_ocr/final/image-smoke-p1-tesseract.json`.
Modifiés : `Dockerfile` (ordre des couches), `scripts/v3_cv/live_capture.py` (`estimated_dpi`, `low_resolution`), `scripts/v3_cv/test_live_capture.py` (test de bout en bout), `docs/v3/P1-7-a-10-finalisation.md` (corrections).
