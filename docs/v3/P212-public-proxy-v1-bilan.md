# P2.12 — Bilan du pilote public distinct P212-public-proxy-v1

21 décembre 2026. Le [protocole réel P2.12](P212-acquisition-annotation-reelle.md), son manifeste vide et ses seuils sont conservés. Ce proxy contient des captures réelles de **documents non financiers** SmartDoc et des **photographies fixes** Open Images ; il ne constitue pas un corpus de factures réelles filmées. Aucun entraînement, accès à TEST ou modification du backend V2.

## Acquisition et droits

- Archive officielle [SmartDoc Challenge 1 sur Zenodo](https://zenodo.org/records/1230218) : `sampleDataset.tar.gz`, **21 203 716 octets**, MD5 publié et mesuré `1ee5b7c290d707bd51c59f0b1c1a36f5`, SHA-256 `90d1a64f476ffe290ebbddf4337e108d471b9c25420551223f447db972844a9a`. La [page de l'éditeur](https://smartdoc.univ-lr.fr/smartdoc-2015-challenge-1/smartdoc-2015-challenge-1-dataset/) et Zenodo indiquent **CC BY 4.0** avec citation des auteurs de l'article ICDAR 2015. L'archive complète de 1,5 Go n'a pas été téléchargée.
- L'échantillon contient seulement **trois vidéos AVI** `datasheet001`, `letter001`, `magazine001`, capturées sur `background00`, avec **214, 176, 198** frames et un XML de quadrilatères par vidéo. Les nombres GT et vidéo coïncident, soit **588 quadrilatères**. Quinze frames (cinq par document) ont été extraites. Les masques sont la rasterisation exacte des quadrilatères publiés ; ils décrivent l'étendue quadrangulaire de la page, pas nécessairement le papier visible en cas d'occlusion. Ces trois documents ne représentent pas l'ensemble SmartDoc.
- [Open Images V7](https://storage.googleapis.com/openimages/web/download_v7.html) : six photos du sous-ensemble public `validation`, sélectionnées par ID et classe. Les annotations sont sous [CC BY 4.0](https://storage.googleapis.com/openimages/web/factsfigures_v7.html#Licenses) et les six **pages Flickr d'origine** ont confirmé individuellement **CC BY 2.0** pour les images. [rights-evidence.json](../../data/p212_public_proxy_v1/rights-evidence.json) conserve auteur, URL, licence et SHA de la page consultée. Deux autres candidats ont été écartés après échec de confirmation des droits ; preuve dans [rejected-rights-check.json](../../data/p212_public_proxy_v1/rejected-rights-check.json). Les masques d'objets existants ont été extraits des archives officielles et alignés aux images du miroir CVDF par redimensionnement au plus proche voisin ; aucun polygone de facture n'a été créé pour ces négatifs.

Attribution SmartDoc : Burie, Chazalon, Coustaty, Eskenazi, Luqman, Mehri, Nayef, Ogier, Prum et Rusiñol, « ICDAR2015 Competition on Smartphone Document Capture and OCR (SmartDoc) », ICDAR 2015. Les attributions des six photographies figurent individuellement dans le manifeste et les preuves de droits ; toute redistribution doit les accompagner.

## Corpus, intégrité et CVAT

Le [manifeste proxy](../../data/p212_public_proxy_v1/manifest-v1.json) contient **21 images** : 15 positives SmartDoc et 6 négatives candidates Open Images (1 écran clair, 2 livres, 2 boîtes, 1 tablette). Il porte les SHA-256 des images, masques, vidéos/GT SmartDoc, archives de masques et preuves de droits. Le [fichier d'empreintes](../../data/p212_public_proxy_v1/checksums.sha256) couvre 56 fichiers. Le validateur `p212_public_proxy validate` a vérifié les fichiers, les dimensions, les pixels binaires, la reconstruction des masques depuis les annotations sources, les droits et l'absence de source, session ou groupe de provenance traversant les splits.

Les trois vidéos SmartDoc sont regroupées conservativement en **DEV** car l'échantillon n'établit pas l'indépendance de leurs séances de tournage. Les auteurs Open Images sont des groupes distincts. Répartition : **TRAIN 4 images, VAL 1, DEV 16**. Elle est délibérément déséquilibrée ; elle ne satisfait pas l'objectif 70/15/15 du futur corpus de qualification et ne doit pas être utilisée pour un entraînement ou un choix de seuil.

Le [ZIP CVAT](../../data/p212_public_proxy_v1/cvat-review-images.zip) contient les 21 images et [cvat-preannotations.xml](../../data/p212_public_proxy_v1/cvat-preannotations.xml) les **15 quadrilatères SmartDoc existants** sous la classe `document_page_extent`. Contrôle local : 21 noms ZIP/XML concordants, 21 entrées images, 15 polygones. Préparer dans CVAT Community `http://localhost:8088` une tâche images avec les classes `document_page_extent`, `screen`, `book`, `box`, `tablet`, importer le ZIP puis l'XML au format **CVAT for images**. L'import effectif dans la tâche et la revue humaine restent à réaliser par le titulaire du compte. Les objets négatifs ont leurs masques source dans `object_masks/`, mais aucun polygone CVAT correspondant n'a été inventé. Revoir les six images pour confirmer absence de facture et catégorie ; revoir les 15 contours SmartDoc, surtout en cas d'occlusion. Le [tableau de revue](../../data/p212_public_proxy_v1/review-template.csv) contient 21 lignes marquées `unreviewed` et des champs vides pour la décision humaine. Aucune annotation n'est déclarée validée. Lors du contrôle final, l'API CVAT répondait 200 mais la route UI 410 ; une règle explicite de routage UI a été ajoutée à l'override Compose de CVAT et seul son Traefik a été recréé. L'UI et l'API répondent maintenant toutes deux **200** sur localhost:8088. Aucun service d'un autre projet n'a été arrêté.

## Couverture du protocole initial

| Strates P2.12 | Couverture proxy observée |
| --- | --- |
| `positive_reference` | 15 frames de trois documents imprimés non financiers, fond dominant commun ; condition de référence seulement. |
| `positive_low_light`, `positive_perspective`, `positive_occlusion`, `positive_clutter`, `positive_blur` | **Non qualifiées** par cet échantillon ; une variation visible ne remplace pas l'annotation de la condition ni une source indépendante par strate. |
| `negative_screen_light` | 1 photo candidate, pas de vidéo. |
| `negative_screen_dark` | **Non couverte** ; candidate écartée pour droits non confirmés. |
| `negative_book` | 2 photos candidates de deux auteurs. |
| `negative_box` | 2 photos candidates de deux auteurs. |
| `negative_tablet` | 1 photo candidate. |
| `negative_empty` | **Non couverte** ; une absence d'étiquette Open Images ne prouve pas l'absence de document. |

Le proxy ne satisfait pas **12 × 5 frames, deux sources par strate, 30 positives/30 négatives**, ni la double revue humaine, l'IoU inter-annotateurs ou les erreurs de coins du protocole initial. Son rôle est de vérifier le chemin d'acquisition publique et de révéler des erreurs, pas de clore P2.12.

## Comparaison exploratoire sur données externes

Le [rapport brut](../../data/p212_public_proxy_v1/exploratory-comparison.json) évalue les 21 images avec OpenCV inchangé et les ONNX P2.8/P2.10 tirés de l'archive locale P2.10 déjà vérifiée (`SHA-256 06edef832e149c62b221c79219a6c4e405ff2298885f03bcb29364fa962ffb0b`). Deux threads CPU, aucun entraînement. Mesures globales sur 15 positives SmartDoc et 6 négatifs candidats :

| Méthode | IoU / Dice | Précision / rappel | Contours 3 px | Couverture | Faux positifs candidats | Coins détectés | Latence méd. / P95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| OpenCV | 0,788 / 0,794 | 0,797 / 0,791 | 0,800 | 12/15 | 0/6 | 4,95 px | 26 / 119 ms |
| U-Net P2.8 ONNX | 0,218 / 0,355 | 0,220 / 0,924 | 0,149 | 15/15 | 3/6 | 523 px | 763 / 938 ms |
| U-Net P2.10 ONNX | 0,342 / 0,494 | 0,360 / 0,828 | 0,229 | 15/15 | 2/6 | 497 px | 724 / 914 ms |

Pic RSS du processus de comparaison : **526 Mo**. OpenCV a manqué trois frames positives (deux `datasheet`, une `magazine`). **Ces chiffres ne sont pas une qualification P2.5** : 3 documents seulement, négatifs encore sans revue, choix de frames corrélées et split non équilibré. De plus, les graphes ONNX ont une entrée fixe 512×512 ; l'essai a conservé le rapport d'aspect puis ajouté du noir en bas et à droite. Cette préparation diffère de la comparaison PyTorch P2.10 sur images rectangulaires et peut expliquer une partie de l'échec des U-Net. Les chiffres ONNX sont donc un **diagnostic de cette configuration CPU**, pas une estimation fidèle de généralisation des checkpoints. Aucun seuil n'a été optimisé ou modifié. Les seuils figés P2.5 (IoU 0,85 ; Dice 0,92 ; rappel 0,95 ; contours 0,90 ; FP 2 % ; latence 150/300 ms ; RSS 4 Go) ne sont pas satisfaits de manière démontrable sur ce proxy.

## Décision

**GO technique pour conserver et faire réviser ce pilote public distinct. NO-GO scientifique pour déclarer P2.12 terminé ou lancer P2.13.** Il faut au minimum la revue humaine CVAT, des factures réellement photographiées ou filmées sous droits clairs, des négatifs vidéo difficiles, des sources indépendantes suffisantes pour VAL/DEV et une couverture explicite des strates manquantes. Les critères du protocole original restent applicables sans adaptation silencieuse.

Commandes ciblées, depuis la racine du projet :

```powershell
.\.venv-p212\Scripts\python.exe -m scripts.v3_cv.p212_public_proxy validate
.\.venv-p212\Scripts\python.exe -m scripts.v3_cv.p212_public_compare --help
```
