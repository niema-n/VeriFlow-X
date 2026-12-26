# P2.12 — Outil local de capture

Cet outil complète le [protocole P2.12](P212-acquisition-annotation-reelle.md) et utilise le [corpus vide préparé](../../data/p212_real/README.md). Il ne produit **aucune annotation validée automatiquement**. Aucune capture réelle n'a été créée pendant sa préparation.

## Démarrage Windows

Depuis la racine VeriFlow X :

```powershell
.\scripts\v3_cv\Start-P212.cmd
```

Le menu propose import MP4, webcam, état du corpus, import automatique de la collecte du Bureau, ZIP CVAT soumis à la porte des 60 frames, import XML CVAT, génération et contrôle des masques, contrôle des annotations et porte QC du pilote. Il utilise `py -3.11` ou, si présent, `.venv-p212\Scripts\python.exe`. **P2.12 bis a mis en service `.venv-p212`** avec OpenCV de bureau 5.1.0.95 et NumPy 2.4.6. Pour reproduire cette installation sur un autre poste :

```powershell
py -3.11 -m venv .venv-p212
.\.venv-p212\Scripts\python.exe -m pip install numpy opencv-python
```

Ces deux paquets sont les seules dépendances installées dans cet environnement isolé ; aucun modèle n'a été téléchargé. Voir [preuves de mise en service](P212bis-mise-en-service.md).

## Acquisition et sélection

Pour chaque vidéo, choisir l'une des 12 strates du pilote et renseigner `source_id` physique, `session_id`, `video_id` unique, fichier d'autorisation `.txt` et provenance. Le mode webcam enregistre 12 secondes en MP4 sans aperçu ; vérifier caméra et cadrage avant de lancer. L'import MP4 accepte un fichier existant. La lecture est limitée à 3 600 frames et échantillonne les candidats toutes les 0,5 s. Les frames sont classées par netteté (variance du Laplacien) et luminosité ; les doublons perceptuels (dHash à distance de Hamming < 8) et les prises à moins de 0,7 s sont écartés. Jusqu'à cinq frames par vidéo sont enregistrées en PNG. Les scènes de faible lumière restent éligibles : la luminosité ne sert qu'au classement, sans seuil d'exclusion. La sélection doit être **revue visuellement** avant annotation ; elle peut produire moins de cinq frames si la vidéo est redondante.

L'outil conserve le MP4 brut sous `raw/`, son SHA-256, les indices et temps des frames, netteté, luminosité, empreintes perceptuelles, source/session/scénario, autorisation et SHA-256 dans `captures/<video_id>.json`. Le manifeste versionné garde les SHA-256 des PNG et de l'autorisation. Il refuse les identifiants de vidéo dupliqués et les fuites de source ou session entre partitions. Une fois `annotations-v1.json` importé, le manifeste v1 est gelé. Les dossiers de captures et d'autorisations sont ignorés par Git localement.

Le pilote suit **12 strates × 5 frames**, 30 positives/30 négatives et au moins deux sources physiques par strate. Si une vidéo fournit moins de cinq frames pertinentes, utiliser une autre prise ou source ; ne pas copier une frame pour compléter le quota. Toutes les captures du pilote restent en TRAIN et ne constituent pas un DEV qualifiant.

## Annotation CVAT et validation

Après les 60 frames et le contrôle `état`, choisir `ZIP CVAT`. Le menu refuse l'export si une strate n'a pas cinq frames de deux sources physiques distinctes. Le fichier `data/p212_real/exports/pilot-images.zip` contient les PNG ; son fichier `pilot-images-map.json` lie SHA-256 du ZIP et du manifeste. Sur une instance CVAT **déjà autorisée**, créer une tâche images avec les six classes polygonales et les attributs de coins décrits dans le protocole. La [documentation CVAT](https://docs.cvat.ai/docs/dataset_management/formats/format-cvat/) décrit l'export **CVAT for images**. Extraire `annotations.xml`, l'importer par le menu, puis exécuter `vérifier annotations`. Cela vérifie les noms, dimensions, classes, polygones, facture présente/absente et empreintes. Le XML brut et le JSON dérivé sont conservés avec leurs SHA-256.

Après la revue humaine, remplir `annotations/pilot-qc-v1.json` selon le [protocole](P212-acquisition-annotation-reelle.md) et lancer `pilote 60`. Le GO signifie seulement que **la méthode de collecte et d'annotation** satisfait la porte QC ; il ne valide aucun modèle. Aucun serveur CVAT, entraînement ou accès à TEST n'est effectué par l'outil.

## Vérification de l'outil

`py -3.11 -m unittest scripts.v3_cv.test_p212_capture scripts.v3_cv.test_p212_corpus -v` : six tests ciblés réussis sur métadonnées, PNG et XML jouets. P2.12 bis a également vérifié la webcam, le décodage MP4 et le menu sous Windows, sans conserver d'image de la webcam.
