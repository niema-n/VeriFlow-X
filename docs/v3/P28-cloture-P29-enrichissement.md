# Clôture P2.8 et enrichissement P2.9

21 décembre 2026. Qualification DEV synthétique uniquement. TEST est resté scellé. Aucun nouveau modèle n'a été entraîné et le backend V2 n'a pas été modifié.

## P2.8 — Provenance et résultats

L'archive reçue sur le Bureau, `P28-pilot-results.zip`, a le SHA-256 attendu `c5cf291ed150f139c5be62337eacdd512d8ac1e4fbe873919668d712590fd581`. Les dix fichiers listés dans `SHA256.json` correspondent à leurs empreintes. Le manifeste d'entrée du pilote, le manifeste TRAIN local et les 216 frames DEV sont concordants. Les groupes sources TRAIN et DEV sont disjoints. Le SHA-256 du meilleur checkpoint est `f88986f4792afde5124ddc108b3d42dfcefc5b209f5f017363e6d93fe95038a4` ; il est celui enregistré dans `dev-comparison.json`. La meilleure IoU interne à TRAIN est celle de l'époque 7 (0,876), mais son taux de faux positifs sur la validation interne atteint 80 %. Huit époques ont été terminées en 84,4 s avec graine 2608 et poids initialisés aléatoirement. L'environnement Colab était Python 3.13.18, PyTorch 2.15.0+cu132 et Tesla T4. [Preuve machine](P28-qualification.json).

| Mesure, 216 frames DEV | U-Net pilote | OpenCV apparié à 512 px | OpenCV P2.5 historique |
| --- | ---: | ---: | ---: |
| IoU | 0,843 | 0,566 | 0,555 |
| Dice | 0,850 | 0,569 | 0,557 |
| Rappel pixel | 0,852 | 0,569 | 0,559 |
| Précision des contours à 3 px | 0,816 | 0,562 | 0,984 sur détections seulement |
| Faux positifs, 48 frames négatives | 50 % | 50 % | 50 % |
| Erreur des coins sur détections | 19,22 px | 1,32 px | 1,01 px |
| Latence CPU, médiane / p95 sur Colab | 326 / 888 ms | 1,7 / 2,5 ms | 1,8 / 4,6 ms |
| Pic RSS sur Colab | 1,88 Go | mesure incluse dans le même processus | 122 Mo sur l'ancien processus |

La comparaison appariée réexécute OpenCV sur les mêmes images redimensionnées à 512 px que U-Net. Le rapport historique P2.5 utilise les frames à leur résolution native. Sa précision des contours est calculée uniquement sur les 94 détections positives, alors que la comparaison appariée attribue zéro aux absences ; ces deux valeurs ne sont donc pas directement comparables. Les écarts OpenCV apparié moins historique sont +0,0114 d'IoU, +0,0120 de Dice, +0,0104 de rappel, +0,31 px d'erreur des coins ; le taux de faux positifs reste 50 %. Les mesures de latence des deux rapports proviennent de machines et résolutions différentes et ne sont pas interchangeables.

Sur le CPU local, le graphe ONNX 256 × 256 donne une médiane de **57,6 ms**, un p95 de **158,4 ms** sur 100 inférences et un pic RSS du processus de **609 Mo**. Sur les 216 frames DEV redimensionnées à 256 × 256, l'écart maximal des logits PyTorch/ONNX est `3,81e-6`, l'écart absolu moyen `2,33e-7` et les masques binaires sont identiques. Ce benchmark mesure l'inférence seule à 256 × 256 ; il ne remplace pas la latence de la comparaison DEV à 512 px, qui inclut le prétraitement. La preuve ONNX Colab sur entrée reproductible avait un écart maximal de `1,55e-6`.

Les 24 frames `low_light` sont toutes manquées par U-Net. Les 24 frames `negative_distractor` produisent toutes un faux positif. Sur les 144 autres frames positives détectées, le masque est généralement précis, mais `minAreaRect` impose un rectangle au contour. L'erreur moyenne des coins atteint 57,26 px sur les 24 frames en forte perspective, contre environ 11 px pour la référence, le flou, l'occultation et le fond encombré. Ce défaut géométrique explique l'écart entre qualité du masque et localisation des quatre coins.

Les seuils P2.5 restent IoU ≥ 0,85, Dice ≥ 0,92, rappel ≥ 0,95, précision des contours à 3 px ≥ 0,90, faux positifs ≤ 2 %, latence CPU médiane/p95 ≤ 150/300 ms et RAM ≤ 4 Go. U-Net échoue sur les cinq premiers seuils de qualité et sur la latence du pipeline DEV Colab ; le graphe ONNX local passe les seuils de latence et RAM à 256 × 256. **Décision P2.8 : NO-GO pour l'adoption de ce checkpoint.** Le gain de segmentation par rapport à OpenCV justifie l'analyse P2.9, sans promotion du modèle.

## P2.9 — Corpus et méthode hybride

Un supplément TRAIN synthétique indépendant a été créé à `%LOCALAPPDATA%\VeriFlowX-P29\train` : 104 nouvelles factures sources et **832 paires image/masque**. Avec le TRAIN historique, le programme dispose de 170 sources et 1 360 paires dans deux racines dont les manifestes sont vérifiés. Trois scénarios de faible lumière totalisent 24 nouvelles sources et 192 frames. Cinq scénarios négatifs couvrent écrans, livres, tablettes, boîtes et rectangles concurrents, soit 40 sources et 320 frames. Les autres scénarios changent texture, fond, contenu de page, perspective, occultation et flou. Le générateur est déterministe et les masques sont enregistrés sans annotation manuelle.

Un DEV supplémentaire a été créé à `%LOCALAPPDATA%\VeriFlowX-P29\dev` : **39 vidéos de huit frames, soit 312 frames**, issues de 39 sources distinctes. Les identifiants de source ne recoupent ni le TRAIN historique, ni le DEV P2.5, ni le nouveau TRAIN. Ce DEV est gelé avant tout score du prochain modèle. Il demeure synthétique et ne remplace ni le DEV historique ni une qualification vidéo réelle. Le SHA-256 du manifeste TRAIN ajouté est `7852591bfb110f154660d23b48f63380941bb78494ea34e80c0f98b7c6cc0f6c` ; celui du nouveau DEV est `d8ab11af8e0cb2a56013a3e040e86d254a76d8cc26ce2a3953fef40db64460a7`. La vérification intégrale des paires, des masques régénérés et des partitions figure dans [P29-corpus.json](P29-corpus.json).

Le [prototype hybride](../../scripts/v3_cv/p29_hybrid.py) utilise le masque U-Net pour la présence du document. Si OpenCV produit une région dont l'IoU avec ce masque atteint 0,85, ses coins sont conservés ; sinon, un quadrilatère convexe est extrait du masque. Sur le DEV historique, cette méthode donne **1,78 px** d'erreur moyenne des coins avec une couverture de 144/168 frames positives. Elle conserve cependant 24/48 faux positifs négatifs et 0/24 détections en faible lumière. Ce résultat, mesuré après l'analyse des erreurs P2.8, est exploratoire et doit être confirmé sur le nouveau DEV indépendant. [Détail des mesures](P29-hybrid-historical.json).

### Données réelles autorisées à étudier

La première source recommandée est une collecte contrôlée de vidéos smartphone de factures fictives imprimées et filmées par l'équipe, avec droit d'utilisation documenté, appareil, conditions, facture source et vidéo identifiés dans le manifeste. Pour des images déjà publiées, [CORD v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2) fournit des photographies de reçus sous CC BY 4.0 selon la [licence du créateur](https://github.com/clovaai/cord/blob/master/LICENSE-CC-BY) ; ces reçus ne sont ni des factures ni des séquences vidéo. [DocLayNet](https://github.com/DS4SD/DocLayNet) est sous [CDLA-Permissive-1.0](https://github.com/DS4SD/DocLayNet/blob/main/LICENSE) et peut enrichir les mises en page, mais ses pages ne mesurent pas la capture vidéo. Aucun de ces jeux n'a été téléchargé. [SmartDoc-QA](https://navidomass.univ-lr.fr/smartdoc-qa/SmartDoc-QA/SmartDoc-QA_Dataset_License.pdf) est réservé à la recherche et exige une autorisation d'accès ; il n'est pas retenu pour cet usage commercial.

### Protocole P2.10 préparé

1. Geler les quatre manifestes et leurs empreintes avant tout ajustement ; garder TEST scellé. Choisir le futur checkpoint uniquement sur la validation interne à TRAIN, par facture source, en imposant d'abord les critères de rappel et de faux positifs, puis en départageant les checkpoints admissibles par IoU. Si aucun n'est admissible, conserver le NO-GO.
2. Comparer OpenCV historique, U-Net P2.8, U-Net réentraîné sur TRAIN enrichi et chaque variante hybride sur les mêmes frames de chaque DEV, avec résolution, CPU, nombre de threads et règles d'abstention consignés. Publier séparément les 216 frames historiques et les 312 nouvelles ; ne pas les fusionner pour masquer un échec.
3. Rapporter les seuils P2.5 inchangés, les métriques par scénario, la couverture, les coins, la qualité des captures, la latence médiane/p95, le pic RSS et les intervalles de confiance par vidéo source. Les paramètres de l'hybride sont gelés avant l'évaluation du nouveau DEV.
4. Compléter la qualification avec des vidéos filmées réellement et autorisées. Les 15 vidéos négatives du nouveau DEV ne suffisent pas à établir un taux de faux positifs ≤ 2 % avec confiance : même avec zéro erreur, la borne supérieure unilatérale à 95 % est d'environ 18 %. Il faut **149 sources négatives indépendantes sans faux positif** pour ramener cette borne sous 2 %. Pour une borne inférieure de 95 % sur une couverture de détection parfaite au niveau source, environ **59 sources positives indépendantes** sont nécessaires. Cette dernière borne ne remplace pas le seuil de rappel pixel P2.5. Ces volumes sont des minima statistiques idéalisés ; la diversité d'appareils, de factures et de conditions peut imposer davantage.

Tests ciblés : `scripts/v3_cv/test_p29.py` (2 réussis), vérification intégrale du nouveau corpus, décodage contrôlé d'une vidéo de huit frames, comparaison hybride sur les 216 frames historiques et concordance ONNX sur les 216 frames DEV. Aucun des 818 tests historiques n'a été relancé.

**Décision P2.9 : GO pour une qualification expérimentale P2.10 sous ce protocole ; NO-GO pour déploiement ou affirmation de robustesse réelle.** Aucun entraînement P2.10 n'a été lancé.
