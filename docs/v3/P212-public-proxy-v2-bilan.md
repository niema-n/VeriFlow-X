# P2.12 — Enrichissement du corpus public : bilan du proxy v2

22 décembre 2026. Le [protocole initial P2.12](P212-acquisition-annotation-reelle.md), son manifeste vide `data/p212_real/manifest-v1.json`, le [proxy v1](P212-public-proxy-v1-bilan.md) et la [préparation v2](P212-public-proxy-v2-preparation.md) sont **inchangés**. Les documents SmartDoc sont des **pages imprimées non financières**, jamais des factures. Aucun entraînement, aucun accès à TEST, aucun seuil modifié, aucun changement du backend V2, aucun commit.

**Verdict : GO technique pour la revue humaine ; porte P2.13 = PENDING.** Aucun contrôle n'échoue ; huit contrôles attendent la revue humaine, le gel écrit de la géométrie d'entrée et la mesure sur VAL revu. P2.13 ne peut donc pas démarrer aujourd'hui, et P2.12 réel (factures) reste ouvert.

## 1. Téléchargement vérifié

[`testDataset.tar.gz`](https://zenodo.org/records/1230218), CC BY 4.0 : **1 516 923 675 octets**, MD5 `4b4c2e94fb1b8d9180d7ad07c4acffa5` identique à la valeur officielle, mesuré par le téléchargeur puis par `md5sum` ; SHA-256 `31345cef623673fa6324f939e70b6f001a0d3d0539b08dbe8b222f0bccdca640`. Zenodo a ralenti deux fois (de 2,5 Mo/s à moins de 100 Ko/s) : le téléchargeur reprend maintenant par requête `Range` et se reconnecte sous 400 Kio/s. L'archive est hors OneDrive (`%LOCALAPPDATA%\VeriFlowX-P212-public\`). Preuves : [download-evidence.json](../../data/p212_public_proxy_v2/download-evidence.json). Aucun membre de l'archive n'a de chemin absolu, de `..`, de lien ou de périphérique ; seuls les fichiers nécessaires ont été extraits dans un dossier neuf (GT des 150 vidéos, 66 vidéos retenues).

## 2. Inventaire ([smartdoc-inventory-v2.json](../../data/p212_public_proxy_v2/smartdoc-inventory-v2.json))

| Élément | Valeur |
| --- | --- |
| Vidéos | **150** (30 documents physiques × 5 fonds), XVID, 1920 × 1080 ; la page officielle annonce 120 clips, l'archive en contient 150 |
| Documents | 6 types × 5 : datasheet, letter, magazine, paper, patent, tax |
| Fonds | `background01` à `background05` (05 = bureau encombré : souris, tasse, stylos, autres feuilles) |
| Annotation | 24 889 frames, un quadrilatère `tl/tr/br/bl` par frame, **0 frame rejetée** ; aucun attribut de flou, lumière ou occultation |
| Acquisition | tablette tenue à la main, 8 à 29 images/s (cadence variable), 73 à 261 frames par vidéo |
| Condition de capture | décrites en prose (flou, perspective, lumière, occultation partielle) mais **non étiquetées** : aucune strate P2.12 n'est qualifiée sans revue humaine |

Cette archive est le « test set » du concours SmartDoc, sans rapport avec le TEST scellé de VeriFlow X.

## 3. Frames : protocole 2.1 gelé avant construction

[protocol-v2.1.json](../../data/p212_public_proxy_v2/protocol-v2.1.json) : 5 frames par vidéo retenue, une par tranche temporelle, choisies par éloignement maximal dans un descripteur (aire, perspective, angle, position, netteté, luminosité de la page), dédupliquées par empreinte différentielle 256 bits. 66 vidéos → **297 frames** sur 330 possibles ; 20 vidéos presque immobiles donnent 2 à 4 frames. Seules les frames choisies sont écrites ; les vidéos sont décodées en séquence, jamais exportées image par image.

Deux écarts au protocole proposé, **décidés sans voir aucun résultat de modèle** et consignés dans `amendments` : (1) l'archive a 5 fonds, pas 4 ; la règle devient 3 TRAIN / 1 VAL / 1 DEV ; (2) la première construction, avec une empreinte 64 bits comparée à tout le corpus, ne gardait que 109 frames car des pages différentes sur un même fond paraissaient identiques ; la déduplication est limitée au même document physique avec une empreinte 256 bits (première construction conservée : [positives-first-build.json](../../data/p212_public_proxy_v2/positives-first-build.json)).

## 4. Négatifs Open Images

Sélection déterministe (SHA-256), un cliché par auteur, masque d'objet source, **page Flickr consultée pour chaque image** : 73 candidats, **24 rejetés** (21 pages supprimées, 2 refus 403, 1 page sans CC BY 2.0), 49 confirmés CC BY 2.0. Les classes Moniteur et Télévision n'ont pas de masque dans la partition `validation` ; les écrans viennent de la classe Ordinateur portable. Un pré-tri visuel par planche contact ([negatives-prescreen.json](../../data/p212_public_proxy_v2/negatives-prescreen.json)) écarte 3 images (table de mixage, traceur imprimant un plan, illustration d'interface), reclasse 6 images de portable sans écran visible (claviers) en `negative_other_distractor` et 6 écrans allumés en `negative_screen_light`, et signale 5 photos avec pages imprimées visibles. **46 négatifs** : 14 livres, 14 boîtes, 6 écrans allumés, 6 tablettes, 6 distracteurs hors strate ; 46 auteurs. Ce pré-tri est celui d'un agent ; l'acceptation reste humaine. Attributions individuelles : [attribution-v2.csv](../../data/p212_public_proxy_v2/attribution-v2.csv).

## 5. Masques

Positifs : rasterisation du quadrilatère officiel (convention v1). Sémantique : **étendue de la page, partie occultée comprise**, pas la seule surface visible ; l'occultation est cochée à la main dans CVAT. Négatifs : masque d'objet source conservé comme preuve, jamais comme masque de document. `validate` reconstruit les 297 masques depuis les coins, les masques d'objets depuis les archives officielles, contrôle chaque empreinte, chaque licence et l'absence de fuite : **valide** ([validation-v2.json](../../data/p212_public_proxy_v2/validation-v2.json)).

## 6. Partitions, indépendance, couverture

| | TRAIN | VAL | DEV |
| --- | ---: | ---: | ---: |
| Images (positives / négatives) | 269 (237 / 32) | 37 (30 / 7) | 37 (30 / 7) |
| Documents physiques | 18 | 6 | 6 |
| Vidéos | 54 | 6 | 6 |
| Fonds | 01, 02, 03 | 04 | 05 (encombré) |
| Auteurs de négatifs | 32 | 7 | 7 |
| Sources indépendantes (documents + auteurs) | 50 | 13 | 13 |
| Part des images / des positives | 78 % / 80 % | 11 % / 10 % | 11 % / 10 % |

Chaque type de document est présent dans les trois partitions ; chaque famille de négatifs (écran, livre, boîte, tablette) est présente dans les trois. **Équilibre** : proche de 80/10/10 et non 70/15/15, parce que VAL et DEV sont limités à un fond et un document par type. **Conséquences à connaître** : l'encombrement n'existe qu'en DEV (jamais vu à l'entraînement) ; la page occupe 6-25 % de l'image (médiane 10 % en TRAIN, 14 % en VAL, 13 % en DEV) ; 7 négatifs par partition ne permettent aucune conclusion sur les faux positifs.

**Strates P2.12** : `positive_reference` couverte (297 frames, mais sur 3 fonds seulement en TRAIN) ; `negative_screen_light`, `negative_book`, `negative_box`, `negative_tablet` couvertes en photos fixes ; `positive_blur`, `positive_low_light`, `positive_perspective`, `positive_clutter`, `positive_occlusion` n'ont que des **candidats automatiques** (perspective forte : 216 frames ; netteté ou luminosité dans les 20 % bas du corpus : 60 et 60 frames ; voir [coverage-v2.json](../../data/p212_public_proxy_v2/coverage-v2.json)), qualifiés seulement par les cases cochées en revue ; `negative_screen_dark` et `negative_empty` **non couvertes**. La clarté du « faible éclairage » est limitée : la luminosité moyenne des pages va de 135 à 204 sur 255.

## 7. CVAT et revue humaine

Authentification : un utilisateur technique **non administrateur** (groupe `user`) et un jeton de 8 h ont été créés dans le conteneur ; le jeton n'a transité que par une variable d'environnement, n'est écrit nulle part (Git, rapports, journaux), puis a été **révoqué**, supprimé du conteneur, et l'utilisateur désactivé. Les identifiants de vos comptes n'ont jamais été utilisés. Trois tâches importées et relues par l'API (images et polygones, écart de coins 0,0000 px) : [rapport](../../data/p212_public_proxy_v2/cvat-import-report.json).

| Tâche | Contenu | Lien |
| --- | --- | --- |
| 50 `P212-public-proxy-v2-DEV` | 37 images, 30 polygones | http://localhost:8088/tasks/50 |
| 51 `P212-public-proxy-v2-VAL` | 37 images, 30 polygones | http://localhost:8088/tasks/51 |
| 52 `P212-public-proxy-v2-TRAIN-sample` | 98 images (66 positives en échantillon stratifié + 32 négatifs), 66 polygones | http://localhost:8088/tasks/52 |

**Votre revue (≈ 1 h 30)** : les tâches appartiennent à un compte désactivé ; un compte **administrateur** CVAT les voit toutes (le seul compte présent est administrateur ; si vous n'avez pas son mot de passe, changez-le vous-même dans le conteneur, je ne le fais pas). Pour chaque image :
1. *Positive* : le polygone `document_page_extent` suit-il les quatre coins de la page entière, partie masquée comprise ? Sinon, déplacez les sommets. Cochez `visible_extent_correct`, puis `low_light`, `strong_perspective`, `blur`, `cluttered_background` si la condition est visible, et la case `occluded` si une partie est cachée.
2. *Négative* : aucun document imprimé cible visible ? Si oui, laissez l'image sans polygone. Sinon, dessinez un polygone `document_page_extent` et refusez-la. Les 5 images signalées (livres ouverts, partitions) sont à trancher.
3. Exportez chaque tâche : *Actions → Export annotations → CVAT for images 1.1*, sans les images.
4. Remplissez [review-template-v2.csv](../../data/p212_public_proxy_v2/review-template-v2.csv) : `review_status` (`accepted`/`rejected`), `reviewer_id`, `mask_accepted=yes` (positives), `document_absent=yes` (négatives). Obligatoires : tout DEV, tout VAL, tous les négatifs, 66 positives TRAIN (`review_required=yes`).
5. `python -m scripts.v3_cv.p212_public_review_qc_v2 DEV=dev.xml VAL=val.xml TRAIN=train.xml decisions.csv`, puis `p212_public_gate`.

Un seul relecteur : aucun IoU inter-annotateur n'est revendiqué.

## 8. Parité PyTorch / ONNX Runtime (terminée)

Mêmes tenseurs 512 × 512 (remplissage haut/gauche) envoyés aux deux moteurs, 343 images, CPU 2 fils, torch 2.15.0, onnxruntime 1.31.1, aucun masque lu. Seuil de P2.10 : 1e-3 sur les logits.

| Modèle | Écart max des logits | Médiane des écarts max | Désaccord binaire max | Images hors tolérance |
| --- | ---: | ---: | ---: | ---: |
| U-Net P2.8 | 5,4e-6 | 2,7e-6 | 3,8e-6 des pixels | 0 |
| U-Net P2.10 | 3,5e-4 | 2,7e-5 | 3,8e-6 des pixels | 0 |

ONNX n'explique donc pas les écarts de métriques. Les deux graphes restent à entrée fixe 512 × 512 ; l'équivalence exacte avec la voie rectangulaire de P2.10 nécessiterait un export dynamique (paquets `onnx` et `onnxscript` absents de l'environnement local, non installés). L'effet de géométrie PyTorch, mesuré sur ces 343 images : IoU moyen entre masques prédits remplissage et rectangulaire 0,96 (P2.8) et 0,90 (P2.10). [parity-v2.json](../../data/p212_public_proxy_v2/parity-v2.json).

## 9. Mesure préliminaire sur VAL non revu

Hors porte, sur quadrilatères officiels non revus, VAL seulement ([fichier](../../data/p212_public_proxy_v2/baseline-val-v2-PRELIMINARY-unreviewed.json)) : IoU U-Net P2.8 0,24-0,26, P2.10 0,21-0,23 selon la géométrie, rappel 0,66-0,90 ; OpenCV 0 sur les 30 positives alors que toutes les pages VAL dépassent 10 % de l'image : cause non étudiée (hypothèse : page blanche sur table claire, contours trop faibles pour Canny 40/120). La géométrie d'entrée ne change pas la conclusion pour un même modèle. DEV n'a été noté par aucune méthode ([ledger](../../data/p212_public_proxy_v2/dev-scoring-ledger.json)).

## 10. Protocole alternatif versionné et porte P2.13

[alt-protocol-v1.json](../../data/p212_public_proxy_v2/alt-protocol-v1.json) (1.0.0) fixe 14 contrôles A à E ; [`p212_public_gate`](../../scripts/v3_cv/p212_public_gate.py) en tire GO, NO-GO ou PENDING depuis les fichiers de preuve. Il n'autorise que des ablations sur données publiques : ni qualification produit, ni entraînement (P2.14 reste à autoriser), ni changement de seuil.

État ([gate-p213-v1.json](../../data/p212_public_proxy_v2/gate-p213-v1.json)) : **réussis** A1 archive, A2 manifeste, A3 droits, A4 règles gelées, B indépendance, D1 parité, E3 DEV intact. **En attente** C1-C4 (votre revue), D2 géométrie (à geler sur VAL revu, jamais DEV), E1 marge de progrès et E2 persistance de l'échec (mesure VAL revu, commande prête). Dès la revue faite : `p212_public_review_qc_v2` → `p212_baseline_val --review-xml` → `p212_public_gate`.

La stratégie d'entraînement, son budget GPU (5 h plafond, estimation à partir des 709 s mesurées en P2.10), ses critères d'arrêt et ses métriques sont dans [P213-strategie-entrainement.md](P213-strategie-entrainement.md).

## 11. Limites

SmartDoc : documents non financiers, une seule tablette, pages petites, XVID ; DEV avec un seul fond. Négatifs : photographies web, sans vidéo, sans écran éteint ni scène vide ; 7 par partition. Revue : un seul relecteur. Les 24 rejets de licence sont dus surtout à des pages Flickr supprimées. Le pré-tri visuel des négatifs est celui d'un agent.

## 12. Fichiers et commandes

Code : [p212_smartdoc_full.py](../../scripts/v3_cv/p212_smartdoc_full.py) (reprise), [p212_smartdoc_inventory.py](../../scripts/v3_cv/p212_smartdoc_inventory.py), [p212_public_v2.py](../../scripts/v3_cv/p212_public_v2.py), [p212_openimages_v2.py](../../scripts/v3_cv/p212_openimages_v2.py), [p212_cvat_import.py](../../scripts/v3_cv/p212_cvat_import.py), [p212_parity.py](../../scripts/v3_cv/p212_parity.py), [p212_baseline_val.py](../../scripts/v3_cv/p212_baseline_val.py), [p212_public_review_qc_v2.py](../../scripts/v3_cv/p212_public_review_qc_v2.py), [p212_public_gate.py](../../scripts/v3_cv/p212_public_gate.py). 27 tests ajoutés (36 avec les tests P2.12 existants), tous verts. Données lourdes (images, masques, archives) : `%LOCALAPPDATA%\VeriFlowX-P212-public\corpus-v2\` ; empreintes des métadonnées : [checksums.sha256](../../data/p212_public_proxy_v2/checksums.sha256).

```powershell
$py = "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe"   # torch + onnxruntime + opencv
& $py -m scripts.v3_cv.p212_public_v2 validate
& $py -m scripts.v3_cv.p212_public_gate
```
