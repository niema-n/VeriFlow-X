# P2.12 — Pré-revue visuelle assistée par IA (172 images CVAT)

22 décembre 2026. Outil d'aide à **votre** décision : rien n'est validé tant que vous n'avez pas exporté le CSV humain. Aucune annotation CVAT ni DEV modifiée, aucune prédiction U-Net utilisée, aucun scoring DEV, aucun entraînement, aucun commit.

## Ce qui a été fait

1. **Contrôles géométriques** ([p212_ai_prereview.py](../../scripts/v3_cv/p212_ai_prereview.py)) : convexité, aire, et pour chacun des 4 bords la plus forte transition d'intensité le long de la normale (±14 px à 960 px de large). Résultat brut : [ai-prereview-geometry-v2.csv](../../data/p212_public_proxy_v2/ai-prereview-geometry-v2.csv). **Limite constatée** : sur les pages blanches sur table claire (VAL) et dans le bureau encombré (DEV), le critère est non concluant (support médian des arêtes 0,15-0,18) ; ses propositions « snappent » sur la zone imprimée des magazines et sur la bande de code-barres des brevets. Il n'est donc **jamais appliqué seul**.
2. **Passe visuelle sur 172 images** par planches de découpes 400 × 300 avec le quadrilatère superposé (16 planches) : [ai-visual-verdicts-v2.json](../../data/p212_public_proxy_v2/ai-visual-verdicts-v2.json).
3. **CSV de pré-revue IA** (distinct du CSV humain) : [ai-prereview-v2.csv](../../data/p212_public_proxy_v2/ai-prereview-v2.csv).

## Résultats

| Partition | Positives conformes | Corrections proposées | Décision humaine | Négatives conformes | Négatives à trancher |
| --- | ---: | ---: | ---: | ---: | ---: |
| DEV (task 50) | 0 | 0 | **30** | 7 | 0 |
| VAL (task 51) | **30** | 0 | 0 | 6 | 1 |
| TRAIN-échantillon (task 52) | 66 | 0 (les 4 propositions ont été réfutées, voir plus bas) | 0 | 28 | 4 |

- **VAL** : les 30 quadrilatères suivent les quatre bords physiques, y compris les bords blanc sur blanc.
- **DEV** : tout est laissé à votre décision. Fond 05 : pile de feuilles sous la page cible, marqueur, mandarine, surligneur et câble qui la traversent. Il faut confirmer que le polygone suit la feuille du dessus ; plusieurs images montrent un polygone à quelques pixels de la feuille visible, ce que la vignette ne tranche pas. L'occultation est attendue partout (cases `occluded` et `cluttered_background`).
- **TRAIN** : 4 corrections avaient été proposées ; elles sont toutes **réfutées** à la résolution native (section ci-dessous).
- **Négatives** : aucune image ne montre de facture ni de page cible. Cinq cas à trancher (partitions sur orgue et clavecin, deux couvertures de livres de cuisine, deux livres ouverts à texte imprimé) ; un relève de VAL, quatre de TRAIN (filtre « Avis IA : human_decision » + « négatives »).
- Indices de flou (non cochés) : 9 images TRAIN.

## Votre confirmation par lots (≈ 20-30 min)

Ouvrir `%LOCALAPPDATA%\VeriFlowX-P212-public\corpus-v2\review-ui\index.html` (aucun serveur, 172 cartes, tri : décisions humaines, corrections, conformes). Saisir **votre** identifiant relecteur (jamais prérempli), filtrer par partition et avis IA, ouvrir les vignettes qui vous semblent douteuses (clic = agrandissement), puis « Accepter les cartes affichées non décidées » pour les lots conformes. Le bouton d'export est refusé sans identifiant ; il produit `review-decisions-v2-human.csv` (horodaté par ligne). Pour un polygone à corriger à la main : « Refuser / à corriger dans CVAT » (l'image est alors écartée du VAL revu, et vous pouvez fournir un export CVAT à la place).

Ensuite, dans PowerShell :

```powershell
$py = "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe"
& $py -m scripts.v3_cv.p212_review_apply apply --human-csv "$env:USERPROFILE\Downloads\review-decisions-v2-human.csv"
& $py -m scripts.v3_cv.p212_review_apply evaluate
```

`apply` refuse un fichier sans identifiant saisi, sans horodatage, ou avec un identifiant du type « ai », puis écrit les XML revus (construits uniquement depuis vos décisions) et lance le QC. `evaluate` mesure OpenCV et les U-Net sur le **VAL revu seul**, gèle la géométrie par la règle écrite (IoU moyen des deux modèles, égalité à 0,005 près départagée par le rappel) et lance la porte P2.13. Je peux aussi les exécuter dès que vous m'indiquez le chemin du CSV.

## Passe pleine résolution sur les 39 cas résiduels (mise à jour)

Les 30 positives DEV, les 4 corrections proposées et les 5 négatives signalées ont été revus à la résolution native (recadrages sans réduction, puis vignettes de bords ×2,5). Aucun scoring, aucun U-Net, aucun accès à CVAT (non nécessaire : les polygones importés sont ceux du manifeste, déjà vérifiés à 0,0000 px) ; preuves dans [ai-visual-verdicts-v2.json](../../data/p212_public_proxy_v2/ai-visual-verdicts-v2.json) (`full_resolution_pass`, `rejected_corrections`).

| Cas | Constat en pleine résolution | Recommandation IA |
| --- | --- | --- |
| 4 corrections TRAIN | **Toutes réfutées** : le quadrilatère officiel est sur le bord de la page ; ma proposition entaille la marge blanche, une colonne sombre ou le texte. Mon verdict antérieur « bord 15-30 px hors page » sur `c_tax003_background03_0002` était faux. | garder le quadrilatère officiel (`accept`) ; **aucune correction retenue** |
| 30 DEV | Les bords extérieurs (page contre bureau) sont sur le bord de la page. Les bords partagés avec la **pile de feuilles** ne sont pas décidables : feuille du dessus et feuilles dessous ont la même teinte, un écart jusqu'à ≈ 40 px (≈ 10 % de la largeur de page) ne peut ni être prouvé ni écarté, ni par moi ni sur vignette. Aucune erreur prouvée. | 26 `accept_with_tolerance`, 4 `eyeball` (`tax004_0025`, `tax004_0068`, `letter001_0040`, `letter001_0069`, vignettes de bords fournies) |
| 5 négatives | partitions sur orgue et clavecin, couvertures de livres de cuisine : sans document cible. Deux livres ouverts (pages de texte imprimé plein cadre) ressemblent aux positives SmartDoc de type magazine. | 3 `accept_hard_negative` ; **2 `exclude_recommended`** (`55d391…`, `ba965d…`) |

**Ce qui reste réellement à votre jugement** : (1) une décision de politique pour DEV : accepter les quadrilatères officiels comme vérité terrain avec une tolérance documentée de pile, ou les accepter et exclure les bords de pile des métriques de contour ; les remplacer par une sortie de modèle ou de détecteur est exclu ; (2) l'œil sur les 4 images `eyeball` ; (3) les 2 négatives à exclure ou garder. Tout le reste (94 TRAIN, 36 VAL, 7 DEV négatives, etc.) est à confirmer par lots.

Le contrôle de vérification des bords en pleine résolution ([p212_edge_verify.py](../../scripts/v3_cv/p212_edge_verify.py)) est non concluant sur les bords peu contrastés : il valide 0 bord sur 4 sur des images VAL visuellement exactes ; il n'est pas utilisé comme preuve.

Dans l'interface (`review-ui/index.html`) : filtre « Recommandation IA » (`accept`, `accept_with_tolerance`, `accept_hard_negative`, `eyeball`, `exclude_recommended`), lien « bords ×2,5 » sur les 30 DEV, cartes triées des cas à voir d'abord. Lot suggéré : filtrer `accept` → ouvrir 5 à 6 vignettes au hasard → accepter le lot (130 images) ; `accept_with_tolerance` → idem (26) ; puis traiter à la main les 4 `eyeball`, les 2 exclusions recommandées et les 3 négatives difficiles.
