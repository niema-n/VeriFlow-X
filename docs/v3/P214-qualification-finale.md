# P2.14 — Qualification finale de la campagne U-Net MobileNetV3-Small (T1-T4)

22 décembre 2026. **Décision : NO-GO pour P2.15, aussi bien pour l'adoption opérationnelle que pour une intégration expérimentale dans VeriFlow X.** La candidate sélectionnée par les règles préétablies, T2 graine 2613, est bonne sur VAL (IoU 0,887, rappel 0,967) mais **échoue sur le DEV public à fond encombré (IoU 0,209, rappel 0,230, détection sur 2 frames de 30)** et dépasse la latence. Aucun nouvel entraînement, aucun téléchargement de modèle, aucun accès au TEST scellé, aucun changement de seuil, de backend ou de frontend, aucun commit. Les décisions humaines en attente ([gate-p213-v1.json](../../data/p212_public_proxy_v2/gate-p213-v1.json), PENDING) sont inchangées.

Les chiffres de **T2 = 89,71 % d'IoU et 96,58 % de rappel** annoncés par la campagne sont des moyennes de deux graines mesurées à 960 px ; je retrouve 0,895 et 0,963 à 1920 × 1080. Ils restent des résultats VAL : la généralisation, elle, est mesurée sur DEV ci-dessous.

## 1. Archive et provenance (étape 1-2)

- `P214-campaign-results.zip.zip` (nom doublé sur le Bureau), 211 982 161 octets, SHA-256 `f7d820cb3a1a44dfb412dd23606ff52e2fa1a9ba6a2a39f7d435d805d102ebd4`, 42 entrées sans chemin dangereux, extraite dans `%LOCALAPPDATA%\VeriFlowX-P214\extract\`.
- `SHA256.json` (41 fichiers) : tous les hachages concordent, aucun fichier non listé. 8 exécutions (T1-T4 × 2613/2614), chacune avec `result.json`, `history.json`, `best_candidate.pt`, `last.pt` et un ONNX 512 × 512 (entrée `batch × 3 × 512 × 512`, opset 18) **autonome : aucune donnée externe**, aucun fichier `.data`.
- **Configuration réellement exécutée** : le hachage `e9d43f64…` de la campagne est exactement celui de `p213_config.json` (SHA `2347c4b6…`) avec deux changements : `max_epochs` 16 → 8 et `seeds` [2613, 2614, 2615] → [2613, 2614]. Aucune autre dérive de configuration.
- **Provenance** : T1-T3 partent des poids P2.10 (SHA-256 `64b3f221…`, identique à `unet-p210.pt` des résultats P2.10 et à celui du paquet) ; T4 est aléatoire ; 1 309 éléments d'entraînement et 319 de validation interne ; chargement strict de chaque `best_candidate.pt` dans `MobileSmallUNet`. Colab : torch 2.14.1+cu130 avec AMP (local : 2.15 CPU).
- **Écarts au protocole P2.13**, documentés : deux graines au lieu de trois et 8 époques au lieu de 16 (durée 3 367 s au lieu des 1,4-2,3 h estimées). **Aucun arrêt anticipé** n'a eu lieu (`max_epochs` partout) et aucune époque n'a satisfait l'éligibilité P2.10 : aucun `best_eligible.pt`, tous les points retenus sont des `best_candidate.pt`. La réduction rend T4 (initialisation aléatoire) sous-entraîné ; elle ne peut pas inverser le verdict DEV mais limite la portée de la comparaison T4.

## 2. Comparaison T1-T4 sur VAL (étape 3, règle [p214-selection-rule.json](../../data/p212_public_proxy_v2/p214-selection-rule.json), écrite avant les statistiques)

Mesures à la résolution native, quadrilatères officiels non revus par un humain, géométrie `pad_top_left`, moyennes des deux graines (6 documents) :

| Bras | IoU | Dice | Rappel | Précision | Contours 3 px | Faux positifs VAL | Écart IoU entre graines |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| T1 | 0,849 | 0,910 | 0,861 | 0,986 | 0,555 | 0/6 et 0/6 | 0,034 |
| **T2** | **0,895** | **0,943** | **0,963** | 0,928 | 0,667 | 0/6 et 0/6 | **0,016** |
| T3 | 0,894 | 0,942 | 0,917 | 0,976 | 0,651 | 0/6 et 0/6 | 0,021 |
| T4 | 0,483 | 0,525 | 0,503 | 0,828 | 0,355 | 3/6 et 1/6 | 0,854 |

Contrôles de validité (G0) : T1-T3 passent pour les deux graines (perte finie, ONNX autonome et parité ≤ 1e-3, IoU synthétique interne ≥ 0,90 à l'époque retenue, donc pas d'oubli catastrophique). **T4 échoue** : graine 2613 à 0,86 de IoU synthétique interne, graine 2614 **effondrée** (IoU VAL 0,056).

Règle appariée contre T1 (bootstrap par document, 10 000 tirages) : **T2** ΔIoU +0,046 [0,009 ; 0,109], Δrappel +0,102 [0,059 ; 0,176], mêmes signes aux deux graines, écart de graines 0,016 : **qualifié**. **T3** ΔIoU +0,045 [0,022 ; 0,089], Δrappel +0,055 : **qualifié**. T4 non qualifié. Départage prévu : meilleur IoU de la pire graine : T2 0,887 contre T3 0,883 (écart de 0,004, non significatif ; le choix suit la règle sans arbitrage). Graine dans le bras : meilleur score de validation interne (non VAL, non DEV) : **2613** (0,927 contre 0,922).

Les faux positifs VAL suivent la définition P2.5 (détection d'un quadrilatère d'au moins 8 % de l'image) ; le « fp » de l'historique d'entraînement (pixel isolé) valait 0,83 et n'a aucun rapport.

## 3. Candidat figé avant tout DEV (étape 4)

[p214-candidate-freeze.json](../../data/p212_public_proxy_v2/p214-candidate-freeze.json) (12:28:07 UTC, avant l'événement du registre DEV) :

| Élément | SHA-256 |
| --- | --- |
| Checkpoint `T2-seed2613/best_candidate.pt` | `b61dfd903b3e5514faec89165e5f6e9f0a168208e18918b9cc57942465c477ee` |
| ONNX `T2-seed2613-512.onnx` | `935b49d9dda9308f91400b856b0bc228552a8ac713a82d8d3e47dd4fb43258c5` |
| Règle de sélection | `949bff3c1f0857e83a51d40e23295309b73c34245f4ba3584e38d16e650f7e92` |

DEV a été noté **une seule fois** ([dev-scoring-ledger.json](../../data/p212_public_proxy_v2/dev-scoring-ledger.json), événement autorisé par votre demande de qualification) : candidate, OpenCV, P2.8 et P2.10 sur le DEV public v2 (30 positives, 7 négatives), candidate sur les deux DEV synthétiques gelés. Aucun autre point de contrôle n'a été noté sur DEV. Conséquence : la porte IA [gate-p213-v2-ai.json](../../data/p212_public_proxy_v2/gate-p213-v2-ai.json), qui exigeait un DEV intact, est désormais historique ; je ne l'ai pas rejouée.

## 4. Résultats DEV (étapes 4 et 6) face aux seuils inchangés

Seuils : IoU ≥ 0,85, Dice ≥ 0,92, rappel ≥ 0,95, contours ≥ 0,90, faux positifs ≤ 2 %, latence médiane/p95 ≤ 150/300 ms, RAM ≤ 4 Go, robustesse ≥ 99 %.

| Partition | Méthode | IoU | Dice | Rappel | Contours | Faux positifs | Détection |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **DEV public** (fond encombré) | **Candidate ONNX** | **0,209** | 0,312 | 0,230 | 0,123 | 1/7 | **0,07** |
| | OpenCV | 0,000 | 0,000 | 0,000 | 0,000 | 3/7 | 0,00 |
| | P2.8 (remplissage) | 0,181 | 0,305 | 0,805 | 0,029 | 5/7 | 1,00 |
| | P2.10 (remplissage) | 0,168 | 0,284 | 0,576 | 0,047 | 3/7 | 1,00 |
| **DEV synthétique historique** | **Candidate ONNX** | **0,977** | 0,988 | 0,984 | **0,845** | **21/48 (43,8 %)** | 1,00 |
| | P2.10 stocké | 0,898 | 0,937 | 0,904 | 0,739 | 50 % | - |
| **DEV synthétique nouveau** | **Candidate ONNX** | **0,971** | 0,985 | 0,978 | **0,806** | 0/120 | 1,00 |
| | P2.10 stocké | 0,796 | 0,869 | 0,799 | 0,577 | 0 % | - |

Les valeurs P2.8/P2.10/OpenCV des DEV synthétiques sont celles du run P2.10 stocké (route rectangulaire) ; sur le DEV public, P2.8/P2.10 sont rejoués en `pad_top_left` (la route rectangulaire donne les mêmes ordres de grandeur : IoU 0,187 et 0,171).

**Lecture.** Sur les DEV synthétiques, la candidate dépasse nettement P2.10 et franchit IoU, Dice et rappel, mais **échoue aux contours 3 px (0,81-0,85 < 0,90)** et, sur le DEV historique, aux **faux positifs (21 frames sur 48, 3 sources sur 3 de `negative_distractor`)**. Sur le DEV public, elle **ne détecte quasiment rien** sur le fond 05 : bureau encombré, pile de feuilles, marqueur, mandarine, jamais vus à l'entraînement (TRAIN = fonds 01-03, VAL = 04), alors que le VAL blanc sur blanc est maîtrisé. Les masques prédits sont des taches dispersées sur le bureau ([planche](../../data/p212_public_proxy_v2/p214-captures/dev-candidate-echecs-reussites-negatives.jpg)). Les six documents échouent (IoU de 0,06 à 0,41). L'amélioration de T2 sur VAL ne se transfère donc pas à un fond inconnu : **c'est le risque annoncé dans P2.13** (l'encombrement n'était pas appris).

## 5. Latence, RAM, parité, coins, robustesse (étape 5)

| Mesure | Valeur | Seuil |
| --- | ---: | ---: |
| Latence médiane (pipeline complet 1920 × 1080, ONNX, 2 fils) | **0,294 s** | ≤ 0,150 : **échec** |
| Latence p95 | **0,337 s** | ≤ 0,300 : **échec** |
| Pic RSS du processus | 0,91 Go | ≤ 4 Go : réussi |
| Parité ONNX/PyTorch (écart max des logits, images DEV et VAL) | 2,0e-4 | ≤ 1e-3 : réussi (aussi 7,5e-5 en export Colab) |
| Robustesse (frames traitées sans erreur) | 565/565 (DEV public + deux DEV synthétiques) | ≥ 99 % : réussi |

[p214-performance.json](../../data/p212_public_proxy_v2/p214-performance.json). Machine à 12 cœurs logiques limitée à 2 fils ; le jeu d'images est en pleine HD, plus coûteux que les 640 × 480 synthétiques. Erreur de coins (descriptive, sans seuil) : VAL **61 px en moyenne (médiane 46)** à 1920 px, DEV synthétique 18 px ; DEV public 115 px mais sur 2 frames détectées seulement.

**Conditions difficiles (DEV synthétique, IoU par scénario)** : référence 0,99, perspective 0,98-0,99, faible lumière 0,97-0,98, flou 0,97, éblouissement 0,98, occultation 0,94-0,96, fond encombré 0,95-0,96. **Distracteurs rectangulaires** : 0/120 faux positifs sur le nouveau DEV (livres, boîtes, tablettes, écrans, rectangles) mais **21/24 sur `negative_distractor` du DEV historique**, et 1/7 sur le DEV public (un portrait devant une bibliothèque). La robustesse synthétique ne couvre pas le fond réel encombré.

## 6. Limites statistiques et statut des preuves (étape 6)

- **Négatifs** : 7 sur le DEV public, faux positif observé 1/7 (14 %), intervalle de Clopper-Pearson à 95 % [0,4 % ; 57,9 %] ; 6 sur VAL, 0/6 donne une borne haute unilatérale de 39 % ; DEV synthétique nouveau 0/120 frames (borne haute 3,0 %, mais seulement 15 sources : 18,1 % par source) ; historique 3 sources sur 6 en échec (borne haute par source 84,7 %). Aucun de ces nombres ne démontre ≤ 2 %. [p214-statistics.json](../../data/p212_public_proxy_v2/p214-statistics.json).
- **Positives** : 6 documents par partition publique, un seul fond en DEV, étiquettes officielles **non validées par un humain**, bords de pile DEV incertains (plafond d'IoU ≈ 0,91 si un bord est faux de 40 px) : l'échec à 0,21 est bien au-delà de cette incertitude.
- **Corpus public, pas de factures** : SmartDoc est un jeu de pages non financières ; les DEV synthétiques viennent du même générateur que le TRAIN. **Ces résultats sont expérimentaux. Ils ne qualifient aucun usage métier sur de vraies factures**, que P2.15 exige.
- Deux graines seulement : la variabilité inter-graines (écart d'IoU VAL 0,016 pour T2) est indicative.

## 7. Décision P2.15

| Niveau | Décision | Motif |
| --- | --- | --- |
| Adoption opérationnelle | **NO-GO** | IoU, Dice, rappel et contours sous les seuils sur le DEV public ; contours < 0,90 sur les deux DEV synthétiques ; faux positifs 43,8 % sur le DEV historique ; latence 294/337 ms contre 150/300 ms ; aucune validation sur factures réelles. |
| Intégration expérimentale dans VeriFlow X (même derrière un drapeau) | **NO-GO** | le modèle ne détecte pas la page sur un fond encombré réel et ferait pire que l'absence de détection ; l'intégration ne produirait aucune information exploitable que le banc hors ligne ne donne déjà. |
| Poursuite de la R&D hors produit | **GO avec réserves** | T2 prouve que l'augmentation photométrique/échelle améliore VAL ; la voie suivante est identifiée. |

**Blocages** : fond encombré non appris ; latence ×2 ; contours à 3 px ; faux positifs `negative_distractor` ; absence de factures réelles et de revue humaine.

**Pistes sans toucher aux seuils (à autoriser séparément)** : entraîner avec un fond encombré en TRAIN et valider par « un fond laissé de côté » (validation croisée prévue en P2.13 phase 2, non préparée), reprendre les 16 époques et la troisième graine, réduire la latence (résolution d'entrée plus basse, quantification, plus de fils, à re-valider en parité), constituer le corpus de factures réelles du protocole P2.12 initial.

## 8. Livrables et tests exécutés

- Évidences : [p214-verification.json](../../data/p212_public_proxy_v2/p214-verification.json), [p214-val-evaluation.json](../../data/p212_public_proxy_v2/p214-val-evaluation.json), [p214-selection.json](../../data/p212_public_proxy_v2/p214-selection.json), [p214-candidate-freeze.json](../../data/p212_public_proxy_v2/p214-candidate-freeze.json), [p214-dev-evaluation.json](../../data/p212_public_proxy_v2/p214-dev-evaluation.json), [p214-performance.json](../../data/p212_public_proxy_v2/p214-performance.json), [p214-statistics.json](../../data/p212_public_proxy_v2/p214-statistics.json) ; comparatif [p214-comparison.csv](../../data/p212_public_proxy_v2/p214-comparison.csv) (26 lignes, VAL, DEV public, DEV synthétiques) ; captures dans `data/p212_public_proxy_v2/p214-captures/` (DEV : 4 échecs, 4 meilleurs, 4 négatives ; VAL : pire, médian, meilleur).
- Code : [p214_qualify.py](../../scripts/v3_cv/p214_qualify.py) (étapes `verify`, `val`, `select`, `freeze`, `dev`, `perf`, chacune refusant d'être rejouée hors ordre : le gel et le registre DEV sont à usage unique), [p214_report.py](../../scripts/v3_cv/p214_report.py).
- **Tests** : [test_p214.py](../../scripts/v3_cv/test_p214.py), 10 tests exécutés sur les preuves réelles, tous verts : intégrité de l'archive, huit exécutions et ONNX autonomes, seuils inchangés, sélection conforme à la règle, gel antérieur à l'événement DEV et conforme aux fichiers, DEV public sans ligne hors DEV, ONNX = PyTorch, parité, CSV complet, absence de toute référence au TEST. Les tests P2.12/P2.13 (63) restent verts.
- Correction en cours de route : un premier calcul de l'erreur de coins comparait des coins non ordonnés (575 px, artefact : les noms tl/tr/br/bl de SmartDoc suivent la page, pas l'image). Corrigé avant le gel ; la sélection, qui n'en dépend pas, est inchangée.
