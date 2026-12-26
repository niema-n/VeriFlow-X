# P1.4 ter — Document AI hybride

20 décembre 2026 · Qualification DEV en conteneur CPU isolé.

**NO-GO pour P1.5.** Sur images, l’exactitude progresse de 15,1 points et atteint 31,0 %, avec une précision de 100 % et zéro faux financier. Le gain requis par G2 est de 20 points et la couverture requise par G3 est de 80 %. Le F1 des lignes sur images atteint 0,162 sur 68 lignes attendues, en dessous du score et de l’effectif requis par G4. L’évaluation s’arrête à DEV.

## Corpus et protocole

| DEV réutilisé | Documents | PDF natifs | Images | Champs | Lignes | Lignes d’images |
|---|---:|---:|---:|---:|---:|---:|
| P1.4 | 12 | 4 | 8 | 84 | 41 | 35 |
| P1.9, réserve déjà évaluée | 20 | 14 | 6 | 140 | 69 | 18 |
| P2.0, InvoiceBenchmark 41–52 | 12 | 8 | 4 | 84 | 53 | 15 |
| **Total** | **44** | **26** | **18** | **308** | **163** | **68** |

Les deux variantes voient les mêmes fichiers dans le même ordre. Le manifeste préparé rassemble les annotations locales, les SHA-256 des documents et ceux des annotations sources. Son empreinte est `52f005e981e517a321090cb0874c71d2186fecbeea8c85db019ba8c9bca9a41b`. Les empreintes P1.9 et P2.0 ont été vérifiées contre leurs manifestes d’origine. Le montage du conteneur expose le corpus DEV préparé.

- **V2** utilise le mode paragraphe EasyOCR pour les images, les champs et garde-fous des routes V2 et l’extracteur PDF natif A1 pour les lignes.
- **Hybride** met en commun les mots natifs et les boîtes OCR par page. Chaque bloc garde son texte, son polygone, sa boîte projetée et sa confiance OCR. La confiance est absente pour les mots natifs. OpenCV prépare les images en niveaux de gris et limite leur grand côté à 1 800 px avant EasyOCR. Les boîtes OCR reviennent dans le repère de l’image avant redimensionnement.
- Les colonnes s’appuient sur les en-têtes et les alignements horizontaux. Un format compact peut être interprété par multiplication explicite et montant isolé. Les descriptions contiguës peuvent être rattachées à la ligne précédente dans la même colonne. Les cellules manquantes restent vides. Les montants et quantités sont lus en décimal, avec abstention pour les formats ambigus ou les montants de ligne insuffisamment étayés.
- Les champs financiers conservent les garde-fous V2 et la revue humaine. L’hybride cherche les libellés de montants par proximité spatiale et demande trois montants imprimés positifs ou nuls, univoques et vérifiant HT + TVA = TTC. Les dates ambiguës ainsi que les devises concurrentes ou insuffisamment étayées entraînent une abstention.
- L’exactitude et le rappel des champs correspondent ici à justes / attendus. La couverture est renseignés / attendus et la précision est justes / renseignés. Les faux financiers couvrent HT, TVA, TTC, date et devise. Les lignes sont appariées par désignation normalisée exacte en multi-ensemble, conformément à P1.3. Le contrôle indépendant des montants compte les couples désignation et montant exacts. Un montant émis sur une désignation non appariée est classé parmi les montants non confirmés.
- Une variante par conteneur, un travailleur, PyTorch à deux fils d’exécution. Délai de 300 s par document. Le premier passage OCR est mesuré à froid, puis la même image est incluse à chaud dans le score du corpus. Les durées murales incluent validation, reconnaissance et extraction. Le temps CPU cumule les fils du processus. Pour un document multipage, les durées sont rapportées au nombre de pages. Le pic RAM est le maximum RSS du processus depuis son lancement.

## Résultats mesurés

| Périmètre | Métrique | V2 | Hybride |
|---|---|---:|---:|
| Tous | Champs justes / attendus | 76/308 | 132/308 |
| Tous | Exactitude / rappel des champs | 24,7 % | 42,9 % |
| Tous | Couverture / précision des champs | 25,6 % / 96,2 % | 42,9 % / 100 % |
| Tous | Abstentions / champs faux | 229 / 3 | 176 / 0 |
| Tous | Faux financiers après garde-fous | 0 | 0 |
| Tous | Précision / rappel / F1 des lignes | 87,2 % / 20,9 % / 0,337 | 98,0 % / 29,4 % / 0,453 |
| Images | Champs justes / attendus | 20/126 | 39/126 |
| Images | Exactitude / rappel des champs | 15,9 % | 31,0 % |
| Images | Couverture / précision des champs | 15,9 % / 100 % | 31,0 % / 100 % |
| Images | Abstentions | 106/126 | 87/126 |
| Images | Désignations exactes / produites / attendues | 0 / 0 / 68 | 6 / 6 / 68 |
| Images | Précision / rappel / F1 des lignes | — / 0,0 % / 0,000 | 100 % / 8,8 % / 0,162 |
| PDF natifs | Exactitude des champs | 30,8 % | 51,1 % |
| PDF natifs | Précision / rappel / F1 des lignes | 87,2 % / 35,8 % / 0,507 | 97,7 % / 44,2 % / 0,609 |

Les trois faux champs de V2 étaient des noms de fournisseurs concaténés à leur adresse. Sur images, les trois montants HT, les trois montants de TVA et les trois TTC émis par l’hybride sont exacts. V2 s’abstenait sur les 54 montants attendus. Parmi les six désignations d’articles restituées par l’hybride sur images, trois ont un montant exact et trois ont un montant vide. Sur l’ensemble DEV, 45 montants de ligne sont confirmés et quatre restent vides côté hybride. V2 obtient 34 montants confirmés et cinq non confirmés.

| Performance, par page | V2 | Hybride |
|---|---:|---:|
| Latence murale à chaud, tous, médiane / p95 | 0,122 / 19,95 s | 0,063 / 16,43 s |
| Latence murale à chaud, images, médiane / p95 | 18,24 / 24,94 s | 15,71 / 17,43 s |
| Temps CPU à chaud, images, médiane / p95 | 35,36 / 46,59 s | 30,55 / 33,93 s |
| Latence murale du premier OCR à froid | 33,74 s | 25,39 s |
| Débit, tous / images, pages par heure | 478 / 197 | 560 / 230 |
| RAM, pic RSS du processus | 2,432 Go | 2,426 Go |
| Pages traitées / attendues | 44/44 | 44/44 |

Le passage à froid inclut le chargement des poids EasyOCR. Une seule image a été mesurée à froid par variante. Sur cette même page, les champs et les scores de lignes sont identiques aux passages à chaud de leur variante. Le débit global dépend de la proportion de PDF natifs.

## Seuils P1.3 appliqués à DEV

| Seuil figé | Observation hybride | Statut DEV |
|---|---|---|
| G1 · 0 faux financier, au plus la référence | 0, référence à 0 | Atteint |
| G2 · Exactitude images ≥ 0,80 et gain ≥ 0,20 | 0,310 et gain de 0,151 | Échec |
| G3 · Couverture images ≥ 0,80 et précision ≥ 0,98 | 0,310 et 1,000 | Échec |
| G4 · F1 images ≥ 0,80 sur ≥ 100 lignes, zéro montant de ligne faux | F1 de 0,162 sur 68 lignes, zéro montant non confirmé parmi les trois émis | Échec du F1 et effectif insuffisant |
| G5 · Pic RAM ≤ 12 Go | 2,426 Go | Atteint |
| G6 · Latence médiane ≤ 120 s et p95 ≤ 240 s par page | 15,71 s et 17,43 s à chaud sur images, passage à froid de 25,39 s | Atteint sur la campagne |
| G7 · ≥ 95 % des pages traitées, aucun arrêt ni délai dépassé | 44/44 et zéro erreur ou délai dépassé | Atteint |
| G8 · Exécution reproductible en conteneur isolé, licence du modèle de mise en page, V2 intact | Image locale identifiée, réseau coupé, sources d’extraction vérifiées. Clause de licence du modèle de mise en page sans objet pour les règles géométriques. | Atteint pour DEV |

La progression sur les images reste sous le gain minimal du GO partiel. La prise en charge des lignes d’images reste hors qualification. Le lot DEV de 68 lignes d’images ne permet pas d’évaluer G4 à l’effectif prévu. Aucun document TEST n’a été consulté ou exécuté. P1.5 reste en attente de validation.

## Tests ciblés

**175 tests réussis.** La sélection couvre les services V2 d’extraction et de vérification des champs, les lignes PDF natives et les cinq tests du pipeline hybride. Ces derniers vérifient la reconstruction sans bordures, la continuation de description, les cellules manquantes, les séparateurs numériques, les montants contradictoires et le score de lignes. Quatre contrôles supplémentaires du script de seuils couvrent les décisions aux limites. La suite de 818 tests n’a pas été relancée.

## Reproduction locale

L’image existante `veriflowx-demo:local` a pour identifiant `sha256:4de09858f673a72991e3e23f91a868887b5cce87b5e5722881ce6feded493560`. Le réseau est désactivé et le lecteur EasyOCR est configuré avec `download_enabled=False`. Le modèle de mise en page est remplacé par des règles géométriques. Les métadonnées locales indiquent Apache 2.0 pour EasyOCR et OpenCV et AGPL 3.0 ou licence commerciale pour PyMuPDF.

Depuis la racine du dépôt, dans PowerShell, choisir un dossier de sortie neuf sous `LOCALAPPDATA` pour reproduire les deux mesures séquentiellement.

```powershell
$output = Join-Path $env:LOCALAPPDATA 'VeriFlowX-P14ter-rejeu'
$models = Join-Path $env:USERPROFILE '.EasyOCR\model'
New-Item -ItemType Directory $output | Out-Null
py -3.11 scripts/v3_p14ter/prepare_dev.py (Join-Path $output 'dev')
foreach ($mode in 'baseline', 'hybrid') {
    docker run --rm --pull=never --network none --memory 12g --memory-swap 12g `
      --user 0 --workdir /qualification -e PYTHONDONTWRITEBYTECODE=1 -e EASYOCR_MODULE_PATH=/ocr `
      --mount "type=bind,source=$PWD\backend,target=/qualification/backend,readonly" `
      --mount "type=bind,source=$PWD\scripts,target=/qualification/scripts,readonly" `
      --mount "type=bind,source=$output\dev,target=/dev-corpus,readonly" `
      --mount "type=bind,source=$output,target=/results" `
      --mount "type=bind,source=$models,target=/ocr/model,readonly" `
      --entrypoint python veriflowx-demo:local -m scripts.v3_p14ter.benchmark $mode /dev-corpus "/results/$mode.json"
    if ($LASTEXITCODE) { throw "Échec de la campagne $mode" }
}
py -3.11 -m scripts.v3_p14ter.gates (Join-Path $output 'baseline.json') (Join-Path $output 'hybrid.json') --isolated-replay
```

Les rapports bruts et les statuts des seuils sont conservés sous `%LOCALAPPDATA%\VeriFlowX-P14ter\` dans `baseline.json`, `hybrid.json` et `gates.json`. Le fichier `sources-sha256.json` identifie les services V2 et scripts utilisés. Les dossiers du backend ont été montés en lecture seule. La campagne réutilise exclusivement les installations et poids déjà présents localement.
