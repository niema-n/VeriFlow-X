# P2.12 — Campagne courte de captures webcam (factures fictives)

Statut : **préparée, non exécutée** (elle exige votre présence devant la webcam). Distincte du protocole initial P2.12 (`data/p212_real/`, jamais lu ni écrit par ces outils, validation humaine toujours PENDING).
Outil : `scripts/v3_cv/p212_webcam_campaign.py`. Données et images : `%LOCALAPPDATA%\VeriFlowX-P212-real-campaign\` (hors OneDrive, rien n'est publié). Plan : `data/p212_webcam_campaign/protocol.csv`, vérité fictive : `data/p212_webcam_campaign/truth.json`.

Machine : deux caméras détectées (`HP 5MP Camera`, `HP IR Camera`). Il faut la caméra couleur ; l'infrarouge est grise et inutilisable. Je n'ai pas ouvert de caméra.

## À faire de votre côté (≈ 30 min)

Dans PowerShell, depuis le dépôt (`$py` = `%LOCALAPPDATA%\VeriFlowX\venv\Scripts\python.exe`) :

1. **Imprimer** les 4 PDF de `%LOCALAPPDATA%\VeriFlowX-P212-real-campaign\print\` (A4, noir et blanc ou couleur, taille réelle 100 %, papier blanc). Ce sont des factures fictives (« Synthetix Fournitures P2 »).
2. **Trouver la caméra couleur** : `& $py -m scripts.v3_cv.p212_webcam_campaign probe` (allume brièvement chaque caméra, voyant allumé). Notez l'index dont `likely` vaut « couleur (RGB) » (souvent 0 ou 1) et ouvrez l'aperçu indiqué pour vérifier l'image.
3. **Installer la scène** : bureau, caméra fixe (écran ou pied), page entière visible. Pas de visage ni de document personnel dans le champ.
4. **Lancer chaque session** (12, ≈ 20 à 40 s chacune) : `& $py -m scripts.v3_cv.p212_webcam_campaign run S01 --camera N`, en suivant la consigne de `protocol.csv` (colonne `instruction`) : à plat ; inclinée ~30° ; deux autres factures ; faible lumière ; fond encombré ; page lointaine ; page tenue en main ; capture manuelle (touche **s** dans la fenêtre d'aperçu, **q** pour quitter) ; puis les 4 négatifs (bureau vide ; livre/téléphone/carnet/feuille blanche ; page imprimée non facture ; caméra obstruée). Une session refaite doit d'abord être renommée (le dossier existant est refusé).
5. **Analyser** : `& $py -m scripts.v3_cv.p212_webcam_campaign analyse` (OCR réel EasyOCR sur les images, quelques minutes). Résultats dans `...\report\` : `campaign-analysis.json`, `campaign-captures.csv`, `contact-sheet.jpg`.
6. **Regarder** `contact-sheet.jpg` (une ligne par session) : la page redressée est-elle entière, droite, sans bord coupé ? Dites-moi les sessions douteuses ; je ne juge pas la perspective à votre place.

## Ce que l'outil mesure sans humain

Résolution négociée de la caméra, DPI estimé, correction de perspective appliquée, écart du rapport d'aspect du redressé par rapport à l'A4 (indicateur de perspective, pas une vérité), netteté/luminosité, exactitude des 7 champs contre la vérité fictive (correct / **faux** / abstention comptés séparément : une valeur fausse est plus grave qu'une abstention), captures obtenues sur les scènes négatives (faux positifs), motifs de rejet. Toute capture reste « à revoir » et aucune approbation financière n'est écrite.

## Limites

12 sessions, 4 gabarits de facture fictive : résultats indicatifs, aucun intervalle étroit, pas une qualification sur factures réelles. Les 4 négatifs ne permettent pas de démontrer un taux de faux positifs ≤ 2 %. La chaîne d'analyse a été validée à blanc sur deux vidéos synthétiques (OCR réel, 1 positive / 1 négative) et par 4 tests : cela ne prouve rien sur la webcam.

---

## Lancement simplifié (script interactif unique)

Remplace les étapes 2 à 5 ci-dessus :

```powershell
cd "C:\Users\nassi\OneDrive\Desktop\VeriFlow X"
.\scripts\v3_cv\p212_webcam_guided.ps1
```

Le script détecte la caméra couleur (le voyant s'allume quelques secondes ; si plusieurs candidates, il demande l'index), affiche pour chacune des 12 sessions la consigne et la facture à utiliser, attend **Entrée** avant de filmer, enregistre, résume les captures et les rejets, propose de refaire une session positive sans capture, puis lance l'analyse OCR et écrit le rapport (`%LOCALAPPDATA%\VeriFlowX-P212-real-campaign\report\`). `q` quitte en conservant la progression ; relancer la même commande reprend à la première session non faite. `-Redo S03,S05` refait des sessions (anciens dossiers conservés, renommés `.old-…`) ; `-Camera 1` impose l'index. Si la caméra ne répond pas : fermez Teams/Zoom/Appareil photo et vérifiez Paramètres → Confidentialité → Caméra.
Après le rapport : ouvrez `contact-sheet.jpg` et dites-moi quelles sessions montrent une page coupée ou tordue ; je n'en juge pas à votre place.


> **Poste Windows :** lancez le script avec `powershell -ExecutionPolicy Bypass -File .\scripts\v3_cv\p212_webcam_guided.ps1` (la stratégie d'exécution bloque les `.ps1` non signés).
