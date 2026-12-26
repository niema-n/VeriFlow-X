# P2.6 et P2.7 — Préparation U-Net MobileNetV3-Small

20 décembre 2026. **GO pour la préparation technique. NO-GO pour l'entraînement complet à ce stade.** Aucun poids ImageNet ni autre checkpoint préentraîné n'est utilisé.

## Modèle et licences

`scripts/v3_cv/unet.py` assemble un encodeur `torchvision.models.mobilenet_v3_small(weights=None)`, quatre étages de décodeur U-Net et une sortie binaire. Les paramètres de l'encodeur et du décodeur sont initialisés aléatoirement. Le prototype utilise le code Torchvision sous BSD-3, PyTorch et ses notices de composants, NumPy, OpenCV et psutil. Aucun composant `segmentation_models_pytorch` n'est requis dans l'implémentation finale. Les sources des factures, arrière-plans, écrans, livres et boîtes sont générées localement par code. Aucun dataset public ni poids ImageNet n'entre dans TRAIN. [Torchvision](https://github.com/pytorch/vision/blob/main/LICENSE), [PyTorch](https://github.com/pytorch/pytorch/blob/main/LICENSE), [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt), [OpenCV](https://github.com/opencv/opencv/blob/5.x/LICENSE), [psutil](https://github.com/giampaolo/psutil)

Pour l'export, ONNX porte Apache-2.0 et ONNX Runtime MIT. La chaîne binaire inclut des composants tiers dont les notices doivent être conservées au moment de la distribution. L'environnement local contient ONNX Runtime, mais pas le paquet `onnx` exigé par l'export. Le code d'export est préparé et son exécution reste à vérifier dans un environnement pourvu de cette dépendance. [ONNX](https://github.com/onnx/onnx/blob/main/LICENSE), [ONNX Runtime](https://github.com/Microsoft/onnxruntime/blob/main/LICENSE)

## Corpus TRAIN

`scripts/v3_cv/train_data.py` a créé 66 factures sources distinctes et **528 paires image/masque** à 640 × 480, réparties en onze scénarios de 48 frames chacun. Les sept scénarios positifs sont référence, perspective, faible lumière, reflet, flou de mouvement, occultation et fond encombré. Les quatre scénarios négatifs sont fond vide, écran, livre et boîte. Le masque exact est enregistré en PNG binaire. Le manifeste conserve source, partition, scénario, frame et SHA-256 des deux fichiers. La taille totale des images, masques et manifeste est de **109,9 Mo**. SHA-256 du manifeste `c3a9dc9892721f271225a2b143f101d94b8037aa6e06e22adb620e19e9917275`.

Chaque source TRAIN est affectée par le même hachage de partition que P2.5. Les 66 identifiants TRAIN sont distincts des 27 identifiants DEV du manifeste P2.5. Le DataLoader vérifie les empreintes et refuse un manifeste hors TRAIN. Le sous-ensemble de validation interne à TRAIN sépare aussi les factures sources. Les fichiers DEV P2.5 et les artefacts TEST sont conservés à leur emplacement et n'ont pas été modifiés ni ouverts pour l'entraînement.

Ces 528 frames constituent un corpus de **mise au point**, avec seulement 66 factures sources et des fonds générés par quelques procédés. Avant une campagne visant la généralisation, viser au moins **300 à 500 sources documentaires indépendantes**, plusieurs scènes par source, **3 000 à 5 000 frames positives** et **au moins 20 % de scènes négatives variées**. Ce volume est un budget de collecte provisoire, à ajuster par courbe d'apprentissage sur DEV. L'absence de vidéos réelles autorisées laisse la robustesse aux reflets naturels, aux mouvements de caméra et aux objets rectangulaires du terrain inconnue.

## Entraînement et comparaison préparés

`scripts/v3_cv/training.py` fournit le DataLoader, des retournements et rotations synchronisés pour image et masque, une variation photométrique de l'image, la perte BCE + Dice, la séparation de validation par source, l'IoU de validation, l'early stopping et les fichiers `best.pt`, `last.pt`, `history.json` et `run.json`. Ce dernier enregistre versions, graine, paramètres, sources de validation et SHA-256 du manifeste. Le [notebook Colab](../../scripts/v3_cv/P27_Colab_UNet_MobileSmall.ipynb) contient les étapes de montage, vérification, entraînement GPU, comparaison DEV et export. Il n'a aucune cellule exécutée. La [FAQ Colab](https://research.google.com/colaboratory/faq.html) précise que type de GPU, mémoire et durée de session varient.

`scripts/v3_cv/compare.py` prépare la comparaison à l'issue d'un entraînement. Il charge uniquement le DEV P2.5, contrôle ses empreintes et compare U-Net à OpenCV sur les mêmes frames, avec une entrée ramenée à 512 px puis des masques rééchantillonnés à la résolution source. Il rapporte IoU, Dice, rappel, faux positifs, coins, latence CPU et RSS. Le protocole et les seuils figés restent ceux de [P2.5](P25-protocole-fige.md). Le code de comparaison n'a pas été exécuté sans checkpoint entraîné.

`scripts/v3_cv/export_onnx.py` prépare un export ONNX de `best.pt`, un contrôle de graphe et 50 inférences CPU à chaud avec médiane, p95 et pic RSS. Le paquet `onnx` manque dans l'image locale, donc aucun export ni chiffre de latence ONNX n'est annoncé. La taille d'entrée et la version de PyTorch doivent être verrouillées pour la campagne. [Export PyTorch](https://docs.pytorch.org/docs/stable/onnx)

## Vérifications et preuves

- Le dry-run CPU sur **deux exemples jouets à 64 × 64** a effectué un pas avant/arrière et une mise à jour. Sortie `[2, 1, 64, 64]`, perte finie **1,346**, gradients finis.
- Une époque CPU sur **onze échantillons jouets** a écrit `best.pt`, `last.pt` et `history.json`. La perte moyenne est **1,276** et l'IoU de validation **0,333**. Ce score vérifie la mécanique de l'entraînement, sans valeur de qualité du modèle.
- Les contrôles d'intégrité ont lu les 528 paires TRAIN et constaté **66 sources TRAIN, 27 sources DEV, zéro source commune**, avec masques binaires.
- **Sept tests ciblés réussis** sur le générateur P2.5, les objets négatifs, les dimensions du modèle, la perte, la structure du notebook et l'alignement image/masque après augmentation géométrique.

Les paires TRAIN et leur manifeste sont conservés sous `%LOCALAPPDATA%\VeriFlowX-P26\train\`. Les checkpoints jouets et l'historique sont sous `%LOCALAPPDATA%\VeriFlowX-P27-dry\run\`. Le backend V2 n'a pas été modifié.

**Décision avant entraînement complet. NO-GO pour lancer la campagne de qualification du modèle.** L'architecture sans poids préentraînés et les outils d'entraînement fonctionnent en dry-run. Le corpus actuel reste trop réduit et entièrement synthétique pour conclure à une généralisation, la comparaison DEV attend un modèle entraîné, et l'export ONNX local attend sa dépendance. Le protocole est prêt à être repris après validation du volume et des ressources GPU.
