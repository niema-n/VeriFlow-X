# P2.10 — Préparation Colab de la deuxième campagne U-Net

21 décembre 2026. **Campagne préparée, aucun entraînement P2.10 lancé.** Les seuils P2.5 restent inchangés. TEST, YOLO et le backend V2 n'ont pas été utilisés.

## Archive d'entrée et provenance

Archive créée directement sur le Bureau Windows : `C:\Users\nassi\OneDrive\Desktop\P210-colab-input.zip` (342 229 682 octets). SHA-256 : `5362792311f2832d11cdd0d4a7565689d39965c966cd52bf3c79c873f2f00ee2`. Le ZIP comprend 2 813 entrées, dont 1 360 paires TRAIN issues de 170 sources, les 27 vidéos du DEV historique (216 frames), les 39 vidéos du nouveau DEV (312 frames), le meilleur checkpoint P2.8, les scripts, le notebook P2.8 et le notebook P2.10. `p210/SHA256.json` contrôle les fichiers inclus. La construction a vérifié chaque source et chaque empreinte du ZIP.

SHA-256 du manifeste TRAIN fusionné : `bcbbd6a9ef9a0b88993829b74009ea7cfcd2ca4a173fb5396980992697027c1e`. Les manifestes sources conservent les empreintes P2.6 TRAIN `c3a9dc9892721f271225a2b143f101d94b8037aa6e06e22adb620e19e9917275`, P2.9 TRAIN `7852591bfb110f154660d23b48f63380941bb78494ea34e80c0f98b7c6cc0f6c`, P2.5 DEV `01d6efade8e805999cc6722524ffe3ffc61e763ca1d80cb5f6876a97de7942b2` et P2.9 DEV `d8ab11af8e0cb2a56013a3e040e86d254a76d8cc26ce2a3953fef40db64460a7`. Les quatre ensembles de sources sont disjoints. Le checkpoint P2.8 embarqué a le SHA-256 `f88986f4792afde5124ddc108b3d42dfcefc5b209f5f017363e6d93fe95038a4`.

## Plan d'entraînement figé

Le modèle reste `MobileSmallUNet` avec `weights=None`. Deux exécutions indépendantes utilisent les graines **2610 et 2611**, au plus **16 époques par graine**, au moins cinq pour une campagne valide, lot **8**, entrée **256 × 256**, AdamW à **0,0003**, perte BCE + Dice, patience **4** et budget GPU global **5 400 s**. Le temps est vérifié entre les époques ; une époque déjà commencée peut dépasser légèrement le budget. CuDNN déterministe est activé, sans workers DataLoader. La validation interne est séparée par facture source selon les identifiants triés, une source sur cinq réservée à la validation pour les deux graines.

Le sampler TRAIN attribue un poids **2,0** aux scénarios `low_light*`, **1,5** aux scénarios `negative*` et **1,0** aux autres. Il opère seulement sur les sources d'entraînement internes et laisse la validation non rééchantillonnée. L'early stopping compte les époques sans amélioration de l'IoU interne. Le checkpoint est d'abord admissible si le rappel interne est ≥ **0,95** et le taux de faux positifs interne ≤ **0,02** ; parmi les admissibles, la meilleure IoU décide. Si aucun ne passe, le meilleur candidat IoU est conservé pour l'analyse, avec `train_gate_passed=false` et maintien du NO-GO. Aucun score DEV n'intervient dans cette sélection.

## Évaluation préparée

Après sélection, chaque DEV est évalué séparément par le même script et sur le même CPU du runtime : OpenCV à grand côté 512 px, U-Net P2.8, U-Net P2.10 et U-Net P2.10 + géométrie OpenCV. Les quatre méthodes rapportent IoU, Dice, rappel, précision des contours à 3 px, faux positifs sur scènes négatives, couverture, erreur des coins, captures retenues et latence. Le pic RSS est celui du processus commun aux quatre méthodes ; les benchmarks ONNX rapportent aussi leur propre pic de processus. Les seuils P2.5 restent IoU ≥ **0,85**, Dice ≥ **0,92**, rappel ≥ **0,95**, précision des contours ≥ **0,90**, faux positifs ≤ **2 %**, latence CPU médiane/p95 ≤ **150/300 ms** et RAM ≤ **4 Go**. Les résultats historiques et nouveaux restent dans deux fichiers distincts. Le nouveau DEV est ouvert seulement après sélection des checkpoints.

Les deux checkpoints P2.8 et P2.10 seront exportés en ONNX opset 18 à **512 × 512**, puis confrontés à PyTorch sur les **528 frames** des deux DEV redimensionnées à cette taille, sans utiliser les masques pour ajuster le modèle. Le seuil numérique d'écart maximal des logits est `1e-3`; le taux de désaccord des masques est consigné. Les deux graphes sont benchmarkés sur le même CPU Colab, même entrée et 50 répétitions. Après réception des résultats, les deux graphes seront remesurés sur un même CPU local à 512 × 512. Ces mesures carrées sont comparables entre modèles ; elles sont distinguées du pipeline DEV, qui conserve le rapport d'aspect et utilise un grand côté de 512 px.

## Lancement exact sur Colab

1. Créer `Mon Drive/VeriFlowX-P210/` et y téléverser `P210-colab-input.zip` depuis le Bureau. Ouvrir `scripts/v3_cv/P210_Colab_UNet.ipynb` dans Google Colab.
2. Choisir **Exécution > Modifier le type d'exécution > GPU**.
3. Dans la première cellule de code, remplacer `REPLACE_WITH_SHA256_FROM_LOCAL_REPORT` par `5362792311f2832d11cdd0d4a7565689d39965c966cd52bf3c79c873f2f00ee2`.
4. Exécuter les cellules dans l'ordre. Autoriser Drive. La première cellule vérifie l'archive et les empreintes internes. Si l'installation des dépendances provoque une demande de redémarrage, redémarrer le runtime puis reprendre depuis la première cellule. La cellule de contrôle doit reconnaître le GPU et toutes les versions figées.
5. Exécuter une seule fois la cellule **Campagne bornée et comparaisons** dans un runtime neuf. Elle entraîne les deux graines, sélectionne le checkpoint depuis TRAIN, évalue les deux DEV, exporte les deux ONNX et crée `P210-results.zip`.
6. Exécuter la dernière cellule pour vérifier et copier `P210-results.zip` dans le même dossier Drive. Télécharger l'archive et transmettre son SHA-256 imprimé avec elle pour la qualification P2.11.

L'archive de sortie est prévue avec les historiques, checkpoints et courbes de chaque graine, la sélection interne, `comparison-historical.json`, `comparison-new.json`, les deux graphes ONNX 512, leurs preuves de concordance et de benchmark, la configuration, l'environnement, le résumé et `SHA256.json`. En cas d'interruption avant la création du ZIP, conserver les fichiers déjà écrits dans `/content/P210-results/` et le journal Colab ; reprendre dans un runtime neuf avec un dossier de sortie neuf.

## Vérifications ciblées

Compilation des nouveaux scripts et validation JSON du notebook réussies. Construction du ZIP et vérification de chaque entrée réussies. Deux tests ciblés de séparation source, pondération et comparaison appariée sur 16 frames historiques réussis. Un export ONNX opset 18 du checkpoint P2.8 à 512 × 512 a été validé par ONNX Runtime local sur 50 inférences ; ce test ne préjuge pas du futur checkpoint P2.10. Aucun des audits historiques ni la suite de 818 tests n'a été relancé.

**Décision : GO pour lancer la campagne P2.10 bornée sur Colab. La qualification du modèle et P2.11 attendent l'archive de résultats.**
