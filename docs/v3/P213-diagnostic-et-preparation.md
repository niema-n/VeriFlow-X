# P2.13 — Diagnostic ciblé et préparation du nouvel entraînement U-Net MobileNetV3-Small

22 décembre 2026. **Aucun entraînement réel lancé**, aucun accès à TEST, DEV ni noté ni livré dans le paquet, aucun seuil modifié, aucun backend touché, aucun commit. Données de diagnostic : TRAIN et VAL seulement ([p213-diagnostic.json](../../data/p212_public_proxy_v2/p213-diagnostic.json)). Cadre : [stratégie](P213-strategie-entrainement.md), [clôture IA P2.12](P212-cloture-experimentale-ia.md) (GO avec réserves, labels non validés par un humain).

## 1. TRAIN synthétique contre TRAIN SmartDoc (848 positives synthétiques, 237 SmartDoc)

| Axe | Synthétique (médiane, p10-p90) | SmartDoc TRAIN | KS |
| --- | --- | --- | ---: |
| Surface relative de la page | **0,385** (0,24-0,41) | **0,102** (0,076-0,144) | 1,00 |
| Résolution / format | 640 × 480 (4:3) | 1920 × 1080 (16:9) | 1,00 |
| Perspective (haut/bas, log) | 0,11 (0-0,60) | 0,17 (0,13-0,22) | 0,61 |
| Luminosité de la page (0-255) | **234** (68-248) | **182** (161-195) | 0,72 |
| Contraste page / pourtour | **157** niveaux | **26** niveaux (VAL : **2,5**) | 0,72 |
| Fond : écart-type du gris hors page | **5,9** | **31** | - |
| Densité de contours du fond | 0,004 | 0,006 | 0,29 |
| Solidité du masque (occultation) | 1,0 ; **0,54-0,61** pour 112 images « occlusion » | 1,0 (étendue, occultation comprise) | 0,46 |

Le TRAIN synthétique montre des pages 3,8 fois plus grandes en surface, très contrastées, centrées, sur des fonds quasi unis. SmartDoc : pages petites, contraste faible, fonds texturés ; le VAL (fond 04, blanc sur blanc) est **hors** de la plage vue en TRAIN (contraste 2,5 contre p10 = 9,9). Deux scénarios synthétiques d'occultation (13 % des positives) ont un masque de **surface visible**, alors que les masques SmartDoc couvrent l'**étendue** de la page : sémantiques contradictoires. Décision préenregistrée dans la configuration : les masques synthétiques sont remplacés par leur enveloppe convexe (`synthetic_extent: true`).

## 2. Cause du score nul d'OpenCV sur VAL

Rejeu instrumenté de `baseline.detect` (Canny 40/120) : sur les 30 positives VAL, **0 détection** (29 fois aucun contour dans la fenêtre d'aire 8-92 %, 1 fois non quadrilatère). Contraste médian page/pourtour : **2,5 niveaux de gris** contre 24,6 sur un contrôle de 30 frames TRAIN, où OpenCV détecte 15 frames sur 30 (IoU 0,49). Un Canny adaptatif ne change rien sur VAL (IoU 0,00). La cause est donc le **contraste** du fond 04, pas un bogue : les contours de la page n'existent pas pour Canny, et ils fermaient mal même en TRAIN.

Vérification de cohérence : masques égaux aux quadrilatères officiels sur toutes les frames TRAIN et VAL ; aller-retour `pad_top_left` du masque, IoU ≥ 0,978 (moyenne 0,983, 45 frames) ; métrique d'identité = 1,0 ; masque décalé de 30 px = 0,88 comme attendu. Le zéro n'est ni un défaut de masque, ni de géométrie, ni de métrique.

## 3. Mode d'échec des U-Net sur VAL (sonde diagnostique)

| Modèle | IoU plein cadre | précision | rappel | aire prédite / vraie | IoU si page recadrée à 38 % |
| --- | ---: | ---: | ---: | ---: | ---: |
| U-Net P2.8 | 0,257 | 0,265 | 0,894 | **3,7** | 0,473 |
| U-Net P2.10 | 0,225 | 0,244 | 0,683 | 3,0 | 0,382 |

Les modèles **sur-segmentent** (masque 3 à 4 fois trop grand, rappel correct). Ramener la page à la surface synthétique (oracle de diagnostic utilisant le masque VAL, jamais une méthode) fait **presque doubler** l'IoU : l'échelle explique environ la moitié de l'écart ; le reste vient du contraste, des fonds texturés et de la photométrie. L'hypothèse d'échelle est confirmée comme cause partielle, pas unique.

## 4. Chargeur du corpus public ([p213_data.py](../../scripts/v3_cv/p213_data.py))

TRAIN uniquement (`DEV` et `TEST` lèvent `PermissionError`, VAL réservé au rapport), exclusions IA appliquées (268 images : 237 positives, 31 négatives), empreintes de chaque image et masque vérifiées, négatives = masque nul (les masques d'objets Open Images ne sont jamais des cibles), annotations officielles intactes, validation interne **par source** (1 document SmartDoc sur 6 et 1 groupe de négatives sur 6 mis de côté ; 1 source synthétique sur 5). Effectifs : public TRAIN 196 + 25, public validation interne 41 + 6, synthétique TRAIN 680 + 408, synthétique validation interne 168 + 104, rapport VAL 36.

## 5. Expériences, augmentations, géométrie ([p213_config.json](../../scripts/v3_cv/p213_config.json))

Géométrie **`pad_top_left` 512** à l'entraînement, à l'évaluation et à l'export (identique octet à octet au prétraitement de déploiement, testé). Rejeu synthétique 1:1 ; pondération des négatives 1,5 (3,0 en T3), faible lumière synthétique 2,0.

| Bras | Initialisation | Augmentation | Négatives |
| --- | --- | --- | ---: |
| T1 | P2.10 | retournement, rotation ±12°, gain/biais (P2.10) | 1,5 |
| T2 | P2.10 | T1 + faible lumière, gamma, température de couleur, bruit, flou de bougé, contraste global réduit, **fond tiré vers la couleur de la page** (blanc sur blanc, 35 %), zoom arrière du synthétique (page à 8-25 %), zoom avant SmartDoc, occulteurs collés (masque inchangé) | 1,5 |
| T3 | P2.10 | T1 | **3,0** |
| T4 | aléatoire | T1 | 1,5 |

Trois graines (2613-2615). Sélection d'époque : 0,5 × IoU validation interne publique + 0,5 × IoU validation interne synthétique ; éligibilité P2.10 inchangée (rappel ≥ 0,95, faux positifs ≤ 2 %), repli sur le meilleur candidat. Non préparé : la validation croisée par fond (phase 2).

## 6. Pipeline, notebook, paquet

[p213_train.py](../../scripts/v3_cv/p213_train.py) (arrêt anticipé à patience 4 après 5 époques, arrêt sur perte non finie, budget 900 s par exécution et 18 000 s par campagne, règle de sur-apprentissage, reprise sur `last.pt`, rapport VAL à résolution d'origine avec bootstrap par document, **export ONNX 512 et parité PyTorch/ONNX ≤ 1e-3**), [p213_run.py](../../scripts/v3_cv/p213_run.py) (refuse la campagne sans `--i-have-p214-authorisation` et sans GPU), [P213_Colab_UNet.ipynb](../../scripts/v3_cv/P213_Colab_UNet.ipynb) (vérification de l'archive, dry-run, mini-pilote, **cellule de campagne verrouillée** par `AUTHORISE_P214 = False`, archive des résultats avec empreintes). Paquet : `%LOCALAPPDATA%\VeriFlowX-P213\P213-colab-input.zip`, 465 271 629 octets, SHA-256 `600ae59bed47371eed3a330559eab0b3f1a941d5c43a99193b48f3deae5b404c` ; 3 302 fichiers vérifiés un à un ; TRAIN + VAL (pages à 960 px, masques recalculés depuis les coins officiels) + synthétique + poids P2.10 ; **aucun fichier DEV** (testé).

## 7. Vérifications exécutées

- 20 tests ciblés ([test_p213.py](../../scripts/v3_cv/test_p213.py)) : refus de DEV/TEST/hash altéré, exclusions, masque nul des négatives, identité avec le prétraitement de déploiement, alignement image/masque sous transformation, sémantique d'étendue, règles d'arrêt et budgets, masse égale public/synthétique du tireur, refus de campagne sans autorisation, absence de DEV dans le paquet. Tous passent, plus 43 tests P2.12 existants (63 au total).
- **Dry-run CPU** depuis le ZIP extrait : T1 et T2, 12 images, 2 époques, validation, rapport VAL, export ONNX 512 et **parité vraie** ; deux exécutions donnent des résultats identiques. Ce n'est pas un entraînement (≈ 8 pas) : ses scores n'ont aucune valeur.
- Contrôle visuel de 8 échantillons augmentés : masques alignés, pages à 10-20 % de l'image.

## 8. Budget GPU estimé (T4, à confirmer par le mini-pilote)

Mesure de référence P2.10 : ≈ 20 ms par paire et par époque à 256 px sur T4 ; à 512 px, ≈ 80 ms (non mesuré). Époque réelle : 442 échantillons (2 × 221 publics) ⇒ ≈ 35 s d'entraînement + 8 s de validation ≈ **43 s**, soit ≈ 11,5 min pour 16 époques (limite 15 min) et ≈ 7 min avec arrêt anticipé. 12 exécutions : **≈ 1,4 h typique, 2,3 h au pire**, plus ≈ 15 min d'export et de rapports ; plafond conservé à 5 h (18 000 s) pour trois sessions Colab reprenables. Le mini-pilote (1 époque, 100 paires, cellule 4) remplace ces chiffres ; si le projeté dépasse 900 s par exécution, réduire les graines à 2 avant la cellule 6.

## 9. Commandes

```powershell
$py = "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe"
& $py -m unittest scripts.v3_cv.test_p213                                   # tests ciblés
& $py -m scripts.v3_cv.p213_bundle package ; & $py -m scripts.v3_cv.p213_bundle zip   # reconstruire le paquet
# dry-run CPU (aucun entraînement) depuis le dossier du paquet :
& $py -m scripts.v3_cv.p213_run --package . --out ..\dry --dry-run
# Colab : téléverser P213-colab-input.zip dans Mon Drive/VeriFlowX-P213/, ouvrir P213_Colab_UNet.ipynb, GPU T4,
# exécuter les cellules 1 à 5 (dry-run, mini-pilote). La cellule 6 reste verrouillée.
```

## 10. Critères de validation du prochain entraînement

**Avant le lancement** : autorisation écrite de P2.14 ; mini-pilote : projection ≤ 900 s par exécution ; dry-run Colab réussi ; empreinte de l'archive conforme. **Validité d'une exécution** : perte finie ; ≥ 5 époques ; export ONNX avec parité ≤ 1e-3 ; rapport VAL produit ; IoU de validation interne synthétique ≥ 0,90 (pas d'oubli catastrophique). **Retenue d'un bras** : appariée par graine contre T1, écart d'IoU VAL > 0 avec intervalle bootstrap par document excluant zéro, rappel non dégradé, pas de faux positif VAL supplémentaire. **Interprétation** : DEV n'est pas noté ; les seuils P2.5 (IoU 0,85...) restent ceux de P2.15 ; les VAL ne sont pas revus par un humain ; atteindre ces seuils sur SmartDoc ne qualifierait pas le produit.

## 11. Décision

**GO technique pour lancer le mini-pilote Colab (cellules 1-5) ; NO-GO pour l'entraînement réel tant que P2.14 n'est pas autorisé.** Le pipeline est vérifié de bout en bout sur CPU, le paquet est sain et sans DEV, le budget est borné. Réserves : VAL non revu par un humain, DEV à bords de pile incertains, pages SmartDoc non financières, le temps GPU réel inconnu avant le mini-pilote, l'échelle n'expliquant qu'environ la moitié de l'échec (un gain modeste est probable ; atteindre IoU 0,85 n'est pas prévisible).
