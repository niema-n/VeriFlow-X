# P2.3 et P2.4 — Segmentation documentaire

20 décembre 2026. Qualification sur DEV synthétique uniquement.

## Choix du modèle

| Candidat | Implémentation et poids | Licence et adéquation |
|---|---|---|
| **U-Net + MobileNetV3-Small** | Décodeur U-Net binaire avec encodeur MobileNetV3-Small préentraîné sur ImageNet. `segmentation_models_pytorch` fournit U-Net, et Torchvision fournit l’encodeur. | Implémentation U-Net MIT, Torchvision BSD-3. Poids ImageNet à figer et provenance à conserver avant usage. Architecture compacte, tête binaire adaptée au masque de facture. **Sélection P2.3 pour le prochain essai.** [SMP](https://github.com/qubvel-org/segmentation_models.pytorch/blob/main/pyproject.toml), [Torchvision](https://github.com/pytorch/vision/blob/main/LICENSE) |
| DeepLabV3 + MobileNetV3 | L’implémentation officielle Torchvision utilise **MobileNetV3-Large**, 11,0 M paramètres, 42,3 Mo de poids COCO/VOC et environ 10,45 GFLOPS. La variante « Small » demanderait une adaptation. | BSD-3 pour le code Torchvision. Les classes COCO/VOC ne correspondent pas au masque documentaire. Plus coûteux que le candidat retenu sur le papier, sans mesure CPU locale du réseau. [Modèle](https://docs.pytorch.org/vision/main/models/generated/torchvision.models.segmentation.deeplabv3_mobilenet_v3_large.html), [licence](https://github.com/pytorch/vision/blob/main/LICENSE) |
| Fast-SCNN | Architecture compacte conçue pour la segmentation rapide. Une implémentation communautaire est MIT. | Poids publics proposés par des tiers à auditer individuellement avant reprise. Entraînement initial sans poids vérifiés accroît le risque sur un petit corpus. [Article](https://arxiv.org/abs/1902.04502), [licence de l’implémentation](https://github.com/DeepVoltaire/Fast-SCNN/blob/master/LICENSE.md) |
| SegFormer-B0 | Encodeur MiT-B0 disponible et modèle ADE20K de 3,75 M paramètres. | La licence NVIDIA des poids et du code officiel limite l’usage à la recherche et à l’évaluation non commerciale. Écarté du chemin produit. [Poids](https://huggingface.co/nvidia/mit-b0), [licence](https://github.com/NVlabs/SegFormer/blob/master/LICENSE) |

Le choix de U-Net + MobileNetV3-Small concerne **l’architecture et la voie de qualification commerciale du code**. Il reste à vérifier la licence du checkpoint précis de l’encodeur et la chaîne de ses données d’entraînement avant de l’utiliser ou de le redistribuer. Aucun poids de segmentation n’a été téléchargé.

## Données et protocole préparés

Le [SmartDoc 2015 Challenge 1](https://github.com/jchazalon/smartdoc15-ch1-dataset) fournit des frames et des quadrilatères documentaires. Sa licence et les droits sur les documents sous-jacents doivent être revus pour un entraînement commercial. [Doc3D](https://huggingface.co/datasets/StonyBrook-CVLab/doc3D-dataset) est indiqué MIT, avec 100 000 rendus et données de géométrie, mais ne représente pas directement des factures filmées. Les annotations de [DocLayNet](https://arxiv.org/abs/2206.01062) couvrent les régions internes de pages, pas les bords de page dans une scène. Les factures synthétiques locales et leurs fonds générés sont la base de départ sans licence externe de dataset.

Le module `scripts/v3_cv/synthetic.py` rend des factures factices sur fonds bruités. Il conserve pour chaque frame le masque exact et les quatre coins du document avant compression MP4. Les variations implémentées incluent perspective, déplacement, éclairage, fond, flou et occultation. Le masque d’une occultation décrit la **part visible** du document. Les masques et coins sont reconstruits à partir de l’identifiant source, de l’index et de la graine. Un manifeste enregistre l’empreinte de chaque vidéo et de chaque masque.

Le groupe de partition est l’identifiant du document source, haché avec SHA-256. Toutes ses frames vont dans TRAIN, DEV ou TEST. Le générateur refuse une source demandée dans une autre partition. Des variantes d’une même facture doivent garder le même identifiant source, y compris lorsque l’arrière-plan ou la caméra change. Avant un entraînement, figer les sources, hachages, versions, licences et quotas de chaque partition. Le jeu TEST reste scellé et n’a pas été généré ni ouvert lors de P2.4.

**Protocole Colab GPU préparé.** Déposer uniquement les partitions autorisées et le manifeste figé dans un espace privé. Épingler Python, PyTorch, Torchvision, `segmentation_models_pytorch` et les empreintes des poids. Vérifier la VRAM puis entraîner à résolution 512 px avec masques binaires, lot initial 8 si la VRAM le permet, accumulation de gradients si nécessaire, perte Dice + BCE et augmentations géométriques et photométriques appliquées conjointement image/masque. Ajuster le taux d’apprentissage et arrêter sur l’IoU macro DEV, avec sauvegarde du meilleur checkpoint et journal des graines, hyperparamètres, versions et durées. Évaluer une fois TEST après gel du modèle et des seuils. Pour une adaptation commerciale, auditer le checkpoint et les données publiques avant leur chargement. **Aucune session Colab ou entraînement n’a été lancé.**

## Baseline OpenCV

`scripts/v3_cv/baseline.py` recherche des contours fermés, sélectionne un quadrilatère convexe de surface plausible, ordonne les quatre coins et calcule une homographie pour redresser la facture. `CaptureSelector` associe les détections consécutives par IoU de masques, regroupe les doublons par piste et conserve la meilleure capture selon netteté, luminosité et stabilité. Le lecteur MP4 P2.2 est réutilisé.

Huit vidéos DEV synthétiques indépendantes ont été générées, soit 96 frames à 640 × 480. La mesure compare chaque frame décodée au masque et aux coins produits par le générateur. Les échecs de détection reçoivent IoU, Dice et rappel nuls. L’erreur des coins est calculée uniquement pour les frames détectées.

| Mesure DEV synthétique | Résultat |
|---|---:|
| Frames détectées | 94/96, 97,9 % |
| IoU moyen | 0,9721 |
| Dice moyen | 0,9755 |
| Rappel pixel moyen | 0,9773 |
| Erreur moyenne des quatre coins sur détections | 0,51 px |
| Latence de détection, médiane / p95 | 1,60 / 2,74 ms |
| Pic RSS du processus pour génération et évaluation | 122,5 Mo |
| Captures retenues après suivi et déduplication | 8 |

Les deux frames non détectées sont comptées comme échecs. Le score de contour à 3 px et la fausse présence en absence de document restent à mesurer sur un corpus plus varié. Les scènes synthétiques ont des contrastes et des géométries contrôlés. Ces chiffres ne préjugent pas de la qualité sur vidéos réelles ni de la performance du futur modèle.

La commande de reproduction utilise l’image locale sans réseau et écrit les preuves hors dépôt.

```powershell
$out = Join-Path $env:LOCALAPPDATA 'VeriFlowX-P24-cv-rejeu'
New-Item -ItemType Directory -Force $out | Out-Null
docker run --rm --pull=never --network none --workdir /qualification `
  --mount "type=bind,source=$PWD\scripts,target=/qualification/scripts,readonly" `
  --mount "type=bind,source=$out,target=/evidence" `
  --entrypoint python veriflowx-demo:local -m scripts.v3_cv.evaluate /evidence
```

Les huit MP4, le manifeste et `evaluation.json` sont conservés sous `%LOCALAPPDATA%\VeriFlowX-P24-cv\`. Les cinq tests ciblés de P2.2/P2.4 passent.

**Décision. GO pour utiliser la baseline OpenCV comme référence expérimentale et pour préparer les données et le protocole U-Net. NO-GO avant fine-tuning.** Les prérequis encore ouverts sont le contrôle du checkpoint commercial, un corpus d’entraînement suffisamment diversifié avec partitions gelées et une évaluation DEV incluant des vidéos sans document et des scènes réelles autorisées. Les seuils prospectifs de [P2.1](P16-P21-P22-computer-vision.md) restent à figer avant tout accès à TEST.
