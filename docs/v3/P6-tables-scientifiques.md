# P6 — Tables scientifiques générées

Fichier **généré** par `scripts/p6_gen_science.py` à partir des mesures de `data/` (aucune valeur saisie à la main). Chaque figure cite sa source.

## 1. OCR sur factures (corpus P1 : documents synthétiques VeriFlow + jeu public IEB, 28 pages)

| Moteur | CER | WER | F1 mots | Champs justes | Faux | Abstention | Latence méd./p95 (s) | RAM pic (Mo) |
|---|--:|--:|--:|--:|--:|--:|--:|--:|
| Tesseract (psm 3) | 0.174 | 0.186 | 0.963 | 0.411 | 0.000 | 0.589 | 0.86 / 1.68 | 356 |
| Tesseract (psm 6) | 0.160 | 0.185 | 0.942 | 0.421 | 0.000 | 0.579 | 0.79 / 1.63 | 351 |
| EasyOCR | 0.323 | 0.466 | 0.861 | 0.258 | 0.005 | 0.737 | 15.06 / 29.03 | 4251 |

![CER et WER](figures/ocr-factures-cer-wer.svg)

![Latence](figures/ocr-factures-latence.svg)

## 2. OCR sur tickets de caisse (CORD v2, CC BY 4.0, 30 tickets du split test — jamais mêlés aux factures)

| Moteur | CER | WER | Latence méd./p95 (s) | RAM pic (Mo) |
|---|--:|--:|--:|--:|
| Tesseract (psm 6) | 0.666 | 0.980 | 0.52 / 2.16 | 324 |
| Tesseract (psm 3) | 0.713 | 0.877 | 0.46 / 1.54 | 327 |
| EasyOCR | 0.487 | 0.846 | 6.26 / 24.98 | 3530 |

![CORD](figures/ocr-tickets-cord.svg)

## 3. Segmentation U-Net / OpenCV sur VAL public (partition de sélection, 6 documents physiques)

| Méthode | IoU | Dice | Rappel | Précision | Contour 3 px | FP / négatifs | Erreur de coin moy. (px) |
|---|--:|--:|--:|--:|--:|--:|--:|
| T1-2613 | 0.8317 | 0.897 | 0.8438 | 0.9868 | 0.5294 | 0/6 | 38.0 |
| T1-2614 | 0.8657 | 0.9233 | 0.8788 | 0.9855 | 0.5798 | 0/6 | 37.4 |
| T2-2613 | 0.887 | 0.9387 | 0.9673 | 0.9156 | 0.6506 | 0/6 | 61.1 |
| T2-2614 | 0.9031 | 0.9482 | 0.9592 | 0.9404 | 0.6829 | 0/6 | 51.2 |
| T3-2613 | 0.8835 | 0.9363 | 0.9036 | 0.9777 | 0.626 | 0/6 | 39.2 |
| T3-2614 | 0.9047 | 0.948 | 0.9296 | 0.9734 | 0.6761 | 0/6 | 39.1 |
| T4-2613 | 0.9098 | 0.952 | 0.9497 | 0.9561 | 0.6975 | 3/6 | 36.4 |
| T4-2614 | 0.0556 | 0.0974 | 0.0556 | 0.7 | 0.0117 | 1/6 | — |
| opencv | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 1/6 | — |
| p28 | 0.2568 | 0.4012 | 0.8939 | 0.265 | 0.0885 | 4/6 | 536.3 |
| p210 | 0.2253 | 0.3533 | 0.683 | 0.2436 | 0.1042 | 0/6 | 519.4 |

Seuils gelés (jamais modifiés) : IoU ≥ 0,85 · Dice ≥ 0,92 · rappel ≥ 0,95 · contour 3 px ≥ 0,90 · faux positifs ≤ 2 % · latence médiane ≤ 0,15 s, p95 ≤ 0,30 s · RAM ≤ 4 Go.

![VAL](figures/unet-val-t1-t4.svg)

## 4. Écart de domaine du candidat figé (T2, graine 2613)

| Partition | Nature des données | IoU candidat | IoU OpenCV |
|---|---|--:|--:|
| VAL public (SmartDoc) | publique (SmartDoc), étiquettes officielles non revues | 0.887 | 0.000 |
| DEV public (fond encombré, consommé) | publique, fond encombré jamais appris ; **déjà consommée** (plus indépendante) | 0.209 | 0.000 |
| DEV synthétique (historique) | synthétique | 0.977 | 0.566 |
| DEV synthétique (nouveau) | synthétique | 0.971 | 0.505 |

![Écart de domaine](figures/unet-ecart-de-domaine.svg)

## 5. ONNX CPU : résolutions et quantification INT8 (candidat T2 figé)

| Résolution | Précision | IoU VAL | Contour | Médiane 4 thr (s) | p95 4 thr (s) | Taille (Mo) | Accord masque / FP32 | Pixels en désaccord |
|--:|---|--:|--:|--:|--:|--:|--:|--:|
| 512 | fp32 | 0.887 | 0.6506 | 0.2186 | 0.3604 | 5.97 | 1.0 | 0.0 |
| 512 | int8 | 0.8738 | 0.6246 | 0.0808 | 0.1065 | 1.93 | 0.9582 | 0.00782 |
| 384 | fp32 | 0.8321 | 0.5551 | 0.0905 | 0.1292 | 5.97 | 1.0 | 0.0 |
| 384 | int8 | 0.7935 | 0.4896 | 0.0496 | 0.0662 | 1.93 | 0.9093 | 0.01382 |
| 256 | fp32 | 0.6659 | 0.362 | 0.0866 | 0.1266 | 5.97 | 1.0 | 0.0 |
| 256 | int8 | 0.6345 | 0.3325 | 0.0558 | 0.1387 | 1.93 | 0.8283 | 0.02024 |

**Admissibilité INT8 (règle gelée P2.17, 142 images positives de VAL)** : perte d'IoU -0.016, perte de rappel -0.023, **désaccord moyen de masque 7.0 % de la surface de page** (limite 1 %) → `admissible = false`. La colonne « pixels en désaccord » ci-dessus est rapportée à l'image entière (fond compris) : le même désaccord y paraît plus faible car la page n'occupe qu'une fraction de l'image ; les deux mesures ne sont pas comparables directement. La latence INT8 est meilleure, mais la règle de désaccord prime : **INT8 rejeté**.

![Latence ONNX](figures/onnx-latence.svg)

![Précision et résolution](figures/onnx-precision-resolution.svg)

