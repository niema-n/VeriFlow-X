# P2.10 — Correctif de reproductibilité des masques DEV

21 décembre 2026. La campagne a atteint l'évaluation DEV ; **les checkpoints entraînés doivent être conservés**. Ce correctif ne contient aucun entraînement et ne modifie ni les manifestes DEV, ni leurs empreintes, ni les seuils P2.5.

## Cause racine et vérifications

`p210_compare.py` recalculait le masque avec `render()` puis comparait les octets du nouveau tableau au SHA-256 inscrit dans le manifeste. Le ZIP P2.10 contenait les vidéos et les empreintes, mais pas les octets des masques sources. Cette hypothèse de reproductibilité bit à bit entre environnements a provoqué l'échec à la ligne 85. La lecture de la vidéo ne peut pas expliquer ce SHA : le masque est régénéré indépendamment des pixels décodés.

Les masques des deux DEV ont été créés sous **Python 3.11.18, OpenCV 5.1.0, NumPy 2.4.6**. Le pilote Colab P2.8 avait **Python 3.13.18, OpenCV 4.14.0, NumPy 2.4.6**. Les scripts `p25.py`, `p29_data.py`, `synthetic.py` et la configuration inclus dans le ZIP d'entrée sont identiques octet pour octet à ceux du poste source. Les graines et paramètres des générateurs sont donc les mêmes ; les versions Python et OpenCV diffèrent. `render()` utilise notamment le tracé de polygones et la transformation de perspective d'OpenCV, opérations dont l'identité binaire n'avait pas été garantie entre versions. La cellule de diagnostic fournie pour le runtime Colab affiche le premier scénario et la première frame divergents ; ce résultat permettra d'attribuer l'écart à une opération précise si nécessaire.

La correction retire la régénération des masques du chemin d'évaluation. Les **216 masques historiques et 312 nouveaux masques** ont été matérialisés dans leur environnement source, puis chaque tableau a été vérifié contre le SHA-256 brut du manifeste DEV d'origine. Ils sont encodés en PNG sans perte ; après décodage, les 528 SHA bruts concordent encore. Le nouveau lecteur vérifie à chaque frame le format, les dimensions, les valeurs binaires et le SHA brut inscrit dans le manifeste, puis prend les quatre coins directement dans ce même manifeste. Les vidéos et les partitions continuent aussi d'être vérifiées. Les manifestes historiques restent aux SHA `01d6efade8e805999cc6722524ffe3ffc61e763ca1d80cb5f6876a97de7942b2` et `d8ab11af8e0cb2a56013a3e040e86d254a76d8cc26ce2a3953fef40db64460a7`.

## Artefacts

- Archive d'entrée originale : `C:\Users\nassi\OneDrive\Desktop\P210-colab-input.zip`, SHA-256 `5362792311f2832d11cdd0d4a7565689d39965c966cd52bf3c79c873f2f00ee2`.
- **Correctif à utiliser** : `C:\Users\nassi\OneDrive\Desktop\P210-dev-fix-v2.zip`, **633 013 octets**, SHA-256 `6ad26b8d7984831f812b5b4e164b0d26ddfefb2e98b2a6ab2ad7577a6bb62c6a`.
- Notebook de reprise : `scripts/v3_cv/P210_Colab_resume.ipynb`. Le correctif contient également ce notebook, les 528 PNG, `mask-files.json`, `generation-env.json`, `SHA256-patch.json`, le lecteur corrigé, le module de finalisation et le script de reprise.

`SHA256-patch.json` vérifie chaque fichier ajouté ou remplacé. L'archive d'entrée originale conserve son propre SHA et ses manifestes. La superposition remplace seulement `p210_compare.py` dans le runtime Colab ; son nouveau SHA est consigné par le correctif. L'archive de résultats finale inclura la preuve du correctif et les historiques et checkpoints de l'entraînement initial.

## Reprise dans le notebook Colab actuel

1. **Sauvegarder immédiatement** `/content/P210-results` vers `Mon Drive/VeriFlowX-P210/` avec la cellule de sauvegarde fournie dans le notebook de reprise. Vérifier que le ZIP de sauvegarde et son SHA apparaissent dans Drive. Cette étape couvre les deux dossiers `training/seed-*`, `training/selection.json`, `unet-p210.pt`, les courbes et les configurations déjà produits.
2. Téléverser `P210-dev-fix-v2.zip` dans `Mon Drive/VeriFlowX-P210/`. Ne pas remplacer l'archive d'entrée originale ni effacer `/content/P210-results`.
3. Dans le notebook **actuel**, copier les cellules du notebook de reprise. Exécuter le diagnostic en lecture seule pour obtenir les premières divergences par corpus. Dans la cellule d'application, remplacer `REPLACE_WITH_PATCH_SHA256` par `6ad26b8d7984831f812b5b4e164b0d26ddfefb2e98b2a6ab2ad7577a6bb62c6a`.
4. La cellule vérifie le ZIP et ses empreintes, puis lance un **nouveau processus Python** qui charge le lecteur corrigé. Ce processus vérifie les checkpoints, les 528 masques et les manifestes ; il exécute seulement les deux comparaisons DEV, les deux exports ONNX 512 × 512, la concordance PyTorch/ONNX, les benchmarks CPU et l'archivage. Il ne charge ni n'appelle `campaign()` ou `train()`.
5. Copier `P210-results.zip` de `/content/P210-results/` vers Drive avec la dernière cellule et noter le SHA-256 imprimé. Transmettre ce ZIP et son SHA pour la qualification P2.11. En cas d'interruption du runtime, le notebook de reprise restaure la sauvegarde Drive avant de reprendre les étapes de finalisation.

Tests ciblés : **2 réussis** pour la lecture des masques anciens et nouveaux, le rejet d'une altération et la comparaison appariée sur 16 frames historiques ; **1 réussi** pour la vérification intégrale du correctif et le rejet d'un PNG modifié ; **2 réussis** pour la compatibilité des tests P2.10 ciblés avec les masques matérialisés. Le ZIP correctif, son notebook JSON et ses 534 empreintes internes ont été vérifiés. Aucun test d'entraînement ni audit historique n'a été relancé.
