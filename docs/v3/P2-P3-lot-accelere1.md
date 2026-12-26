# VeriFlow X — Lot accéléré 1, P2 et P3

21 décembre 2026. Livraison locale fondée sur les composants P2.12 et les services d'ingestion déjà présents. Aucune lecture de TEST, aucun poids U-Net déployé, aucun téléchargement de modèle, aucune approbation automatique et aucun changement du backend documentaire V2. Les autres projets Docker sont restés actifs.

## État opérationnel

| Parcours | État | Preuve et limite |
| --- | --- | --- |
| Environnement OpenCV | **Opérationnel** | `.venv-p212` : OpenCV 5.1.0.95, NumPy 2.4.6 ; FFmpeg et WIN32UI présents. [Mise en service](P212bis-mise-en-service.md). |
| Outil P2.12 de corpus réel | **Opérationnel pour acquisition et préparation CVAT** | MP4 et webcam vérifiés ; corpus réel toujours vide. Capture humaine et annotation à effectuer selon [P2.12](P212-acquisition-annotation-reelle.md). |
| Capture produit P2/P3 | **Opérationnel localement** | [Module](../../scripts/v3_cv/live_capture.py) : webcam continue ou MP4, intervalle et quota, netteté/luminosité, dHash et délai antidoublon, détection et correction de perspective OpenCV, capture manuelle si nécessaire. Chaque PNG et son JSON portent SHA-256, coins éventuels, source, index, `review_required=true`, `financial_approval=false`. Aucun U-Net utilisé. |
| Vers OCR V2 | **Opérationnel via lot local** | Une capture PNG peut être soumise directement à `POST /api/v1/batches` avec clé d'idempotence dérivée du SHA-256, ou publiée atomiquement en `.png.ready` vers la surveillance de dossier existante. La démo locale API, DB, UI et worker est active sur `127.0.0.1:18080`. La commande locale a reçu deux fois le même `batch_id` sur une répétition (`replayed=true`). |
| OCR → extraction → contrôle financier → revue | **Vérifié avec une capture synthétique** | Lot `8dcc531d-38cd-4c14-bb26-936ed039aa0b` : HTTP 202, job `succeeded` en une tentative, document 16, facture 10. Résultat `financial_approval=false`, `requires_review=true`, `validation_status=pending`. Champs financiers illisibles laissés `null` ; aucune décision humaine simulée. Le traitement CPU a pris plus d'une minute. |
| U-Net P2.10 | **Expérimental, NO-GO** | Checkpoint et artefacts conservés ; aucune route ou capture produit ne le charge. [Qualification P2.10](P210-qualification-locale.md). |
| Google Drive, OneDrive, Outlook | **Connecteurs préparés ; activation bloquée par accès** | [Google Drive](../../backend/app/services/drive_connector.py) et [Microsoft Graph](../../backend/app/services/graph_connector.py) utilisent changements/delta et contrôle de portée. [Orchestrateur](../../backend/app/services/external_ingestion.py) : jeton lu depuis fichier externe et renouvelable, GET bornés, refus des redirections non autorisées, reprise, curseur durable après accusés, idempotence par ID/version, erreurs classées. Aucun jeton ou configuration isolée n'est disponible dans cette session ; aucune synchronisation réelle n'a été tentée. |
| Hugging Face | **Réutilisable, non relancé** | [Connecteur existant](../../backend/app/services/huggingface_connector.py) borné à un dataset, une révision et un quota autorisés. Pas de téléchargement en ce lot. |

## Démarrage local

La démonstration utilise les images Docker déjà présentes, sans build ni pull :

```powershell
docker compose --env-file .env.docker up -d --no-build --pull never
```

Interface et API proxifiée : `http://127.0.0.1:18080/`. Vérifier `http://127.0.0.1:18080/api/v1/health`. Le worker est séquentiel ; une file de captures n'entraîne aucune approbation. Ne pas lancer plusieurs processus OCR pour accélérer artificiellement les essais.

Capture continue avec aperçu et touche `s` pour forcer une capture manuelle, `q` pour quitter. **Depuis la qualification P2 ciblée, le mode manuel seul est recommandé pour les premières prises réelles** ; inspecter les PNG avant soumission OCR, car OpenCV peut capturer un écran clair :

```powershell
.\.venv-p212\Scripts\python.exe -m scripts.v3_cv.live_capture webcam --preview --manual-only --interval 1.5 --duration 60 --max-captures 10
```

MP4 existant, ou secours manuel depuis un PNG/JPG décodé par OpenCV :

```powershell
.\.venv-p212\Scripts\python.exe -m scripts.v3_cv.live_capture mp4 --video "C:\chemin\video.mp4" --interval 1.5 --max-captures 10 --submit --supplier "Fournisseur à vérifier"
.\.venv-p212\Scripts\python.exe -m scripts.v3_cv.live_capture manual --image "C:\chemin\capture.png" --submit --supplier "Fournisseur à vérifier"
```

Les captures sont enregistrées par défaut sous `%LOCALAPPDATA%\VeriFlowX-P2-product\captures`, hors du projet et de OneDrive. Les captures issues d'une scène sans quadrilatère doivent être faites avec `manual` ou la touche `s` ; elles restent à vérifier par une personne. Pour contrôler les images avant OCR, omettre `--submit`, puis soumettre chaque PNG retenu :

```powershell
.\.venv-p212\Scripts\python.exe -m scripts.v3_cv.live_capture submit --image "$env:LOCALAPPDATA\VeriFlowX-P2-product\captures\<id>.png" --supplier "Fournisseur à vérifier"
```

Alternative dossier surveillé : `publish --image <PNG> --inbox <dossier absolu hors projet et OneDrive>`. Le nom `.png.ready` est basé sur le SHA-256 ; une répétition renvoie `replayed=true`. Le [watcher existant](../../backend/app/services/ingestion_stream.py) et le [worker](../../backend/app/services/ingestion_worker.py) gèrent les fichiers stables, lots, reprises et statuts. Le watcher requiert une configuration PostgreSQL locale isolée sur l'hôte ; il n'a pas été lancé par le profil de démonstration Docker. La voie `--submit` est celle déjà vérifiée de bout en bout.

## Contrats frontend React

Le fichier [veriflow-api.ts](../../frontend/contracts/veriflow-api.ts) décrit les routes et états actuellement servis : `POST /api/v1/batches`, `GET /api/v1/batches/{id}`, `GET /api/v1/batches/{id}/items`, `GET /api/v1/stream/recent`, champs financiers sauvegardés et décisions humaines. Le frontend doit afficher les états `queued`, `running`, `retry_scheduled`, `failed`, `succeeded`, `attempts`, `error`, `document_id` et `requires_review`. Un `succeeded` signifie **extraction terminée**, jamais facture approuvée. Les routes de décision sont locales, explicitement humaines, avec motif obligatoire. Aucun frontend React n'existe encore dans le dépôt ; les types préparent son intégration sans modifier le backend.

## Connecteurs externes : activation quand les accès sont fournis

Les constructeurs existants attendent un JSON de portée, stocké **hors projet et hors OneDrive**, et un fichier de jeton OAuth renouvelé par un client autorisé. Exemples de forme, sans secrets : Google Drive `{"folder_id":"...","drive_id":null}` ; OneDrive `{"drive_id":"...","folder_id":"...","allowed_download_hosts":[]}` ; Outlook `{"mailbox_id":"...","folder_id":"..."}`. Une variable `VERIFLOW_ENV_FILE` doit pointer vers une configuration locale isolée, puis l'orchestrateur se lance par `python -m backend.app.services.external_ingestion <provider> <source_config.json> --token-file <token.txt> --supplier <nom> --poll 30`. Les fournisseurs pris en charge sont `google_drive`, `graph_drive`, `graph_mail` ; Hugging Face utilise son propre JSON de dataset/révision et ne fait pas de polling. Les scopes et permissions côté fournisseur doivent être accordés par le titulaire des comptes ; ne pas réutiliser des jetons d'autres projets. Les tests historiques des connecteurs et de leurs reprises n'ont pas été répétés sans accès réel.

## Tests ciblés et risques restants

- **9 tests** locaux réussis pour capture, déduplication, publication idempotente, soumission loopback simulée, manifestes et CVAT. Un MP4 synthétique DEV existant a confirmé détection, rectification et publication `.ready` sans toucher à TEST.
- Soumission réelle de la nouvelle commande `submit_local` : lot `af813ced-d094-4957-8713-ef5a12c1cb67`, premier appel `queued`, second appel même ID avec `replayed=true` et SHA-256 image `75f09a9db369cfd6bca15695796e175b777c402ec6b2203dfa0d595b2cfc9931`. Le job unique a fini `succeeded` en une tentative, document 17.
- Démo Docker lancée avec `--no-build --pull never`, DB/API/UI/worker sains. L'essai de lot synthétique a confirmé le passage jusqu'à la facture `pending` et l'abstention des champs financiers. La décision humaine n'a pas été déclenchée.
- Les connecteurs externes ne sont pas testés contre des comptes réels ; l'absence d'accès OAuth reste un blocage externe. Les vidéos réelles et l'annotation P2.12 restent à acquérir. La latence OCR CPU observée sur l'essai synthétique limite la cadence pratique de traitement ; plafonner `--max-captures` et suivre la file.

**Bilan :** capture et ingestion locale utilisables maintenant, U-Net conservé comme expérience, connecteurs externes prêts pour une activation contrôlée quand les accès propres à VeriFlow X seront disponibles.
