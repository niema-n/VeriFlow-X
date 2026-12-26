# P2.12 — Préparation du proxy public v2 et diagnostic du prétraitement

Statut au 21 décembre 2026 : **préparation expérimentale, P2.12 réel toujours ouvert**. Aucun entraînement, accès à TEST, changement de seuil ou du backend V2.

## Corpus et CVAT

Le [proxy v1](../../data/p212_public_proxy_v1/manifest-v1.json) reste immuable : 21 images (15 frames SmartDoc de **3 documents physiques et 3 vidéos**, un fond de capture commun ; 6 photos Open Images de 6 auteurs). Il contient [21 images CVAT](../../data/p212_public_proxy_v1/cvat-review-images.zip) et [15 polygones sources](../../data/p212_public_proxy_v1/cvat-preannotations.xml) contrôlés localement. La tâche CVAT n'est **pas encore créée** : `http://localhost:8088/api/users/self` répond 401 sans authentification. L'import direct attend un jeton CVAT fourni par le propriétaire du compte. Le ZIP et le XML ne prouvent pas une validation humaine.

Après accès authentifié, créer `P212-public-proxy-v1-review` avec les cinq labels `document_page_extent`, `screen`, `book`, `box`, `tablet` et le ZIP des images ; importer le XML en **CVAT for images 1.1**. Contrôler 21 images et 15 polygones, puis réviser chaque page et confirmer l'absence de document sur les six photos candidates. Corriger les polygones dans CVAT si nécessaire. Exporter le XML revu, remplir les décisions du [tableau de revue](../../data/p212_public_proxy_v1/review-template.csv), puis exécuter :

```powershell
.\.venv-p212\Scripts\python.exe -m scripts.v3_cv.p212_public_review_qc <annotations-revues.xml> <decisions.csv>
```

Le [validateur](../../scripts/v3_cv/p212_public_review_qc.py) refuse toute frame non revue, image ou dimension divergente, polygone hors cadre, document manquant sur une positive, ou document sur un négatif accepté. Il enregistre les empreintes du manifeste, de l'export et des décisions. L'acceptation visuelle reste humaine ; l'absence de polygone Open Images n'est pas une preuve d'absence de facture.

## SmartDoc complet : vérification avant autorisation

La [page officielle SmartDoc](https://smartdoc.univ-lr.fr/smartdoc-2015-challenge-1/smartdoc-2015-challenge-1-dataset/) indique une licence **CC BY 4.0**, 30 documents imprimés (six types × cinq), quatre environnements, 120 vidéos, des quadrilatères par frame et des acquisitions réelles par tablette. [Zenodo 1230218](https://zenodo.org/records/1230218) publie `testDataset.tar.gz` à l'URL `https://zenodo.org/api/records/1230218/files/testDataset.tar.gz/content`, **1 516 923 675 octets** (1,41 Gio), MD5 officiel `4b4c2e94fb1b8d9180d7ad07c4acffa5`. L'API Zenodo donne la licence `cc-by-4.0`. L'espace libre constaté sur C: est **107,56 Gio**. Le téléchargement n'a pas commencé ; autorisation explicite demandée. Après autorisation, calculer MD5 et SHA-256, vérifier l'absence de traversée de chemins dans l'archive avant extraction, puis réutiliser les quadrilatères d'origine.

Le [préflight et téléchargeur](../../scripts/v3_cv/p212_smartdoc_full.py) vérifie à nouveau les métadonnées officielles, les 5 Gio de marge disque, puis taille et MD5 pendant le transfert. Sa commande `download` refuse de démarrer sans `--authorized`. Préflight réel exécuté : 115 014 324 224 octets disponibles ; la porte d'autorisation a été testée.

Le [protocole v2 proposé](../../data/p212_public_proxy_v2_staging/protocol-v2.json) fixe les règles **avant** inspection des résultats : tri SHA-256 des cinq documents de chaque type, 3 TRAIN / 1 VAL / 1 DEV, vidéos et frames groupées par document. Les quatre fonds physiques sont aussi disjoints : deux TRAIN, un VAL, un DEV ; seules les paires document/fond de la même partition sont retenues. Ainsi, les prises croisées sont exclues. Cinq frames par vidéo retenue sont choisies à intervalles réguliers avec leurs coordonnées sources. Cette séparation stricte réduit le volume utile et crée un décalage de fond entre partitions, à reporter explicitement. Les noms et nombres réels devront être vérifiés dans l'archive avant activation du manifeste v2.

## Négatifs Open Images

Le [répertoire de préparation v2](../../data/p212_public_proxy_v2_staging/manifest-candidates.json) contient deux nouvelles photos candidates, une boîte et une librairie/livre, et leurs masques d'objet source. Chaque page Flickr affiche actuellement CC BY 2.0 ; auteur, URL, empreinte de page, masque source et SHA-256 image sont enregistrés dans `negative-rights-candidates.json` et `checksums.sha256`. Une autre image a été écartée car sa licence n'a pas pu être confirmée. Ces deux images **ne sont pas encore intégrées** à TRAIN/VAL : une personne doit confirmer visuellement qu'aucun document cible n'y figure. Les images Open Images sont des photographies fixes et n'apportent aucune séquence négative. Leurs auteurs servent de groupes de provenance pour éviter une fuite.

## Prétraitement PyTorch / ONNX

La [comparaison PyTorch P2.10](../../scripts/v3_cv/compare.py) redimensionne au grand côté 512, convertit BGR→RGB, divise par 255, conserve la forme rectangulaire et restaure par interpolation nearest. L'[export ONNX](../../scripts/v3_cv/export_onnx.py) a une entrée spatiale **fixe 512 × 512**. La [comparaison proxy v1](../../scripts/v3_cv/p212_public_compare.py) préserve le rapport d'aspect mais ajoute du noir à droite et en bas ; ce tenseur diffère de l'entrée PyTorch d'origine. Le seuil logit `>0` et la restauration nearest sont cohérents ; la divergence principale est donc la géométrie d'entrée et le contexte noir. Une différence de normalisation ou de canal n'a pas été constatée dans le code. La sortie ONNX peut également dépendre de la version du runtime.

La [qualification P2.10 existante](P210-qualification-locale.json) démontre la concordance **à entrée 512 × 512 identique** sur 528 frames : écart absolu max des logits P2.8 `3,67e-6`, P2.10 `3,09e-4` ; désaccord binaire respectif `1,44e-8` et `3,61e-8`. Ce contrôle antérieur n'a pas été relancé. Aucun environnement PyTorch local compatible n'a été trouvé ; une nouvelle parité PyTorch/ONNX sur **les 21 images publiques** reste donc à faire sans téléchargement lourd d'une dépendance. Ne pas attribuer à tort les écarts de métriques à ONNX seul.

Le [diagnostic exploratoire](../../data/p212_public_proxy_v2_staging/preprocess-diagnostic.json) a fixé trois transformations avant mesure sur les **15 positives et un négatif candidat du DEV proxy v1**. Le proxy v1 est déjà exploité pour exploration et ne sert pas de DEV final du protocole v2 :

| Modèle | Remplissage haut/gauche IoU / rappel | Remplissage centré IoU / rappel | Étirement carré IoU / rappel |
| --- | ---: | ---: | ---: |
| U-Net P2.8 | 0,218 / 0,924 | 0,208 / 0,924 | 0,218 / 0,931 |
| U-Net P2.10 | 0,342 / 0,828 | 0,339 / 0,828 | 0,350 / 0,725 |

L'unique négatif DEV a des pixels positifs pour les deux remplissages et aucun avec l'étirement P2.10 ; **1 image ne permet aucune estimation fiable de faux positifs**. L'étirement dégrade nettement le rappel P2.10 malgré la hausse faible de l'IoU. Aucun choix de méthode, seuil ou modèle n'est tiré de ce DEV. Le futur DEV v2 doit être gelé avant toute adaptation, évalué une seule fois à la porte P2.14, et les stratégies doivent être comparées d'abord sur TRAIN/VAL. Une réexportation ONNX avec dimensions spatiales dynamiques, si techniquement validée, serait nécessaire pour reproduire exactement la voie PyTorch rectangulaire.

## Portes P2.13 / P2.14

**GO technique pour préparer le proxy v2 ; NO-GO pour P2.13 et pour qualifier P2.14.** SmartDoc couvre des documents imprimés filmés avec variations de perspective, flou et occlusion, mais aucune facture ni preuve de chacune des six strates positives originales. Le proxy v1 ne couvre formellement que `positive_reference`, `negative_screen_light`, `negative_book`, `negative_box`, `negative_tablet`. Restent sans couverture vérifiée `positive_low_light`, `positive_perspective`, `positive_occlusion`, `positive_clutter`, `positive_blur`, `negative_screen_dark`, `negative_empty`. Les deux candidats v2 n'ajoutent aucune nouvelle strate. Il faut l'autorisation de l'archive, la revue CVAT, le gel de sources indépendantes et la vérification d'un protocole d'inférence comparable avant tout ajustement P2.13. Les seuils P2.5 restent inchangés. Le pilote réel de factures P2.12 reste requis pour une conclusion produit.

Contrôles ciblés exécutés : validation SHA-256 du proxy v1, vérification du refus des décisions humaines absentes, vérification des formes et de la restauration des trois prétraitements, empreintes de préparation v2. Aucun test historique étendu relancé.
