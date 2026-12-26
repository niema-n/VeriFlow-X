# P2.10 — Qualification locale CPU

21 décembre 2026. Les deux DEV sont évalués séparément, sans nouvel entraînement ni accès à TEST.

Archive finale : `C:\Users\nassi\OneDrive\Desktop\P210-results-local-CPU.zip`. SHA-256 `06edef832e149c62b221c79219a6c4e405ff2298885f03bcb29364fa962ffb0b`. 
Sauvegarde source : `C:\Users\nassi\Downloads\P210-partial-backup.zip`. 15 fichiers d'entraînement et checkpoints sont identiques à la sauvegarde.
Checkpoint retenu : graine 2611, SHA-256 `64b3f2216832018529b6a14548dd5cdb578e45a1616ad8452899bbaefec097b2`. 
Sélection interne TRAIN admissible : True. Les 528 masques de référence ont été vérifiés contre les empreintes des manifestes DEV originaux avant comparaison.

Les seuils P2.5 sont IoU ≥ 0,85, Dice ≥ 0,92, rappel ≥ 0,95, contours à 3 px ≥ 0,90, faux positifs ≤ 2 %, latence CPU médiane/p95 ≤ 150/300 ms et RSS ≤ 4 Go.

## DEV historical

| Méthode | IoU | Dice | Rappel | Contours | FP négatifs | Coins px | Couverture | Latence méd./p95 ms | RSS Mo | Seuils passés |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| opencv | 0.566 | 0.569 | 0.569 | 0.562 | 50.0% | 1.3 | 57.1% | 2/6 | 517 | 3/8 |
| unet_p28 | 0.843 | 0.850 | 0.852 | 0.816 | 50.0% | 19.2 | 85.7% | 355/873 | 517 | 1/8 |
| unet_p210 | 0.898 | 0.937 | 0.904 | 0.739 | 50.0% | 18.2 | 100.0% | 354/849 | 517 | 3/8 |
| hybrid_p210 | 0.898 | 0.937 | 0.904 | 0.739 | 50.0% | 2.4 | 100.0% | 358/852 | 517 | 3/8 |

| Méthode | Captures retenues | Fausses captures | Netteté moyenne | Stabilité moyenne |
| --- | ---: | ---: | ---: | ---: |
| opencv | 17 | 3 | 890.8 | 0.767 |
| unet_p28 | 21 | 3 | 992.7 | 0.866 |
| unet_p210 | 43 | 3 | 657.6 | 0.603 |
| hybrid_p210 | 43 | 3 | 657.6 | 0.603 |

U-Net P2.10 : intervalle bootstrap 95 % par source sur l'IoU 0.828–0.955, sur les faux positifs 16.7%–83.3%.

La baseline OpenCV P2.5 native rapportait IoU 0,555 et rappel 0,559 ; la comparaison appariée à grand côté 512 px rapporte 0,566 et 0,569. La résolution et le contexte d'évaluation diffèrent ; les seuils restent identiques.

## DEV new

| Méthode | IoU | Dice | Rappel | Contours | FP négatifs | Coins px | Couverture | Latence méd./p95 ms | RSS Mo | Seuils passés |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| opencv | 0.505 | 0.509 | 0.508 | 0.494 | 60.8% | 3.4 | 51.6% | 2/7 | 517 | 3/8 |
| unet_p28 | 0.617 | 0.621 | 0.621 | 0.598 | 40.0% | 21.0 | 62.5% | 319/1065 | 517 | 1/8 |
| unet_p210 | 0.796 | 0.869 | 0.799 | 0.577 | 0.0% | 21.2 | 99.0% | 311/1086 | 517 | 2/8 |
| hybrid_p210 | 0.796 | 0.869 | 0.799 | 0.577 | 0.0% | 7.3 | 97.4% | 312/1087 | 517 | 2/8 |

| Méthode | Captures retenues | Fausses captures | Netteté moyenne | Stabilité moyenne |
| --- | ---: | ---: | ---: | ---: |
| opencv | 27 | 10 | 755.9 | 0.729 |
| unet_p28 | 21 | 6 | 973.4 | 0.864 |
| unet_p210 | 81 | 0 | 462.8 | 0.530 |
| hybrid_p210 | 78 | 0 | 476.0 | 0.535 |

U-Net P2.10 : intervalle bootstrap 95 % par source sur l'IoU 0.714–0.874, sur les faux positifs 0.0%–0.0%.

## Analyse des scénarios

Sur le DEV historique, P2.10 conserve 24 faux positifs sur 24 frames `negative_distractor` (50 % des 48 frames négatives). Sur le nouveau DEV, aucun faux positif sur 120 frames négatives, réparties entre livres, boîtes, écrans, tablettes et rectangles.

Sur le nouveau DEV, l'IoU P2.10 reste faible en faible luminosité froide (0,598), bruitée (0,523) et chaude (0,525). L'hybride réduit l'erreur moyenne des coins de 21,2 à 7,3 px sur les détections du nouveau DEV, mais ne corrige ni les masques ni les critères de rappel, de contours ou de latence.

## ONNX à 512 × 512

| Modèle | Frames DEV | Écart logits max. | Désaccord masques | CPU médiane/p95 ms | RSS Mo |
| --- | ---: | ---: | ---: | ---: | ---: |
| p28 | 528 | 3.67e-06 | 1.44e-08 | 291/311 | 823 |
| p210 | 528 | 3.09e-04 | 3.61e-08 | 287/391 | 841 |

La concordance des logits respecte la tolérance préfixée de 1e-3 pour les deux modèles. Les benchmarks ONNX utilisent une image carrée 512 × 512 et la même machine CPU, limitée à deux cœurs et 3 Go. Les comparaisons DEV utilisent des frames au grand côté de 512 px ; leurs latences incluent les traitements propres à chaque méthode. Le RSS est le pic du processus commun aux quatre méthodes.

Le nouveau DEV demeure synthétique. La robustesse ≥ 99 % sur vidéos réelles autorisées n'est pas établie. Les intervalles bootstrap décrivent les sources observées : zéro faux positif sur 15 sources négatives du nouveau DEV ne prouve pas un taux population ≤ 2 % (borne supérieure unilatérale 95 % proche de 18 %).

**Décision : NO-GO pour adoption sur les critères mesurés ; aucun GO de déploiement sans vidéos réelles et critères de robustesse complémentaires.**
