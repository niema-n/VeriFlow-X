# P2.12 — Acquisition et annotation réelles

21 décembre 2026. Préparation uniquement : **aucune capture réelle n'a été fabriquée ou importée**. Les corpus synthétiques, les DEV existants, leurs masques et TEST restent intacts. Aucun serveur CVAT ni modèle n'a été installé ou lancé.

## Matrice de collecte

Unité indépendante : facture **physique** ou objet négatif physique, avec ses vidéos et sessions de capture. Ne pas compter huit frames voisines comme huit exemples indépendants. Le pilote fixe 12 strates de cinq frames, avec au moins deux sources physiques par strate. Les premières 60 frames restent en TRAIN de préparation ; elles ne constituent pas un DEV réel qualifiant.

| Strate `pilot_stratum` | Frames pilote | Captures attendues |
| --- | ---: | --- |
| `positive_reference` | 5 | Facture fictive nette, éclairage courant. |
| `positive_low_light` | 5 | Sous-exposition, dominante chaude/froide, bruit ; privilégier une vraie faible lumière. |
| `positive_perspective` | 5 | Oblique et distance variables, quatre coins visibles. |
| `positive_occlusion` | 5 | Doigt ou objet masquant partiellement le papier ; noter les coins invisibles. |
| `positive_clutter` | 5 | Fond texturé et plusieurs rectangles concurrents. |
| `positive_blur` | 5 | Mouvement et défocalisation mesurables. |
| `negative_screen_light` | 5 | Écran clair à bord sombre, proche du distracteur `DISPLAY` P2.5. |
| `negative_screen_dark` | 5 | Écran sombre et bord clair. |
| `negative_book` | 5 | Livre ou cahier ouvert et fermé. |
| `negative_box` | 5 | Boîte rectangulaire avec textes/logos fictifs. |
| `negative_tablet` | 5 | Tablette sous angles et reflets variés. |
| `negative_empty` | 5 | Fond sans document, avec et sans rectangles. |

Le corpus ultérieur doit croiser ces facteurs avec au moins trois appareils ou modes de prise de vue, plusieurs fonds, formats de facture, textures, contrastes et distances. Viser d'abord les catégories où P2.10 a échoué : écran clair et lumière faible. La cible P2.11 reste 150–200 sources négatives et 100–150 positives, à réviser après mesure du coût et des erreurs du pilote ; les minima statistiques ne se remplacent pas par davantage de frames d'une même vidéo.

## Capturer et documenter

1. Créer des **factures entièrement fictives**, sans client, fournisseur, adresse, IBAN ou montant provenant d'un document réel. Imprimer des mises en page distinctes. Attribuer un `source_id` à chaque feuille physique ; réutiliser cet identifiant si la même feuille est refilmée. Attribuer un autre `source_id` à chaque objet distracteur physique.
2. Filmer des séquences courtes, une séance ayant un `session_id` stable pour toutes ses vidéos. Conserver vidéo brute et SHA-256 dans un inventaire privé ; exporter des PNG à indices temporels espacés et documentés. Ne pas retoucher les images après calcul des empreintes.
3. Créer `authorizations/<authorization_id>.txt` indiquant titulaire, date, objets/vidéos couverts, autorisation explicite **train,evaluate**, restrictions et contact ou référence du consentement. Ne pas placer d'informations personnelles dans le dépôt. En cas de doute sur les droits, exclure la capture.
4. Renseigner `manifest-v1.json` avant annotation : identifiants de frame, source, session et vidéo ; index, appareil et conditions dans `provenance`/`conditions` ; signe `positive`, split, dimensions PNG, SHA-256 image et autorisation. Un identifiant stable ne doit jamais être réaffecté.

La [structure préparée](../../data/p212_real/README.md) contient un exemple complet. Le [validateur](../../scripts/v3_cv/p212_corpus.py) vérifie format PNG, dimensions, empreintes, droits référencés et unicité. Le dossier est volontairement vide : `manifest-v1.json` a `frames: []`.

## Partitions sans fuite

Avant tout entraînement, former des groupes connectés par **source physique ou session** : si deux vidéos partagent une facture, un distracteur ou une séance de capture, elles ont le même split. Répartir ces groupes, après inventaire des sources et sans lire les scores d'un modèle, en TRAIN 70 %, VAL 15 %, DEV 15 % par nombre de sources, en équilibrant les strates et appareils. VAL sert au choix de modèle ; DEV réel est gelé pour comparaison indépendante. Toute nouvelle session contenant une source déjà connue hérite de son split. Ne pas utiliser TEST et ne pas le créer en P2.12. Enregistrer la décision de split dans le manifeste versionné ; le validateur rejette toute source, session ou vidéo présente dans plusieurs partitions.

Les 60 frames du pilote servent à éprouver capture, annotation et qualité : elles restent en TRAIN. Pour les phases suivantes, créer de **nouvelles** sources et sessions pour VAL et DEV. Ne pas promouvoir après coup une source pilote de TRAIN en DEV.

## Guide d'annotation

Dans une tâche **CVAT for images**, définir six classes polygonales : `invoice_visible`, `screen`, `book`, `box`, `tablet`, `other_rectangle`. Une frame positive comporte exactement **un** polygone `invoice_visible` représentant les pixels de papier **visibles** ; une frame négative n'en comporte aucun. Les objets distracteurs peuvent porter leur propre polygone, mais ne doivent jamais être étiquetés `invoice_visible`. En présence d'occlusion, le masque de facture exclut la surface masquée ; documenter l'occlusion dans le polygone et les conditions. Les bords hors champ ne sont pas inventés.

Pour `invoice_visible`, créer deux attributs texte CVAT : `corners_observable` avec `true` ou `false`, et `corners`. Si les quatre coins physiques sont visibles, saisir `corners` sous forme `x,y;x,y;x,y;x,y` en ordre horaire depuis le coin haut gauche. Sinon, mettre `corners_observable=false` et laisser `corners` vide. Le polygone visible peut avoir plus de quatre sommets. Le script d'import vérifie présence, cardinalité, bornes et aire ; l'ordre et la géométrie restent à relire humainement. Une scène sans facture reçoit explicitement zéro polygone `invoice_visible` ; ne pas assimiler une frame non annotée à un négatif validé.

Pour chaque frame, enregistrer un réviseur, l'acceptation et, si double annotation, l'identité du second réviseur, l'IoU entre masques et l'écart moyen des coins observables. Examiner à 100 % les cas `positive_low_light`, `positive_occlusion` et `negative_screen_light` par deux personnes ; faire aussi une double revue d'au moins 12/60 frames au total. Arbitrer avant acceptation. Le contrôle automatique vérifie les déclarations QC et les empreintes, mais ne peut prouver la justesse d'un polygone sans inspection humaine.

## Échange CVAT sans serveur local

Le script prépare un ZIP **d'images seulement** pour une instance CVAT déjà autorisée. CVAT documente le [format CVAT for images](https://docs.cvat.ai/docs/dataset_management/formats/format-cvat/) avec polygones et attributs et l'[outil de polygones](https://docs.cvat.ai/docs/annotation/manual-annotation/shapes/annotation-with-polygons/). Vérifier les conditions de confidentialité de l'instance avant toute téléversement ; pour des captures non partageables, attendre une instance privée approuvée.

```powershell
py -3.11 -m scripts.v3_cv.p212_corpus validate data/p212_real
py -3.11 -m scripts.v3_cv.p212_corpus export-cvat data/p212_real data/p212_real/exports/pilot-images.zip
```

Dans CVAT : créer une tâche **images** avec les PNG du ZIP, ajouter les six classes et les deux attributs de `invoice_visible`, annoter et relire chaque frame, puis exporter le dataset au format **CVAT for images**. Extraire `annotations.xml` de l'export ; le script importe en lecture seule cet XML et écrit `annotations/annotations-v1.json` avec la copie `cvat-raw-v1.xml` et leurs empreintes :

```powershell
py -3.11 -m scripts.v3_cv.p212_corpus import-cvat data/p212_real C:\chemin\annotations.xml
py -3.11 -m scripts.v3_cv.p212_corpus verify-annotations data/p212_real
 .\.venv-p212\Scripts\python.exe -m scripts.v3_cv.p212_corpus export-masks data/p212_real
 .\.venv-p212\Scripts\python.exe -m scripts.v3_cv.p212_corpus verify-masks data/p212_real
py -3.11 -m scripts.v3_cv.p212_corpus pilot-check data/p212_real
```

L'import refuse les formes non polygonales, les classes ou images inconnues, les images manquantes, les dimensions incohérentes, les factures absentes sur positives ou présentes sur négatives. Il refuse d'écraser une version déjà importée. La rasterisation en PNG 0/255 et sa vérification reconstruisent chaque masque depuis le polygone humain ; les masques sont versionnés et portent des SHA-256. Aucun SDK ou téléchargement CVAT n'est requis pour ces commandes.

## Porte du pilote de 60 frames

Créer `annotations/pilot-qc-v1.json` avec `annotation_sha256` égal au SHA-256 d'`annotations-v1.json` et une entrée `reviews` par `frame_id` : `reviewer_id`, `accepted`, `second_reviewer_id` si applicable, `mask_iou_interannotator` pour positif doublement annoté, `corners_observable` et `corner_error_px` lorsque les coins sont revus, `false_invoice_label` pour les négatifs. Le contrôle exige : **12 strates × 5 frames**, au moins deux sources par strate, 30 positives/30 négatives, 60/60 revues acceptées, double revue des 15 frames des trois strates critiques, au moins 12 doubles revues au total, IoU inter-annotateurs ≥ 0,90 sur chaque positive doublée, écart des coins observables ≤ 5 px et zéro négatif mal étiqueté. Les preuves de seconde annotation et d'arbitrage doivent être conservées séparément ; le fichier QC enregistre leurs mesures.

Le GO P2.12 signifie seulement que le **processus d'acquisition et d'annotation** est apte à être étendu. Il ne signifie ni robustesse du modèle ni GO pour entraînement. Si une condition échoue, corriger les consignes ou les annotations dans une **nouvelle version** avec traçabilité, puis refaire le contrôle ; ne jamais remplacer les annotations DEV historiques.

## Vérification réalisée en P2.12

Quatre tests ciblés sur PNG/XML jouets vérifient un aller-retour CVAT, le refus d'écrasement, la fuite entre partitions, l'altération SHA-256, le refus d'une facture manquante sur une frame positive et la porte QC de 60 frames. Les quatre passent. Le corpus réel reste vide. Aucune évaluation P2.8–P2.10 ni suite historique de 818 tests n'a été relancée.
