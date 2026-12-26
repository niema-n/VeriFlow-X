# P2.8 — Pilote U-Net sur Colab GPU

20 décembre 2026. **Prêt à exécuter le pilote. Résultats du pilote en attente.** Aucun entraînement complet, accès à TEST, changement du backend V2, commit ou push n'a été effectué.

## Entrées et intégrité

Archive : `C:\Users\nassi\AppData\Local\VeriFlowX-P28-package\P28-colab-input-v3.zip` (93,3 Mio environ). SHA-256 : `69849ef3271c0ebe42b9f5db2bca18f17618e0078194c83eb2a4534c90fa8f72`. Le ZIP contient le notebook P2.7 conservé, le notebook P2.8, les scripts, la configuration, 528 images et 528 masques TRAIN, 27 MP4 DEV, les manifestes et les 216 masques DEV régénérables avec le générateur figé. `pilot/SHA256.json` contrôle chaque entrée. Le constructeur a vérifié 1 102 fichiers et l'absence de source commune entre TRAIN et DEV.

Empreintes des manifestes sources inchangées : TRAIN `c3a9dc9892721f271225a2b143f101d94b8037aa6e06e22adb620e19e9917275` ; DEV `01d6efade8e805999cc6722524ffe3ffc61e763ca1d80cb5f6876a97de7942b2`. Le rapport OpenCV P2.5 est inclus sans retouche. TEST est absent de l'archive.

## Protocole figé avant exécution

Configuration dans `scripts/v3_cv/p28_config.json` : graine 2608, poids aléatoires (`weights=None`), 8 époques maximum et 5 minimum pour un pilote valide, lot 8, résolution d'entraînement 256 × 256, AdamW avec taux 0,0003, perte BCE + Dice, patience 3 après la cinquième époque, budget GPU de 5 400 secondes. Ce budget est vérifié au début de chaque époque ; une époque commencée peut le dépasser. La validation interne à TRAIN est séparée par facture source. Les 216 frames DEV sont réservées à la comparaison finale et ne guident ni les hyperparamètres ni les seuils. Aucune vidéo réelle n'entre dans ce pilote.

Le script enregistre par époque loss, IoU, Dice, rappel, taux de faux positifs sur négatifs et temps. Il garde le meilleur état et le dernier checkpoint. L'inférence U-Net et OpenCV est mesurée sur les mêmes 216 frames sur le CPU du runtime Colab, avec entrée de 512 px sur le grand côté pour la comparaison appariée. Le rapport OpenCV P2.5 original, obtenu à la résolution native, reste présent séparément sous `frozen_opencv`. Les seuils P2.1/P2.5 restent IoU ≥ 0,85, Dice ≥ 0,92, rappel ≥ 0,95, précision des contours à 3 px ≥ 0,90, faux positifs ≤ 2 %, latence CPU médiane/p95 ≤ 150/300 ms et RAM ≤ 4 Go. Le pilote ne préjuge pas du franchissement de ces seuils sur des vidéos réelles.

Les versions contrôlées dans Colab sont PyTorch 2.15.0, torchvision 0.29.2, ONNX 1.24.0, onnxscript 0.7.2 et ONNX Runtime 1.31.1. Le notebook vérifie la présence d'OpenCV, NumPy, psutil et Matplotlib ; leurs versions exactes, Python et le nom du GPU sont consignés dans `environment.json`. Colab peut changer son image de base ; si une dépendance ne s'installe pas, arrêter avant l'entraînement et conserver le message d'erreur.

## Lancement dans Google Colab

1. Dans Google Drive, créer `Mon Drive/VeriFlowX-P28/` et y téléverser `P28-colab-input-v3.zip`. Ouvrir séparément `scripts/v3_cv/P28_Colab_pilot.ipynb` dans Colab.
2. Dans Colab, choisir **Exécution > Modifier le type d'exécution > GPU**. La disponibilité du GPU dépend de Colab.
3. Dans la première cellule de code du notebook, remplacer `REPLACE_WITH_SHA256_FROM_LOCAL_REPORT` par `69849ef3271c0ebe42b9f5db2bca18f17618e0078194c83eb2a4534c90fa8f72`.
4. Exécuter les cellules dans l'ordre. Autoriser l'accès Drive. La première cellule contrôle l'archive puis les 1 101 fichiers du manifeste interne. La cellule `%pip` installe les cinq versions principales. Si Colab demande un redémarrage après installation de PyTorch, redémarrer le runtime puis réexécuter depuis la première cellule. La cellule suivante doit afficher le GPU et passer toutes les assertions de version.
5. Exécuter la cellule **Pilote limité** une seule fois. Elle lance au maximum huit époques ; elle cesse d'en commencer de nouvelles après 5 400 secondes d'entraînement GPU, puis effectue la comparaison DEV et l'export ONNX. Si cinq époques ne se terminent pas avant l'arrêt, le pilote est incomplet et aucune qualification du modèle ne doit être faite.
6. Exécuter la dernière cellule. Elle vérifie le SHA-256 de l'archive de sortie et la copie vers `Mon Drive/VeriFlowX-P28/P28-pilot-results.zip`. Télécharger ce ZIP et communiquer son SHA-256 imprimé par le notebook avec l'archive pour la qualification suivante.

Le ZIP de sortie contiendra `best.pt`, `last.pt`, `history.json`, `run.json`, `curves.png`, `dev-comparison.json`, `unet.onnx`, `onnx-verification.json`, `pilot-config.json`, `environment.json` et `SHA256.json`. Le contrôle ONNX vérifie le graphe et l'écart maximal des logits PyTorch/ONNX sur une entrée reproductible avec une tolérance de `1e-3`. L'archive de sortie est créée uniquement si toutes ces étapes réussissent.

## Vérifications ciblées déjà faites

- Construction du ZIP avec contrôle de toutes les empreintes et des partitions : réussie, 1 102 fichiers, 216 frames DEV.
- Une époque CPU sur le petit jeu jouet : historique et cinq métriques enregistrés. Ce test n'est pas un résultat DEV.
- Comparaison sur deux vidéos DEV (une positive, une négative), 16 frames : exécution complète et rapport produit. Les scores du checkpoint jouet ne qualifient pas U-Net.
- Export du checkpoint jouet en ONNX opset 18 : validation `onnx.checker`, inférence ONNX Runtime CPU et fichier autonome sans poids annexes réussis. Cette preuve ne vaut pas encore vérification du futur checkpoint GPU.

Après réception du ZIP de sortie, extraire l'archive, vérifier `SHA256.json`, puis exécuter localement sur le même CPU que la baseline OpenCV : `python -c "from pathlib import Path; from scripts.v3_cv.export_onnx import benchmark; print(benchmark(Path('unet.onnx'), size=256, repetitions=50))"`. Cette commande utilise l'environnement Python du projet avec PyTorch, torchvision, NumPy, ONNX Runtime et psutil. Refaire la comparaison OpenCV/U-Net sur les mêmes 216 frames sur cette machine pour une latence et une RAM directement comparables. Ce benchmark local attend le vrai modèle pilote.

**Décision P2.8 : GO pour exécuter le pilote borné sur Colab, qualification du modèle en attente.** Aucun GO pour P2.9 ni pour un entraînement complet avant analyse des résultats du pilote.
