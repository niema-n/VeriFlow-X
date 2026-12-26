# P2.12 bis — Mise en service locale Windows

21 décembre 2026. L'ancien `.venv` du dépôt est inutilisable car il référence `C:\Users\hp\AppData\Local\Programs\Python\Python311\python.exe`. Le Python 3.11 Windows présent n'avait ni `cv2` ni `numpy`. Un nouvel environnement `.venv-p212` a été créé sans toucher à l'ancien ni aux services des autres projets.

## Dépendances installées

`pip freeze` dans `.venv-p212` :

```text
numpy==2.4.6
opencv-python==5.1.0.95
```

Seules ces deux roues binaires ont été installées : OpenCV de bureau 48,0 Mo et NumPy 12,6 Mo. L'installation a utilisé `--only-binary=:all:` et n'a construit aucune bibliothèque. La [documentation du paquet OpenCV](https://pypi.org/project/opencv-python/) distingue l'édition de bureau de l'édition sans interface graphique ; une seule édition est présente dans cet environnement.

## Contrôles exécutés

| Contrôle | Preuve observée |
| --- | --- |
| Imports | `cv2 5.1.0`, `numpy 2.4.6` |
| Fonctions vidéo et GUI | `FFMPEG: YES (prebuilt binaries)` ; `GUI: WIN32UI` dans `cv2.getBuildInformation()` |
| Webcam Windows | `VideoCapture(0, CAP_DSHOW).isOpened() = True` ; lecture d'une frame transitoire 640 × 480 réussie, libération immédiate ; **aucun fichier ni aperçu enregistré** |
| MP4 existant | `p25-source-0002-reference.mp4` du DEV synthétique P2.5, lecture FFmpeg réussie à 12 fps, frame 480 × 640 × 3 ; aucun accès à TEST |
| Import complet isolé | En dossier temporaire, `record_video` a conservé une frame distincte, vérifié le manifeste et créé un ZIP CVAT de 99 039 octets. SHA-256 de la vidéo de démonstration : `ca2b28cf514bbfffb650199d68788a584651d202de1ade7bee708d159b54211e`. Le dossier temporaire a été nettoyé ; le corpus réel est resté vide. |
| Lanceur Windows | `Start-P212.cmd` ouvert en console, choix `3` « état » : 0 frame et SHA-256 du manifeste vide `2d3394fe47e416aa2ca4001fdb375c9cbac21ab404827729ca127fe8cd8b2be7`, puis sortie `0` sans erreur. Une nouvelle fenêtre de l'outil a été ouverte pour l'utilisateur ; processus `cmd` PID 14588 et enfant `powershell.exe` PID 2312 observés au lancement. |
| Tests ciblés | Six tests `test_p212_capture` et `test_p212_corpus` réussis dans `.venv-p212`. |

## Première capture réelle

Une fenêtre **P2.12** est ouverte et attend un choix. Préparer une facture entièrement fictive imprimée, un fichier d'autorisation `.txt` avec les mots `train,evaluate`, ainsi qu'un identifiant de feuille physique (`source_id`) et de séance (`session_id`). Choisir `2` pour webcam ou `1` pour importer un MP4 ; sélectionner la strate correspondante, par exemple `positive_reference` ou `positive_low_light`. Saisir un `video_id` nouveau, la provenance (appareil, lieu, éclairage) et demander **2 ou 3 frames** pour commencer. La webcam filme 12 secondes après validation du formulaire, sans aperçu. Vérifier les PNG retenus visuellement avant de poursuivre ; `3` affiche l'état. Les captures ne sont pas annotées automatiquement.

Pour le pilote, obtenir cinq frames dans chacune des douze strates, provenant d'au moins deux sources physiques par strate. Après 60 frames validées dans le manifeste, choisir `4` pour préparer le ZIP CVAT. Puis suivre le [protocole P2.12](P212-acquisition-annotation-reelle.md) pour l'annotation humaine et le contrôle qualité.

**Limites :** l'accès webcam a été vérifié par ouverture et lecture d'une frame transitoire ; aucun enregistrement réel complet n'a été fait à votre place. Le comportement dépend encore du cadrage, des autorisations et de la qualité des prises futures. Aucun entraînement, téléchargement de modèle, modification du backend V2, commit ou push.
