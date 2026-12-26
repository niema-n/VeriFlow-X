# P2.5 — Qualification des données et robustesse vidéo

20 décembre 2026. Qualification sur DEV synthétique uniquement. **NO-GO pour le fine-tuning commercial du checkpoint MobileNetV3-Small envisagé et NO-GO pour l’adoption de la baseline OpenCV sur les scénarios difficiles.** Le protocole et les seuils ont été consignés avant la mesure dans [P25-protocole-fige.md](P25-protocole-fige.md).

## Provenance du checkpoint

Le checkpoint retenu pour examen est `torchvision.models.MobileNet_V3_Small_Weights.IMAGENET1K_V1`. Torchvision le décrit comme un modèle de 2,54 millions de paramètres, avec un fichier de 9,8 Mo et une recette d’entraînement ImageNet-1K. Le code Torchvision porte une licence BSD-3. La fiche des poids renvoie à la recette Torchvision, sans accorder dans la fiche une licence commerciale distincte pour les poids. Les [conditions d’ImageNet](https://www.image-net.org/challenges/LSVRC/2012/2012-downloads.php) limitent l’usage des images téléchargées à la recherche et à l’enseignement non commerciaux. Cette restriction sur les données d’origine ne permet pas de conclure seule au statut juridique des poids dérivés. **Le droit de fine-tuner puis exploiter ces poids dans un produit commercial reste non établi.** Aucun checkpoint n’a été téléchargé ni chargé. [Fiche des poids](https://docs.pytorch.org/vision/main/models/generated/torchvision.models.mobilenet_v3_small.html), [recette](https://github.com/pytorch/vision/tree/main/references/classification#mobilenetv3-large--small), [licence du code](https://github.com/pytorch/vision/blob/main/LICENSE)

L’alternative technique pour une qualification ultérieure est le même U-Net avec initialisation aléatoire ou un checkpoint dont les droits commerciaux sont établis par une source primaire. Elle nécessitera une campagne d’entraînement et une mesure propres.

## Corpus DEV et absence de fuite

`scripts/v3_cv/p25.py` a produit **27 vidéos indépendantes de 8 frames** à 640 × 480, soit 216 frames. Vingt et une vidéos contiennent une facture synthétique et six sont négatives. Les sept scénarios positifs sont référence, perspective forte, faible lumière, surexposition avec reflet, flou de mouvement, occultation et fond encombré. Les deux scénarios négatifs sont un fond sans document et un écran rectangulaire pouvant tromper un détecteur de contour. Chaque scénario a trois sources distinctes.

Chaque vidéo est associée à un identifiant de facture source unique et à la partition DEV déterminée par SHA-256. Le manifeste contient le scénario, la source, le SHA-256 de la vidéo, les quatre coins et le SHA-256 de chaque masque. Les masques sont régénérés de manière déterministe et leurs empreintes vérifiées lors de l’évaluation. L’affectation par source empêche qu’une variante ou une frame voisine de la même facture se retrouve dans une autre partition. Les scènes négatives reçoivent également une source et une vidéo propres. Le corpus TEST scellé n’a été ni généré ni consulté. La campagne antérieure P2.4 reste archivée et n’a pas été relancée.

## Résultats OpenCV sur DEV

| Mesure | Résultat | Seuil P2.1 inchangé |
|---|---:|---:|
| Détections sur frames positives | 94/168, 56,0 % | Robustesse ≥ 99 % |
| IoU moyen, échec = 0 | 0,555 | ≥ 0,85 |
| Dice moyen, échec = 0 | 0,557 | ≥ 0,92 |
| Rappel pixel moyen, échec = 0 | 0,559 | ≥ 0,95 |
| Faux positifs sur scènes négatives | 24/48, 50,0 % | ≤ 2 % |
| Précision des contours à 3 px, frames détectées | 0,984 | ≥ 0,90 |
| Erreur moyenne des quatre coins, frames détectées | 1,01 px | Descriptif, aucun seuil figé |
| Latence de détection CPU, médiane / p95 | 1,76 / 4,57 ms | ≤ 150 / 300 ms |
| Pic RSS du processus d’évaluation | 121,9 Mo | ≤ 4 Go |
| Pistes/captures retenues | 18 pour 27 vidéos | Descriptif |
| Netteté médiane des captures retenues | 690,1, variance Laplacien | Descriptif |
| Netteté de la capture retenue / meilleure netteté détectée, moyenne | 0,934 | Descriptif |

La précision des contours et l’erreur des coins ne portent que sur les 94 frames détectées. Leur bon score reflète l’exactitude géométrique des réussites et ne compense pas les 74 absences de détection. La latence mesure la détection seule à chaud. Le pic RSS couvre le processus de lecture, régénération des masques et évaluation. Les 18 captures comprennent trois fausses captures sur des écrans rectangulaires. Le suivi regroupe généralement les frames d’un même document détecté, mais ne peut produire une capture lorsque la détection échoue.

| Scénario | Détections / 24 | IoU moyen | Échec observé |
|---|---:|---:|---|
| Référence | 23 | 0,957 | 1 frame perdue |
| Perspective forte | 22 | 0,912 | 2 frames perdues |
| Faible lumière | 21 | 0,874 | 3 frames perdues |
| Surexposition et reflet | 24 | 0,999 | Aucun sur cette synthèse |
| Flou de mouvement | 0 | 0 | 24 frames perdues, contours effacés |
| Occultation | 1 | 0,025 | 23 frames perdues, bord du papier interrompu |
| Fond encombré | 3 | 0,114 | 21 frames perdues, contours concurrents |
| Négatif simple | 0 fausse détection | — | Aucun |
| Négatif avec écran | 24 fausses détections | — | Confusion systématique avec un quadrilatère non documentaire |

Les cas flous et occultés indiquent où un U-Net entraîné sur des masques appropriés **pourrait** récupérer le document malgré des bords incomplets. Le fond encombré et l’écran négatif testent sa capacité à distinguer le papier d’autres rectangles. Cette valeur ajoutée reste une hypothèse. Les rendus sont synthétiques et les variations de fond, de facture et de caméra restent moins diverses que des captures réelles.

## Comparaison OpenCV / U-Net préparée

Avant fine-tuning, geler les sources et les vidéos TRAIN et DEV, tenir TEST scellé, fixer la révision et la licence du checkpoint, et fixer la graine, les augmentations et le protocole d’arrêt. Les deux pipelines verront exactement les mêmes frames décodées et la même résolution d’entrée normalisée à 512 px sur le grand côté. Les masques prédits reviendront à 640 × 480 pour IoU, Dice, rappel et contour à 3 px. Les coins seront déduits du masque U-Net par une règle géométrique figée, puis comparés aux quatre coins annotés. Pour les deux approches, mesurer la même métrique de fausse présence sur les 48 frames négatives, la qualité des meilleures captures par vidéo, la latence CPU à chaud avec un travailleur et le pic RSS du processus. Rapporter les résultats par vidéo et scénario, puis les moyennes macro, avec les échecs comptés à zéro.

Les seuils de GO restent ceux de P2.1 consignés dans [le protocole figé](P25-protocole-fige.md), dont IoU ≥ 0,85, Dice ≥ 0,92, rappel ≥ 0,95, faux positifs ≤ 2 %, latence médiane/p95 ≤ 150/300 ms, RAM ≤ 4 Go et robustesse ≥ 99 %. La comparaison devra également montrer un gain sur les scénarios de flou, occultation, fond encombré et écrans négatifs. Aucun seuil nouveau n’a été choisi à la lecture des résultats P2.5.

Les preuves sont conservées sous `%LOCALAPPDATA%\VeriFlowX-P25\dev\` avec `manifest.json`, 27 MP4 et `evaluation.json` contenant le détail par frame et vidéo. SHA-256 du manifeste `01d6efade8e805999cc6722524ffe3ffc61e763ca1d80cb5f6876a97de7942b2`. SHA-256 du rapport `8633e8f055958b597a298b827322f2b7eaeecc82d092584ba5e29ce5f8bda9ef`. **Huit tests ciblés réussis**, dont trois nouveaux pour la reproductibilité des masques, les scènes négatives et l’étanchéité des sources DEV. Le backend V2 reste inchangé.

Pour rejouer la campagne dans un dossier neuf, exécuter depuis la racine du dépôt avec l’image Docker locale déjà utilisée pour P2.4.

```powershell
$output = Join-Path $env:LOCALAPPDATA 'VeriFlowX-P25-rejeu'
New-Item -ItemType Directory -Force $output | Out-Null
docker run --rm --pull=never --network none --workdir /qualification `
  --mount "type=bind,source=$PWD\scripts,target=/qualification/scripts,readonly" `
  --mount "type=bind,source=$output,target=/evidence" `
  --entrypoint python veriflowx-demo:local -m scripts.v3_cv.p25 /evidence/dev
```

**Décision P2.5. NO-GO avant fine-tuning.** La baseline OpenCV reste un point de comparaison rapide et peu gourmand. Son rappel et son taux de faux positifs échouent nettement aux seuils existants sur le nouveau DEV. Le checkpoint MobileNetV3-Small envisagé n’a pas de droit commercial établi à partir des preuves consultées. Aucun entraînement, téléchargement lourd ni accès à TEST n’a été réalisé.
