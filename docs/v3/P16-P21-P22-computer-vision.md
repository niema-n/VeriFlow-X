# P1.6, P2.1 et P2.2 — Qualification Computer Vision

20 décembre 2026. P1 est clos avec réserves. **NO-GO de P1.5 maintenu. NO-GO au fine-tuning SegFormer-B0 à ce stade. GO pour la préparation vidéo isolée.**

## P1.6 — Consolidation

| Expérimentation | Périmètre et résultat | Décision |
|---|---|---|
| PaddleOCR-VL-1.8 sur PaddlePaddle CPU | 0/2 images DEV terminées avant 300 s. Pic processus 6,4 Go. | NO-GO, échec de robustesse G7. |
| PaddleOCR-VL-1.8 GGUF avec llama.cpp | 2/3 images DEV terminées. 157 s et 248 s sur les réussites, 13/21 champs et 8/13 montants. | NO-GO au test de fumée. |
| EasyOCR + PyMuPDF + OpenCV + géométrie | 44 documents DEV, dont 18 images. Exactitude des champs sur images 31,0 % contre 15,9 % pour V2. Couverture 31,0 %, précision 100 %, F1 des lignes 0,162 sur 68 lignes d’images. 44/44 pages traitées, zéro faux financier, pic RSS 2,426 Go. | NO-GO de P1.5, échec G2, G3 et G4. |

Le lot DEV comporte 68 lignes d’images, sous l’effectif de 100 requis par G4. Les prototypes et mesures restent dans `scripts/v3_p14ter/`, les rapports sous `%LOCALAPPDATA%\VeriFlowX-P14ter\`, les artefacts des deux essais PaddleOCR-VL sous `%LOCALAPPDATA%\VeriFlowX-P14-eval\`. Le rapport détaillé [P1.4 ter](P14ter-document-ai-hybride.md) et les preuves de [P1.4/P1.4 bis](P1-qualification-document-ai.md) conservent leurs résultats. Le pipeline Document AI V2 dans `backend/app/services/` demeure la référence opérationnelle.

## P2.1 — SegFormer-B0

**Cible.** Segmenter le papier de la facture au niveau des pixels dans une frame, classe 1 « document » et classe 0 « fond ». Le texte, les tableaux et les champs restent hors du masque. Un masque binaire pourra fournir un contour puis quatre coins à la correction de perspective.

Le modèle [`nvidia/mit-b0`](https://huggingface.co/nvidia/mit-b0) fournit l’encodeur préentraîné sur ImageNet-1k, avec un fichier de poids de [14,4 Mo](https://huggingface.co/nvidia/mit-b0/blob/main/pytorch_model.bin). Le [SegFormer-B0 ADE20K](https://huggingface.co/nvidia/segformer-b0-finetuned-ade-512-512) contient aussi une tête de segmentation, 3,75 millions de paramètres et un fichier `model.safetensors` de [15 Mo](https://huggingface.co/nvidia/segformer-b0-finetuned-ade-512-512/tree/main). Ses 150 classes de scène ne correspondent pas à la classe documentaire binaire. Pour le fine-tuning, conserver l’encodeur B0 et initialiser une tête binaire à deux logits. La [documentation Transformers](https://huggingface.co/docs/transformers/main/model_doc/segformer) décrit l’API `SegformerForSemanticSegmentation`, le traitement des images et le redimensionnement des logits à la taille du masque.

**Licence.** La fiche Hugging Face indique `other` et renvoie à la [licence du dépôt officiel NVIDIA](https://github.com/NVlabs/SegFormer/blob/master/LICENSE). Cette licence limite l’usage à la recherche ou à l’évaluation non commerciale et encadre la redistribution. L’autorisation d’exploiter les poids fine-tunés dans VeriFlow X reste à établir avant toute adoption opérationnelle. Cette réserve suffit à bloquer le fine-tuning destiné au produit tant que le droit d’usage n’est pas clarifié.

**Dépendances et ressources.** PyTorch CPU et OpenCV sont déjà présents dans l’image d’évaluation locale. Transformers, `safetensors` et les poids SegFormer ne sont pas installés dans cette image. Le poste dispose d’un i7-1365U à 10 cœurs/12 fils et d’Intel Iris Xe, sans CUDA accessible. L’inférence CPU à 512 px doit être chronométrée. Le fine-tuning CPU est techniquement envisageable avec petits lots et accumulation de gradients, mais la durée reste inconnue. Pour une campagne itérative, prévoir un GPU CUDA avec au moins 8 Go de VRAM, 16 Go conseillés, 16 à 32 Go de RAM et une dizaine de Go d’espace pour jeux réduits, caches et checkpoints. Ces tailles sont des **budgets de préparation, non des mesures du modèle sur ce poste**. Verrouiller versions, révision et empreinte des poids avant toute expérience. [Modèle](https://huggingface.co/nvidia/segformer-b0-finetuned-ade-512-512), [API](https://huggingface.co/docs/transformers/main/model_doc/segformer)

**Données publiques.** [SmartDoc 2015 Challenge 1](https://github.com/jchazalon/smartdoc15-ch1-dataset) fournit des frames de vidéos et quatre coins de document par frame, ce qui permet de rasteriser un masque polygonal. Il faut vérifier les conditions d’utilisation du sous-jeu exact avant ingestion. [MIDV-500](https://arxiv.org/abs/1807.05786) fournit 500 clips de documents d’identité, avec des annotations géométriques, utile pour la robustesse vidéo mais éloigné des factures. [Doc3D](https://huggingface.co/datasets/StonyBrook-CVLab/doc3D-dataset) propose 100 000 rendus de documents déformés et des données de géométrie, sous licence MIT indiquée sur la fiche. Les annotations de [DocLayNet](https://arxiv.org/abs/2206.01062) portent sur la mise en page interne des pages et ne constituent pas des contours de papier sur fond de scène. Les factures synthétiques locales peuvent être compositées sur des fonds autorisés pour fournir des masques connus, avec une réserve de généralisation aux captures réelles.

**Annotation et partitions prévues.** Annoter le polygone visible du document dans les coordonnées de la frame source, puis rasteriser le masque à la résolution native. Marquer les cas « absence de facture », occultation forte, plusieurs documents et bord hors champ. Conserver l’identité de la facture, de la vidéo, de la scène, du fond et du générateur. Affecter chaque groupe complet à une seule partition pour empêcher le partage de frames voisines, d’une même facture ou d’un même rendu entre TRAIN, DEV et TEST. Dédupliquer par SHA-256 et vérifier les quasi-doublons par empreinte perceptuelle. Geler le manifeste et les masques TEST avant le premier essai. Réserver au moins 20 % des groupes et 100 frames documentaires à TEST, plus 50 frames sans document. Faire annoter en double au moins 10 % de DEV et arbitrer les divergences de contour de plus de 3 px à la résolution d’évaluation.

**Protocole et seuils prospectifs avant tout entraînement.** Évaluer les frames à 512 px sur le grand côté, puis ramener les prédictions à la taille d’origine pour les métriques. Rapporter les métriques par vidéo et macro-moyenne par groupe. IoU et Dice utilisent TP, FP, FN pixel. Le rappel est TP/(TP+FN). La précision des contours est la part des pixels du bord prédit à moins de 3 px du bord annoté, après normalisation à 512 px. Les frames sans document doivent produire un masque vide. La latence est mesurée à chaud sur CPU, un travailleur, médiane et p95 par frame. La RAM est le pic RSS du processus. Seuils proposés pour un GO expérimental après fine-tuning, à figer avant accès TEST.

| Critère | Seuil GO |
|---|---:|
| IoU macro sur les frames documentaires | ≥ 0,85 |
| Dice macro sur les frames documentaires | ≥ 0,92 |
| Rappel pixel macro | ≥ 0,95 |
| Précision des contours à 3 px | ≥ 0,90 |
| Fausse présence sur frames sans document | ≤ 2 % |
| Latence CPU médiane / p95 à 512 px | ≤ 150 / 300 ms |
| RAM processus au pic | ≤ 4 Go |
| Robustesse | ≥ 99 % de frames traitées sans erreur |

Ces seuils sont une proposition P2.1, distincte des seuils G1–G8 de P1 qui restent inchangés. **Décision avant fine-tuning : NO-GO aujourd’hui**, car licence des poids pour l’usage produit non clarifiée, corpus cible et partitions non constitués, dépendances et latence du modèle non vérifiées sur le poste. Cette décision ne repose sur aucune mesure de qualité SegFormer.

## P2.2 — Prototype vidéo isolé

Le module `scripts/v3_cv/video.py` lit un MP4 avec `cv2.VideoCapture(..., cv2.CAP_FFMPEG)`. L’image Docker locale indique FFmpeg actif dans la compilation OpenCV 5.1.0. L’échantillonnage combine un pas de frames, un intervalle minimal en secondes et un maximum de frames. L’index et le temps sont conservés. La netteté est la variance du Laplacien en niveaux de gris, la luminosité est la moyenne des pixels gris sur 0–255, et la stabilité est une estimation de translation par corrélation de phase sur 160 × 160 px, multipliée par la réponse de corrélation. Ces scores sont des mesures descriptives. Aucun seuil de sélection de frame n’a été qualifié.

Les interfaces `Segmenter`, `Tracker`, `Deduplicator` et `PerspectiveCorrector` définissent les entrées et sorties attendues pour la suite. Leur implémentation algorithmique et leur qualité restent à qualifier.

Le générateur `scripts/v3_cv/demo.py` crée un MP4 synthétique sans donnée sensible sous `%LOCALAPPDATA%\VeriFlowX-P22-video\`. Résultat du passage local sur 36 frames à 640 × 480 et 12 fps, six frames sélectionnées avec un pas de trois et un intervalle de 0,5 s.

| Mesure | Résultat |
|---|---:|
| Temps de lecture et mesure du clip | 0,075 s |
| Netteté médiane, variance Laplacien | 1 211,10 |
| Luminosité médiane, 0–255 | 127,58 |
| Stabilité médiane, 0–1 | 0,959 |
| SHA-256 du MP4 | `1302a022c28e94806d7b0e6010ba1ef76f21966d19f39a90323bbe792ca47e47` |

Le rapport frame par frame est conservé dans `video-report.json` à côté du MP4. Deux tests ciblés du lecteur vidéo passent. La démonstration confirme lecture, échantillonnage et mesure sur ce clip synthétique. La robustesse sur vidéos réelles, les changements de scène, le suivi et le redressement restent sans mesure.
