# P2.12 — Clôture expérimentale par qualification automatisée assistée par IA

22 décembre 2026. **Décision : GO AVEC RÉSERVES pour préparer P2.13** (ablations et stratégie, sans entraînement). Ce n'est **pas** une validation humaine : le protocole humain ([alt-protocol-v1](../../data/p212_public_proxy_v2/alt-protocol-v1.json)) reste **PENDING** et intact ; P2.12 sur factures réelles reste ouvert. Aucun TEST, aucun scoring DEV, aucun seuil modifié, aucun backend modifié, aucun entraînement, aucun commit.

## Protocole alternatif distinct

[alt-protocol-v2-ai.json](../../data/p212_public_proxy_v2/alt-protocol-v2-ai.json) (2.0.0, autorisé par votre instruction du 22 décembre). Il reprend les contrôles d'intégrité, d'indépendance, de parité, de géométrie et de marge de progrès du protocole humain, remplace la revue humaine par cinq contrôles de traçabilité (R1-R5), et plafonne la décision à **GO avec réserves** : un GO sans réserve est inatteignable sans validation humaine. Un GO, quel qu'il soit, n'ouvre que la préparation CPU de P2.13 ; P2.14 (entraînement) et P2.15 (qualification) exigent leurs propres autorisations et des factures réelles.

## Registre de décisions IA ([csv](../../data/p212_public_proxy_v2/ai-decision-register-v2.csv), [en-tête](../../data/p212_public_proxy_v2/ai-decision-register-v2.json))

172 décisions, une par image pré-revue : **140 acceptées**, **30 acceptées avec réserve** (les 30 positives DEV, dont 4 `EYEBALL_RESIDUAL`), **2 exclues**. Chaque ligne porte le motif, la nature des preuves (planches 400 × 300, recadrages natifs, vignettes de bords ×2,5), les empreintes SHA-256 des entrées, l'horodatage, `decided_by = AI-assisted protocol` et **`human_signature = none`**. Aucun identifiant de relecteur humain n'est rempli, aucun `review-decisions-v2.csv` ni `review-qc-v2.json` n'a été créé : `p212_review_apply` refuserait d'ailleurs tout identifiant de type IA.

## Quadrilatères officiels conservés

Zéro correction appliquée. Le contrôle géométrique automatique avait produit 21 propositions de bord ; la passe visuelle n'en avait gardé que 4, et celles-ci ont été réfutées en pleine résolution. Elles sont consignées comme telles. La seule action de l'IA sur un label est l'exclusion de deux **négatives**.

## Deux négatifs exclus ([exclusions-v2.json](../../data/p212_public_proxy_v2/exclusions-v2.json))

| Image | Partition | Justification |
| --- | --- | --- |
| `openimages_55d391da105421e9` | TRAIN | livre ouvert, deux pages pleines de texte et de photos : même nature visuelle que les positives SmartDoc de type magazine ; un masque vide contredirait la supervision positive |
| `openimages_ba965d3fd74e1e61` | VAL | page de livre imprimée plein cadre, indiscernable d'un document cible par l'apparence |

Le manifeste et ses empreintes restent immuables ; les consommateurs soustraient cette liste (ensemble effectif).

## Incertitude des bords occultés sur DEV ([dev-edge-uncertainty-v2.json](../../data/p212_public_proxy_v2/dev-edge-uncertainty-v2.json))

Fond 05 : pile de feuilles, marqueur, mandarine, surligneur, câble. Les bords extérieurs sont sur le bord de la page ; les bords partagés avec la pile sont **indécidables** (même teinte que les feuilles du dessous), jusqu'à ≈ 40 px. Plafond d'IoU théorique si **un** bord de pile est décalé de 40 px : médiane **0,912**, minimum 0,902 sur les 30 frames ; deux bords décalés donneraient ≈ 0,83, sous le seuil 0,85. Conséquence : DEV peut classer des méthodes et révéler des échecs grossiers, **pas certifier** l'IoU ni les contours à 3 px sur les frames à bords de pile. Les seuils ne sont pas modifiés.

## Contrôles exécutés

- **Qualité/intégrité** : archive MD5 officiel, manifeste (hashes, masques reconstruits depuis les coins, droits individuels), règles gelées : réussis.
- **Partitions (ensemble effectif, 341 images)** : TRAIN 268 (237 + 31), VAL 36 (30 + 6), DEV 37 (30 + 7) ; 49 / 12 / 13 sources indépendantes ; 18 / 6 / 6 documents physiques ; aucune fuite ; les quatre familles de négatifs présentes dans chaque partition ; minima du protocole respectés ([coverage-effective-v2.json](../../data/p212_public_proxy_v2/coverage-effective-v2.json)).
- **Parité PyTorch/ONNX** : réussie (5,4e-6 et 3,5e-4 ≤ 1e-3), déjà établie sur 343 images.
- **Gel de la géométrie** (règle écrite avant mesure : IoU moyen des deux U-Net sur VAL, égalité à 0,005 près départagée par le rappel) : **`pad_top_left`** (IoU moyen 0,241 ; rappel 0,788). Les quatre géométries sont dans 0,016 d'IoU, le plus mauvais étant `pad_center` ; c'est celle du déploiement ONNX 512 × 512, sans export dynamique requis. [geometry-decision.json](../../data/p212_public_proxy_v2/geometry-decision.json), avec la mention « masques VAL non revus par un humain ».
- **VAL** ([baseline-val-v2-ai.json](../../data/p212_public_proxy_v2/baseline-val-v2-ai.json)), réutilisation du calcul déjà fait sur les mêmes quadrilatères, sans relance : OpenCV IoU 0,000 ; U-Net P2.8 `pad_top_left` IoU 0,257 [0,204-0,308], rappel 0,894 ; U-Net P2.10 IoU 0,225 [0,151-0,298], rappel 0,683, contre IoU 0,85, Dice 0,92, rappel 0,95, contours 0,90. Le meilleur modèle échoue sur IoU, Dice et contours avec un intervalle bootstrap par document entièrement sous les seuils, sous toutes les géométries : **la marge de progrès existe et n'est pas un artefact de prétraitement** (E1, E2). Les faux positifs (6 négatifs) ne sont pas exploités.
- **DEV** non noté : [dev-scoring-ledger.json](../../data/p212_public_proxy_v2/dev-scoring-ledger.json) sans événement.

## Porte P2.13 : 15 contrôles réussis, aucun échec ([gate-p213-v2-ai.json](../../data/p212_public_proxy_v2/gate-p213-v2-ai.json))

A1-A4, B, D1, D2, E1-E3 et R1-R5 : tous **pass**. Décision : **GO AVEC RÉSERVES**. Le verdict humain ([gate-p213-v1.json](../../data/p212_public_proxy_v2/gate-p213-v1.json)) reste **PENDING** (C1-C4, D2 et E1-E2 en attente d'une revue humaine ; le gel de géométrie sous protocole IA n'y compte pas).

## Réserves permanentes

1. Les labels sont les annotations officielles SmartDoc, jamais validées par un relecteur humain.
2. Bords de pile DEV indéterminés jusqu'à ≈ 40 px ; 4 frames `eyeball` laissées non résolues.
3. Pages SmartDoc non financières, négatives fixes, 6-7 négatifs par partition : aucun test du critère de faux positifs à 2 %. Les échecs mesurés sur VAL tiennent peut-être aussi au décalage de domaine (pages à 10-14 % de l'image) : c'est une hypothèse, que P2.13 doit tester, pas un fait.

## Ce que P2.13 peut faire maintenant, et pas encore

Maintenant (CPU, sans entraînement) : mesurer la part d'image occupée par la page dans le TRAIN synthétique, écrire le chargeur TRAIN-only du manifeste v2 en soustrayant les exclusions, préparer le mini-pilote et les bras T1-T4 de [P213-strategie-entrainement.md](P213-strategie-entrainement.md) avec la géométrie `pad_top_left`. Pas encore : lancer un entraînement (P2.14 exige votre autorisation distincte), noter DEV, ou revendiquer une performance sur factures. Si vous validez un jour les images, l'export de l'interface et `p212_review_apply` ouvrent le verdict humain sans rien refaire.
