# Corpus réel P2.12 — structure vide

Ce dossier ne contient aucune capture réelle. Ne placer ici que des factures fictives filmées avec droits documentés. Conserver les vidéos brutes dans un stockage privé distinct ; `frames/` reçoit les PNG échantillonnés. Les fichiers sous `authorizations/` décrivent le titulaire, la permission d'entraîner et d'évaluer, les restrictions et la date. Le manifeste référence leur SHA-256. Les données sensibles ne doivent pas être publiées.

Une entrée de `manifest-v1.json` suit cet exemple **à renseigner après capture** :

```json
{
  "frame_id": "vf001_s01_000",
  "source_id": "invoice_physical_001",
  "session_id": "session_001",
  "video_id": "video_001",
  "frame_index": 0,
  "split": "TRAIN",
  "image": "frames/vf001_s01_000.png",
  "image_sha256": "<SHA-256 du PNG>",
  "width": 640,
  "height": 480,
  "positive": true,
  "conditions": ["low_light", "perspective"],
  "provenance": "facture fictive imprimée par l'équipe, appareil et lieu consignés",
  "authorization_id": "permission_001",
  "authorization_file": "authorizations/permission_001.txt",
  "authorization_sha256": "<SHA-256 du fichier d'autorisation>",
  "authorization_scope": "train,evaluate"
}
```

Pour le pilote, ajouter `"pilot_stratum": "positive_low_light"` ou l'une des douze strates du protocole P2.12. Le champ `conditions` peut préciser appareil, contraste, bruit, occultation et fond ; conserver le détail de capture dans `provenance` ou un inventaire privé référencé.

Les identifiants de source désignent la même facture physique ou le même distracteur physique dans toutes ses prises. Un `session_id` regroupe toutes les vidéos capturées en une séance, y compris négatives. Une source, une session et une vidéo ne peuvent traverser TRAIN/VAL/DEV. Figer les splits avant l'annotation ; ne jamais ajouter TEST à ce dossier. Pour étendre le corpus, **copier** `manifest-v1.json` vers `manifest-v2.json`, ajouter les nouvelles entrées et utiliser `--manifest-version 2` ; conserver v1 et son SHA. L'export CVAT suivant et les annotations correspondantes doivent porter une nouvelle version `--version 2`.

Commandes, depuis la racine du projet :

```powershell
py -3.11 -m scripts.v3_cv.p212_corpus validate data/p212_real
py -3.11 -m scripts.v3_cv.p212_corpus export-cvat data/p212_real data/p212_real/exports/pilot-images.zip
py -3.11 -m scripts.v3_cv.p212_corpus import-cvat data/p212_real C:\chemin\annotations.xml
py -3.11 -m scripts.v3_cv.p212_corpus verify-annotations data/p212_real
.\.venv-p212\Scripts\python.exe -m scripts.v3_cv.p212_corpus export-masks data/p212_real
.\.venv-p212\Scripts\python.exe -m scripts.v3_cv.p212_corpus verify-masks data/p212_real
py -3.11 -m scripts.v3_cv.p212_corpus pilot-check data/p212_real
```

Créer dans CVAT une **tâche images** avec les PNG du ZIP, six étiquettes polygonales : `invoice_visible`, `screen`, `book`, `box`, `tablet`, `other_rectangle`. Exporter au format **CVAT for images**, puis extraire `annotations.xml` de l'export et lancer `import-cvat`. Le script refuse les images manquantes, les autres formes, les classes inconnues, les polygones dégénérés, une facture absente sur une frame positive ou présente sur une négative, ainsi que les dimensions et empreintes incohérentes. Chaque version d'annotation est immuable ; pour une correction ultérieure, créer une version 2 avec une révision explicite du manifeste et du protocole.
