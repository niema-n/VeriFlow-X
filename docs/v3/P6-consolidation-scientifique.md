# P6.3–P6.4 — Consolidation scientifique

Toutes les valeurs ci-dessous proviennent des fichiers de mesures du dépôt ; les tableaux et graphiques sont **générés** (`scripts/p6_gen_science.py` → [P6-tables-scientifiques.md](P6-tables-scientifiques.md) et `figures/*.svg`). Rien n'a été remesuré ni réentraîné pour ce document.

## 0. À lire d'abord : statut des données et de chaque résultat

| Nature | Données | Ce que cela permet | Ce que cela ne permet pas |
|---|---|---|---|
| **Synthétiques** | factures PDF générées par VeriFlow (fond, perspective, flou…), vidéos synthétiques de bureau | tester la chaîne, détecter des défauts, comparer des méthodes à conditions contrôlées | généraliser à des documents réels ; elles sont lisibles et propres |
| **Publiques** | IEB v1 (factures), CORD v2 (tickets), SmartDoc 2015 (documents physiques filmés), Open Images (négatifs) | mesurer sur des données que nous n'avons pas fabriquées | prouver la performance sur factures réelles : SmartDoc ne contient pas de factures, CORD sont des tickets |
| **Réelles** | **aucune** | — | **aucune mesure n'a été faite sur des factures réelles** (checklist utilisateur, P6) |

Statut méthodologique : les résultats sont **exploratoires**. Les étiquettes officielles SmartDoc n'ont pas été revues par un humain (validation humaine P2.12 : en attente), la partition DEV publique a été **consommée** par l'évaluation P2.14 (elle ne constitue plus un test indépendant), la partition QUAL n'a jamais été notée, et TEST est resté scellé. **Aucun de ces résultats n'est une validation indépendante.**

## 1. OCR : Tesseract contre EasyOCR

![CER et WER](figures/ocr-factures-cer-wer.svg)

| Moteur | CER | WER | Champs justes | Faux | Abstention | Latence méd. (s) | RAM pic |
|---|--:|--:|--:|--:|--:|--:|--:|
| Tesseract psm 6 | 0,160 | 0,185 | 0,421 | 0,000 | 0,579 | 0,79 | 351 Mo |
| Tesseract psm 3 | 0,174 | 0,186 | 0,411 | 0,000 | 0,589 | 0,86 | 356 Mo |
| EasyOCR | 0,323 | 0,466 | 0,258 | 0,005 | 0,737 | 15,06 | 4 251 Mo |

(28 pages : 4 documents synthétiques VeriFlow + 10 factures du jeu public IEB, plusieurs rendus ; CPU ; mêmes documents et conditions. Source : `data/p1_ocr/final/p115-table.md`.)

**Lecture.** Sur factures, Tesseract fait deux fois moins d'erreurs de caractères qu'EasyOCR, environ 18 fois plus vite et avec douze fois moins de mémoire : il est retenu pour les **pages de PDF scannés**. Sur 30 tickets CORD (photos, **pas des factures**), le classement s'inverse (CER 0,487 pour EasyOCR contre 0,666 pour Tesseract) : EasyOCR est conservé pour les **images** et comme repli. D'où la politique hybride, **déduite de mesures et non d'une préférence**. Le texte natif des PDF (PyMuPDF) est lu directement, sans OCR.

**Champs.** Le taux de champs justes (≈ 0,42) paraît faible parce que l'extracteur **s'abstient** plutôt que de deviner : précision 1,00 et 0 faux champ pour Tesseract, rappel 0,42 (`data/p1_ocr/final/p18-field-prf.md`). C'est un choix de conception assumé (une valeur absente se corrige à la main ; une valeur fausse peut être approuvée). Plafond mesuré sur la couche de texte natif (`p18-ceiling-text-layer.json`) : 100 % de champs justes sur les 4 PDF synthétiques (28 champs) ; sur les 10 PDF publics IEB (64 champs) 12,5 % justes, 1,6 % faux et **85,9 % d'abstention** : la généralisation à des mises en page variées reste faible, et c'est l'abstention, non l'erreur, qui l'absorbe.

**Observation de recette (P6, hors benchmark)** : sur une image rastérisée à 150 DPI d'une facture synthétique, EasyOCR retrouve le total exact mais l'extracteur s'abstient sur le numéro de facture (vérifié dans la pile Docker : champ vide, revue requise). Mesure ponctuelle, non chiffrée statistiquement.

**Limites.** 14 documents distincts, un seul domaine linguistique dominant (anglais) ; aucune facture réelle ; aucune mesure sur photos ou scans de factures avec vérité texte (Tesseract n'y est donc **pas qualifié** : ces cas restent à EasyOCR).

## 2. Prétraitement

Les mesures (DPI, redressement, débruitage, contraste, binarisation ; `data/p1_ocr/p17-experiments.json`, `P1-7-a-10-finalisation.md`) montrent : un plateau de qualité à **150 DPI** ; un gain net du **redressement** sur une page inclinée et bruitée (CER 1,613 → 0,198, document dégradé de façon **synthétique**) ; aucun gain démontré du débruitage, du contraste et de la binarisation sur le jeu mesuré. **Décision : prétraitement désactivé par défaut** ; le seul bénéfice établi vient de dégradations artificielles, ce qui ne prouve rien sur des photos réelles.

## 3. Segmentation du document : OpenCV, U-Net, ONNX, INT8

### 3.1 Protocole

Un U-Net MobileNetV3-Small (entrée 512 × 512, géométrie `pad_top_left`) a été comparé à OpenCV (contours + perspective) sur le corpus public SmartDoc, **sans que SmartDoc soit présenté comme un corpus de factures** (ce sont des documents physiques variés filmés). Quatre variantes d'entraînement (T1–T4), deux graines (2613, 2614), 8 époques par exécution (la campagne prévue en 16 époques et 3 graines a été réduite à 2 graines et 8 époques : réduction documentée, non masquée). Règle de sélection écrite **avant** tout résultat DEV ; candidat figé et haché **avant** l'évaluation DEV ; seuils gelés jamais modifiés : IoU ≥ 0,85 · Dice ≥ 0,92 · rappel ≥ 0,95 · contour 3 px ≥ 0,90 · faux positifs ≤ 2 % · latence médiane ≤ 0,15 s / p95 ≤ 0,30 s · RAM ≤ 4 Go.

![Segmentation VAL](figures/unet-val-t1-t4.svg)

### 3.2 Résultats

| Mesure (VAL, 6 documents physiques) | OpenCV | U-Net P2.8 | U-Net P2.10 | **T2 (candidat)** | Seuil gelé |
|---|--:|--:|--:|--:|--:|
| IoU | 0,000 | 0,257 | 0,225 | **0,895** (0,887 / 0,903) | 0,85 |
| Rappel | 0,000 | 0,894 | 0,683 | **0,963** | 0,95 |
| Contour à 3 px | 0,000 | 0,089 | 0,104 | **0,667** | **0,90 — jamais atteint** |
| Erreur de coin moyenne | — | 536 px | 519 px | 56 px | — |

- **OpenCV obtient 0 sur SmartDoc** : sur ces documents (fonds texturés, pages cadrées de près) la détection de contours échoue systématiquement. Sur les vidéos **synthétiques** de bureau, OpenCV atteint un IoU de 0,50 à 0,57 : l'écart d'un corpus à l'autre est en soi un résultat.
- **T2 satisfait IoU, Dice et rappel sur VAL, mais pas le contour** (0,67 contre 0,90) : le candidat repère la page mais ne la délimite pas à 3 px. Le contour reste la raison technique principale du NO-GO.
- **Stabilité inter-graines** : T4 est instable (graine 2613 : IoU 0,910 ; graine 2614 : 0,056, effondrement), T1–T3 sont stables (écart entre graines ≤ 0,035). Deux graines ne permettent pas d'estimer correctement une variance.

![Écart de domaine](figures/unet-ecart-de-domaine.svg)

- **Écart de domaine** : le candidat atteint IoU 0,97–0,98 sur les DEV **synthétiques** mais 0,21 sur le DEV **public** à fond encombré (déjà consommé) : il n'a jamais vu de fond encombré à l'entraînement. L'IoU de VAL (0,89) n'est donc **pas** transposable.
- **Faux positifs** : sur les négatifs publics (7 en DEV, 6 en VAL) il est **impossible de conclure** : 1 faux positif sur 7 donne un intervalle de confiance à 95 % de Clopper-Pearson de **[0,4 % ; 57,9 %]** (`p214-statistics.json`) ; le seuil de 2 % n'est pas testable avec si peu de négatifs. Sur les négatifs synthétiques historiques : 21 faux positifs sur 48.
- **Latence** : 0,294 s en médiane et 0,337 s en p95 pour le pipeline complet 1080p (2 threads) contre 0,15 et 0,30 s exigés : **échec**. RAM 0,91 Go (< 4 Go) ; parité ONNX/PyTorch 2 × 10⁻⁴ (< 10⁻³).

### 3.3 ONNX : résolutions et INT8

![Latence ONNX](figures/onnx-latence.svg)

![Précision ONNX](figures/onnx-precision-resolution.svg)

- **Résolution** : 512 px est la seule à garder un IoU raisonnable (0,887) ; 384 px perd 0,055 d'IoU et 256 px 0,22 (et produit un faux positif sur les négatifs). La latence du modèle seul passe de 0,22 s à 0,09 s (4 threads) avec 384 px, mais la précision de contour s'effondre : **512 px retenu**.
- **INT8** : la latence à 512 px tombe à 0,08 s (4 threads) pour un modèle 3 fois plus petit (1,93 Mo contre 5,97 Mo) ; l'IoU baisse de 0,013. Mais la règle gelée d'admissibilité (désaccord de masque ≤ 1 % de la surface de page) mesure **7,0 %** sur 142 images : **INT8 rejeté** (`p217-int8-admissibility-legacy-candidate.json`). Un gain de vitesse ne rachète pas un masque différent.
- Conclusion de latence : même avec INT8, le critère de **contour** ne serait pas atteint ; l'optimisation ne change pas le verdict.

### 3.4 Verdicts et choix

| Décision | Justification |
|---|---|
| **NO-GO du modèle neuronal** | contour 0,67 < 0,90 ; échec sur le fond encombré ; latence 0,29 s > 0,15 s ; faux positifs non démontrables ; aucune facture réelle |
| **Rejet d'INT8** | règle gelée : 7,0 % > 1 % |
| **Report de P2.15** (campagne corrective : fond encombré, validation croisée par fond, 5 plis) | demande un GPU (Colab T4) ; entraînement local CPU estimé à plus de 60 h (NO-GO local) ; notebook et paquet prêts, hachés ; **non exécutée** |
| **Solution opérationnelle : OpenCV + correction de perspective + confirmation humaine des 4 coins** | l'opérateur valide toujours le cadrage ; aucune décision financière n'en dépend |

## 4. Ce que ces résultats autorisent à dire (et à ne pas dire)

**Établi** : la politique OCR hybride est justifiée par des mesures comparatives reproductibles ; l'extracteur ne produit pas de faux champs sur les jeux mesurés et s'abstient quand il doute ; les contrôles financiers et la revue humaine empêchent toute approbation automatique ; le prétraitement n'a aucun bénéfice démontré hors dégradations synthétiques ; le modèle neuronal n'atteint pas les seuils gelés ; INT8 est inadmissible.

**Non établi** : la performance sur factures réelles (OCR, extraction, segmentation) ; la performance en français ; la robustesse d'une webcam physique ; le taux de faux positifs de la segmentation (échantillon trop petit) ; la généralisation de T2 hors des corpus vus ; la variance inter-graines.

**Interdit de dire** : « le modèle est validé », « 0 % d'erreur », « prêt pour des factures réelles », « le CI est passé sur GitHub », « SmartDoc = factures ».

## 5. Reproduire les tables et figures

```powershell
python scripts\p6_gen_science.py       # lit data/, écrit docs/v3/figures/*.svg et docs/v3/P6-tables-scientifiques.md
```
Sources : `data/p1_ocr/final/`, `data/p1_ocr/p19-cord/`, `data/p212_public_proxy_v2/p214-comparison.csv`, `p216-finalise.csv`, `p217-int8-admissibility-legacy-candidate.json`, `p214-statistics.json`.
