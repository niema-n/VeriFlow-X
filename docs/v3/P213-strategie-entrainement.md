# P2.13 — Stratégie d'entraînement préparée (aucun entraînement lancé)

22 décembre 2026. Document de préparation. **Aucun entraînement n'a été lancé, aucun accès à TEST, aucun seuil P2.5 modifié.** Toute campagne exige l'autorisation distincte de P2.14. Porte : le protocole humain ([alt-protocol-v1](../../data/p212_public_proxy_v2/alt-protocol-v1.json)) est PENDING ; le protocole alternatif IA ([alt-protocol-v2-ai](../../data/p212_public_proxy_v2/alt-protocol-v2-ai.json)) donne **GO avec réserves** pour la préparation CPU (voir la [clôture](P212-cloture-experimentale-ia.md)). Aucun entraînement avant autorisation de P2.14. Géométrie gelée sous protocole IA : `pad_top_left` ; ensemble d'entraînement effectif : 268 images (237 positives, 31 négatives) après exclusion de deux négatives.

## Ce que les données publiques permettent, et ne permettent pas

Le corpus [manifest-v2](../../data/p212_public_proxy_v2/manifest-v2.json) apporte 297 frames SmartDoc de documents imprimés **non financiers** (page à ~11 % de l'image, une seule tablette) et 46 négatifs photographiques. Il sert à comparer des **options techniques** (géométrie d'entrée, augmentation, pondération des négatifs, initialisation) dans des conditions réelles de caméra. Il ne démontre ni la performance sur factures ni le taux de faux positifs : avec 7 négatifs en DEV, zéro faux positif laisse une borne haute unilatérale à 95 % de 35 % (loi binomiale exacte ; 43 % par la règle des trois). La qualification P2.15 reste conditionnée au pilote réel de factures.

## Faits qui contraignent le plan

| Fait | Conséquence |
| --- | --- |
| P2.10 s'entraîne en **carré étiré 256 × 256**, s'évalue en PyTorch à **grand côté 512 sans remplissage**, et le graphe ONNX attend **512 × 512 fixe**. | Trois géométries différentes. La géométrie est le premier facteur à contrôler, avant d'attribuer un échec au modèle ou à ONNX. Parité d'exécution PyTorch/ONNX établie sur tenseurs identiques : voir le bilan. |
| `training.py::InvoiceDataset` n'accepte que des éléments dont `partition(source_id)` (synthétique) vaut TRAIN. | Prérequis de code P2.14 : un chargeur mince lisant `manifest-v2.json` (split TRAIN seul, masques validés, empreintes), sans toucher au chargeur existant. |
| Les 5 fonds SmartDoc sont tous disjoints entre partitions : TRAIN = fonds 01-03, VAL = 04, DEV = 05. Le fond **encombré (05)** est le seul de DEV. | L'encombrement n'est jamais vu à l'entraînement : DEV mesure une généralisation à un fond inconnu, pas l'apprentissage de l'encombrement. Un contrôle par validation croisée « un fond laissé de côté » est prévu sur TRAIN + VAL (jamais DEV). |
| Tous les négatifs sont des photos fixes ; `negative_screen_dark` et `negative_empty` ne sont pas couverts. | Aucune conclusion sur ces deux strates ; ne pas les remplir artificiellement. |
| Taux d'images par seconde variable (8 à 29 fps) et compression XVID. | Les frames ne sont pas équidistantes en temps ; la compression MP4 de P2.11 n'est pas testée ici. |

## Questions et bras préenregistrés

Toutes les comparaisons sont **appariées** : même architecture `MobileSmallUNet`, mêmes graines, mêmes données, même sélection interne, même budget.

0. **Sans entraînement (CPU, immédiat après la revue)** : `p212_baseline_val --review-xml` mesure OpenCV, U-Net P2.8 et P2.10 sur le VAL revu, avec les quatre géométries (`stretch_square`, `pad_top_left`, `pad_center`, PyTorch rectangulaire). Répond à : l'échec vient-il de la géométrie ? Ne consomme pas DEV. Une exécution **préliminaire sur quadrilatères non revus** existe déjà ([baseline-val-v2-PRELIMINARY-unreviewed.json](../../data/p212_public_proxy_v2/baseline-val-v2-PRELIMINARY-unreviewed.json)) : IoU des U-Net 0,21-0,26 quelle que soit la géométrie (pour un même modèle, l'écart entre géométries ne dépasse pas 0,02), rappel 0,66-0,90, contours < 0,12. Elle oriente l'ordre des essais, sans valeur de porte tant que les masques ne sont pas revus.
1. **C0 — témoin** : P2.10 inchangé, géométrie retenue en 0.
2. **T1 — ajustement fin** : P2.10 + TRAIN public (237 positives, 32 négatifs) mélangé 1:1 avec le TRAIN synthétique historique (rejeu pour éviter l'oubli).
3. **T2 — T1 + augmentation photométrique et d'échelle** : gain, gamma, bruit, assombrissement et flou de bougé synchronisés image/masque, plus un zoom arrière qui ramène la page à 5-25 % de l'image. Justification : `low_light` et `blur` sont les faiblesses mesurées en P2.10 ; la page SmartDoc n'occupe que 6-25 % de l'image (médiane 10 % en TRAIN, 14 % en VAL, 13 % en DEV), alors que les U-Net sur-segmentent sur le VAL non revu (rappel élevé, IoU faible). L'échelle n'est qu'une **hypothèse** : la part d'image occupée par la page dans le TRAIN synthétique reste à mesurer avant de lui attribuer l'écart.
4. **T3 — T1 + négatifs pondérés** : poids d'échantillonnage des négatifs 1,5 → 3,0.
5. **T4 — témoin d'initialisation aléatoire** (mêmes données que T1), pour séparer l'effet des données de celui de l'initialisation P2.10. Aucun poids externe : P2.11 exige une fiche de droits par checkpoint avant tout téléchargement, et aucune n'existe.
6. **Validation croisée par fond** (fonds 01-04, TRAIN + VAL poolés, DEV exclu) pour T1 et le meilleur bras seulement : mesure la dépendance au fond.

Un bras n'est retenu que s'il améliore le rappel et l'IoU de VAL **sans** dégrader le taux de faux positifs sur négatifs de VAL ni un autre fond de la validation croisée, avec un intervalle bootstrap par document qui exclut zéro pour la différence appariée.

## Budget GPU (estimation à réviser après mini-pilote)

Mesure de référence : P2.10 sur Tesla T4, 26 époques sur 1 360 paires à 256 px en 709,5 s, soit **≈ 20 ms par paire et par époque** (validation interne comprise). À 512 px, quatre fois plus de pixels : **≈ 80 ms** par paire et par époque (hypothèse linéaire, non mesurée).

| Poste | Calcul | GPU T4 |
| --- | --- | ---: |
| Un entraînement T1 à 512 px | (269 publiques + 269 de rejeu) × 80 ms × 16 époques | ≈ 11,5 min |
| 4 bras (T1-T4) × 3 graines à 512 px | 12 × 11,5 min | ≈ 2,3 h |
| Validation croisée par fond (2 bras × 4 plis × 2 graines, 16 époques, 3/4 des données) | 16 × 8,6 min | ≈ 2,3 h |
| Export ONNX et parité des meilleurs points de contrôle | négligeable | < 5 min |
| Total nominal | | ≈ 4,6 h |
| **Plafond de campagne proposé** | | **5 h GPU (18 000 s)** |

Si le mini-pilote donne plus de 1,5 fois ces temps, réduire en priorité les plis de validation croisée, puis les graines à 2, jamais les bras T1/T4. Un T4 de 16 Go suffit (lot 8, 512 px, U-Net léger) ; Colab gratuit a plafonné à 5 400 s en P2.10, donc répartir en trois sessions reprenables par point de contrôle.

**Mini-pilote (avant toute campagne, ≈ 10 min)** : 1 époque à 256 px puis 1 à 512 px sur 100 paires, mesure du temps réel et du pic de mémoire, vérification que le chargeur refuse DEV et TEST.

## Critères d'arrêt

Par exécution : 16 époques au plus, 5 au moins, patience 4 sur l'IoU de validation interne (séparée par source), arrêt immédiat sur perte non finie, arrêt si l'IoU d'entraînement dépasse 0,99 alors que la validation interne stagne 4 époques (sur-apprentissage sur peu de documents), budget de 15 min par exécution (vérifié entre les époques). Seuls les points de contrôle respectant rappel ≥ 0,95 et faux positifs ≤ 2 % sur la validation interne sont éligibles, comme en P2.10.

Pour la campagne : arrêt global si le plafond de 18 000 s est atteint ; si la parité PyTorch/ONNX d'un point de contrôle dépasse 1e-3 ; si un bras perd plus de 5 points de rappel sur un fond laissé de côté par rapport au témoin ; si un accès à DEV ou à TEST est détecté (le chargeur refuse tout autre split que TRAIN et enregistre l'empreinte du manifeste lu) ; si la revue humaine invalide plus de 5 % de l'échantillon TRAIN.

## Métriques et statistiques

Définitions P2.5 inchangées : IoU, Dice, rappel, précision, contours à 3 px, erreur de coins, faux positifs par image négative, latence et RSS ONNX sur CPU à résolution de déploiement. Rapport **par partition, par document physique, par fond et par graine** ; jamais de score fusionné SmartDoc + Open Images. Intervalles : bootstrap par document (10 000 rééchantillonnages, graine fixée) ; différences appariées contre C0. Les trois graines sont des répétitions, pas des sources indépendantes. DEV est évalué **une seule fois**, à la porte P2.14, avec le modèle, la géométrie et le seuil gelés par écrit.

## Séquence et autorisations

1. Revue humaine dans CVAT (guide du bilan) puis `p212_public_review_qc_v2`.
2. Bras 0 sur VAL (CPU) puis gel écrit de la géométrie (`geometry-decision.json`).
3. `p212_public_gate` : GO ou NO-GO P2.13 selon le protocole alternatif.
4. Seulement ensuite, demande d'autorisation P2.14 avec ce budget, le chargeur TRAIN-only du manifeste v2 et le mini-pilote.
