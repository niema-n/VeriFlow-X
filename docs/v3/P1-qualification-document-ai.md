# VeriFlow X 3.0 — P1 : qualification Document AI (PaddleOCR-VL-1.8)

Daté du 2026-12-18. **Étude et préparation uniquement : aucun modèle téléchargé, aucune installation, aucune expérience exécutée,
aucun fichier du backend modifié, aucun commit.** Les seuils de la section 3 sont figés par ce document, avant toute mesure.

## P1.1 — Sauvegarde V2

| Élément | Valeur |
|---|---|
| Archive | `%LOCALAPPDATA%\VeriFlowX-Backups\veriflowx-v2-20261218T172320.zip` (hors dépôt et hors OneDrive) |
| Taille | 2 994 675 octets |
| SHA-256 de l'archive | `b08108996958ea04d6a7c56b615800213e8bddec765cdd9d1f0f2544f34f4131` (fichier `.zip.sha256` à côté) |
| Contenu | 517 fichiers : sources, tests, docs, **`demo/data/` (5 fichiers de démonstration)**, captures, `.git` ; manifeste par fichier `.manifest.json` |
| Exclus | `.venv`, `__pycache__`, `.pytest_cache`, `uploads/` et `data/` **à la racine seulement**, `.vscode`, `.env`, `.env.docker`, poids (`.pth`, `.pt`, `.onnx`, `.safetensors`, `.bin`, `.ckpt`, `.gguf`) |
| Vérification | 517 fichiers relus dans l'archive **et** comparés aux originaux par SHA-256 : 517 conformes, 0 écart ; aucun fichier sensible ; le mot de passe Docker n'apparaît nulle part dans l'archive |
| Correction | Une première archive (`…T171550`) omettait `demo/data/` : mon filtre excluait tout dossier nommé `data`. Elle est **remplacée** par celle-ci et conservée, non supprimée. |

## P1.2 — Étude de PaddleOCR-VL-1.8

Sources : [fiche Hugging Face](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8), [article arXiv 2612.04209](https://arxiv.org/abs/2612.04209),
[documentation du pipeline PaddleOCR](https://www.paddleocr.ai/main/en/version3.x/pipeline_usage/PaddleOCR-VL.html). Lues le 2026-12-18.
Les pages ont été lues en partie sous forme de résumé automatique : les points marqués **(non vérifié)** sont à confirmer avant usage.

### Disponibilité, licence, composition

| Sujet | Constat |
|---|---|
| Disponibilité | Publié le 2026-12-03 (fiche) ; article soumis le 2026-12-02 ; version par défaut de PaddleOCR 3.8.0. |
| Licence | Métadonnée **Apache-2.0** sur la fiche. Aucun fichier `LICENSE` dans le dépôt du modèle, alors que le badge y renvoie. À consigner. |
| Reconnaissance | 0,9 B de paramètres (NaViT + ERNIE-4.5-0.3B), `model.safetensors` **1,92 Go**, dépôt 1,93 Go. La fiche affiche aussi « 1,0 B » et le dépôt GGUF « 0,5 B » : incohérence d'affichage, sans conséquence sur la décision. |
| Mise en page | **PP-DocLayoutV4** (RT-DETR, HGNetV2), **modèle distinct**, absent du dépôt du modèle, téléchargé au premier lancement. Taille et licence **non indiquées**. |
| Tâches | Pipeline page entière : texte, tableaux, formules ; graphiques et sceaux désactivés par défaut. Sortie JSON et Markdown, **pas d'extraction de champs de facture**. |
| Résultats publiés | OmniDocBench v1.6 : 97,44 (1.6 : 96,33). MDPBench (17 langues) : 91,02, dont français 86,03 **(non vérifié)**. Débit : 4,34 pages/s sur **un A100 80 Go**. **Aucun résultat sur des factures, ni sur CPU.** |

### Dépendances officielles

| Voie | Prérequis |
|---|---|
| PaddlePaddle (officielle) | `paddlepaddle>=3.2.1` CPU (index Baidu dédié) et `paddleocr[doc-parser]>=3.8.0,<3.9.0`. Python 3.9 à 3.13 vérifié. Sous Linux : `libgl1`, `libgomp1`. |
| Transformers | `transformers[torch,vision]==5.25.0`, Python 3.11 ou plus. Reconnaissance **par élément** ; l'analyse de page entière passe par le pipeline PaddleOCR. |
| llama.cpp / GGUF | Variantes `PaddlePaddle + llama.cpp` et `Transformers + llama.cpp` déclarées compatibles x64 CPU ; dépôt `PaddleOCR-VL-1.8-GGUF`. |
| vLLM, SGLang, FastDeploy | **Exclus** : GPU NVIDIA requis, et indisponibles nativement sous Windows. |

### Compatibilité avec ce poste

Poste mesuré aujourd'hui : i7-1365U (10 cœurs, 12 threads), **31,6 Go de RAM dont 9,3 Go libres** (Docker Desktop ouvert), Intel Iris Xe,
**aucun GPU NVIDIA**, **136 Go de disque libres** (242 Go en Phase 0 : les images Docker ont consommé la différence). La VM Docker dispose de **15,4 Go**.

| Critère | Verdict | Détail |
|---|---|---|
| CPU x64 | Compatible | Voies PaddlePaddle, Transformers et llama.cpp déclarées. La documentation précise que la voie CPU sert à la « validation rapide » et ne garantit ni vitesse, ni mémoire, ni stabilité. |
| Windows natif | **Non établi** | Aucune mention officielle pour la voie CPU. À ne pas supposer. |
| Docker | Compatible, voie recommandée | Aucune image officielle CPU pour le VLM (les images annoncées sont NVIDIA, 8 à 10 Go ; la seule étiquette CPU, `paddlex/hps`, a un contenu non décrit). Une image maison sur base Linux x64, avec l'installation manuelle officielle, est possible dans la VM Docker (15,4 Go). |
| Conflits de dépendances | Maîtrisable | PaddlePaddle est un second framework ML : **jamais dans le venv validé** ni dans l'image VeriFlow. Environnement séparé (conteneur dédié, projet Compose et volume distincts). |

### Estimations (non mesurées)

| Ressource | Estimation | Base |
|---|---|---|
| Téléchargement | **environ 2,2 à 2,5 Go** | 1,93 Go de poids de reconnaissance, plus le modèle de mise en page (taille inconnue, supposée de l'ordre de 100 à 200 Mo), plus `paddlepaddle` CPU (de l'ordre de 100 à 200 Mo). Dépasse 1 Go : **autorisation explicite requise**. |
| Disque | environ 6 à 8 Go | Poids, caches, image de conteneur. Disponible : 136 Go. |
| RAM pic | environ 6 à 12 Go | 0,9 B en fp32 sur CPU ≈ 3,6 Go de poids, plus mise en page et activations. EasyOCR pique à 4,8 Go (Phase 0). Limite à vérifier : 15,4 Go dans la VM Docker. |
| Latence | **de dizaines de secondes à quelques minutes par page** | Décodage autorégressif d'un VLM sur 10 cœurs. EasyOCR : médiane 24,7 s, p95 45,3 s. Aucun chiffre officiel CPU : **à mesurer**. |

### Inférence locale isolée

Faisable : un conteneur Linux x64 CPU dédié (installation manuelle officielle ci-dessus), poids dans un volume dédié,
aucun accès réseau après le téléchargement initial, aucun envoi de document. Aucune alternative n'est proposée : aucune incompatibilité bloquante n'est établie.
Repli prévu, **sans le lancer sauf échec mesuré** : variante GGUF avec llama.cpp si la RAM ou la latence échoue.

### Ce que l'étude ne permet pas d'affirmer

1. Les scores publiés mesurent l'analyse de documents (OmniDocBench), **pas l'extraction de champs de facture** : un gain sur nos métriques n'est pas démontré.
2. Le modèle ne produit pas de champs ni de lignes d'articles : un **adaptateur** vers la sortie actuelle (texte et lignes OCR) est nécessaire. Il doit rester derrière un indicateur, sans modifier le pipeline par défaut.
3. Aucune mesure CPU officielle : le chiffre décisif sera celui du poste.

## P1.3 — Préparation du benchmark

### Corpus et mesures déjà disponibles (réutilisés, non retéléchargés)

| Jeu | Contenu | Mesure de référence EasyOCR + pipeline actuel |
|---|---|---|
| Phase 0 / P1.5 | 191 documents : 10 synthétiques FR et 181 IEB v1 (manifeste SHA-256 `5cdf4bd7…`) | Synthétique FR : 85,7 % justes, 0 faux. IEB : 4,9 % justes, 93,7 % d'abstentions, 18 faux avant garde-fous, **0 après**. OCR : médiane 24,7 s, p95 45,3 s, RSS max 4 774 Mo. |
| P1.7 | 12 échantillons, 84 champs | 26,2 % justes, précision 100 %, abstention 73,8 %, F1 lignes 0,00. |
| P1.9 | 20 documents, graine 7194601 | 42 champs justes sur 140, 2 faux ; F1 lignes 0,479 (variante spatiale : 0,535). Verdict NO-GO pour la généralisation. |
| P2.0 (12 cas InvoiceBenchmark, MIT, IDs 41 à 52 : 8 PDF natifs et 4 scans à 140 dpi) | Mesuré à partir de `rapport-p20.json` | Base : 16,7 % justes, 0 faux, F1 lignes 0,258. Segmentation contextuelle : 30,2 % justes, couverture 31,2 %, **1 faux**. Table Transformer : aucun gain, +3,3 s par document. Scans (PNG 140 dpi) : médiane 61 à 87 s, RSS jusqu'à 3,0 Go. |

Les deux dernières lignes du tableau reposent sur des chiffres que j'ai recalculés depuis les fichiers JSON locaux ; ils ne figurent pas dans un rapport rédigé.

### Partition développement / test

| Partition | Contenu | Règle |
|---|---|---|
| **DEV** (consultable, sert à régler l'adaptateur) | Tous les documents déjà utilisés ou consultés : Phase 0, audit des 18 erreurs, P1.7, P1.9 (dont sa réserve) et les 12 cas de P2.0 | Les 12 cas de P2.0 sont **brûlés** : leurs résultats détaillés ont été lus. |
| **TEST scellé** (jamais consulté avant la mesure finale) | Documents **nouveaux** : factures synthétiques FR/MA générées avec une graine neuve (rendus natifs, raster 150 et 300 dpi, dégradés) et identifiants InvoiceBenchmark absents des IDs 41 à 52 et des sélections P1.7 à P1.9 | **Minimum : 40 documents, 300 champs, 150 lignes, dont 20 images.** Manifeste et SHA-256 gelés avant le premier essai ; une seule exécution finale ; **aucun réglage après lecture**. |

Le jeu TEST n'existe pas encore : sa constitution est la première tâche de l'expérimentation. Elle n'exige aucun modèle.

### Métriques (identiques pour EasyOCR et PaddleOCR-VL-1.8)

Les deux moteurs alimentent le **même** pipeline aval (extraction de champs, garde-fous, extraction des lignes) : seule la source du texte change.

| Métrique | Définition |
|---|---|
| Exactitude des champs | champs justes ÷ champs attendus |
| Couverture | champs renseignés ÷ champs attendus |
| Précision | champs justes ÷ champs renseignés |
| Abstention | champs vides ÷ champs attendus |
| Faux financiers | valeur affirmée erronée sur HT, TVA, TTC, devise ou date, **après garde-fous** |
| F1 des lignes | appariement multi-ensemble exact des désignations normalisées (protocole P1.8), puis contrôle des montants de ligne |
| Latence | médiane et p95 par page, mesurées à chaud et à froid |
| RAM | RSS maximal du processus ou du conteneur |
| Débit | pages par heure, avec 1 travailleur |

### Seuils GO / NO-GO (figés avant expérimentation)

Les seuils d'exactitude, de couverture et de F1 reprennent les 0,80 de P2.0. Les cibles de latence et de RAM sont fixées d'après les
contraintes du poste (VM Docker de 15,4 Go ; EasyOCR de référence à 24,7 s).

| # | Critère, sur le jeu TEST scellé | Seuil |
|---|---|---|
| G1 ⛔ | Faux financiers après garde-fous | **0** (et pas plus que la référence EasyOCR) |
| G2 | Exactitude des champs sur les images | **≥ 0,80**, et au moins **+0,20** par rapport à EasyOCR |
| G3 | Couverture des champs sur les images | **≥ 0,80**, avec une précision ≥ 0,98 |
| G4 | F1 des lignes sur les images | **≥ 0,80** sur au moins 100 lignes, sans montant de ligne faux. En dessous, les lignes d'images restent « non prises en charge ». |
| G5 ⛔ | RAM au pic | **≤ 12 Go** |
| G6 | Latence | médiane **≤ 120 s** par page et p95 **≤ 240 s** |
| G7 ⛔ | Robustesse | **≥ 95 %** des pages traitées, sans arrêt du conteneur ni délai dépassé |
| G8 ⛔ | Intégration | exécution reproductible en conteneur isolé ; licence du modèle de mise en page vérifiée ; **aucune modification du pipeline par défaut** |

Décision : **GO adoption** si G1 à G8 sont atteints (moteur optionnel derrière un indicateur, jamais par défaut) ; **GO partiel** si G1, G5, G7 et G8
sont atteints et que l'exactitude progresse d'au moins 0,20 sans atteindre 0,80 (aide à la saisie, revue humaine maintenue) ;
**NO-GO** dans tous les autres cas. Un G1, G5, G7 ou G8 non atteint (⛔) est un NO-GO, sans autre examen.

### Déroulé de l'expérimentation

| Étape | Contenu | Arrêt si |
|---|---|---|
| 0 | Constituer et geler le jeu TEST (aucun modèle). | — |
| 1 | Test de fumée : 1 page, mesure de la RAM et de la latence à froid et à chaud. | RAM supérieure à 14 Go, ou plus de 300 s par page |
| 2 | DEV : adaptateur et réglages sur 12 à 15 documents. | — |
| 3 | TEST scellé : **une seule exécution**, EasyOCR et PaddleOCR-VL-1.8 sur les mêmes documents. | — |
| 4 | Rapport unique et décision selon les seuils ci-dessus. | — |

## Décision

**GO pour l'expérimentation, sous réserve de votre autorisation sur trois points :**

1. Téléchargement d'environ **2,2 à 2,5 Go** (poids 1,93 Go, modèle de mise en page, `paddlepaddle` CPU), au-dessus du seuil de 1 Go.
2. Construction d'un conteneur d'évaluation **séparé** de VeriFlow (image, volume et projet Compose distincts).
3. Génération du jeu TEST synthétique (aucun modèle, aucun envoi externe).

**Attentes réalistes :** le principal risque est la latence CPU et la RAM, puis l'absence de lien démontré entre les scores d'analyse de
documents et l'extraction de champs de facture. Un NO-GO sur G6 ou G2 est plausible et serait un résultat valide.

---

## P1.4 — Résultat de l'expérimentation : arrêt au test de fumée

**Décision : NO-GO. L'expérimentation est arrêtée au test de fumée, conformément à la consigne. Les étapes 7 à 10 (adaptateur, comparaison TEST, application des seuils sur résultats) n'ont pas été exécutées.**

### Ce qui a été fait

| Étape | Résultat |
|---|---|
| Corpus **TEST scellé** | 48 documents (28 PDF natifs, 20 images), **336 champs**, **210 lignes**. Générateur EuroDocBench (Apache-2.0), graine neuve 20261219, 28 fr-FR et 20 en-IE (le générateur n'a **pas de locale marocaine**). Chaque image provient d'une facture indépendante : aucun PDF natif n'est rasterisé dans le jeu. Aucun doublon ni fuite : 0 empreinte et 0 identité (numéro, fournisseur, date, total) en double contre le TEST, le DEV neuf (graine 20261218, 12 documents) et les 20 documents de la réserve P1.9. Manifeste SHA-256 `5569f56f…`, 96 fichiers en lecture seule. **Jamais exécuté : il reste valide.** |
| Licences, versions, tailles, empreintes | PaddleOCR-VL-1.8, révision `7ce6ff8e…` : Apache-2.0 (métadonnée), **pas de fichier LICENSE**, 1 930,5 Mo ; `model.safetensors` 1 917,3 Mo, SHA-256 `f81de9c1…`. PP-DocLayoutV4, révision `d77d2986…` : Apache-2.0 (métadonnée), pas de fichier LICENSE, 136,9 Mo ; `inference.pdiparams` SHA-256 `7d05848c…`. |
| Environnement isolé | Conteneur CPU, Python 3.11.18, `paddlepaddle` 3.2.1, `paddleocr` 3.8.0, `paddlex` 3.8.0. Image 2,8 Go, **mémoire limitée à 12 Go sans swap**, un seul travailleur, **délai de 300 s par page**, arrêt de sécurité à 11 Go de RSS, réseau coupé hors téléchargement des poids. Téléchargements : 421 Mo de paquets Python et environ 2,07 Go de poids, soit **dans l'estimation de 2,5 Go**. |
| Mémoire avant lancement | Hôte : 9,4 Go libres sur 31,6 Go. VM Docker : 15,4 Go dont 11,8 Go disponibles, 19 conteneurs d'autres projets actifs (non touchés). |

### Test de fumée : 3 images DEV prévues, 2 passages mesurés

| Page | Démarrage | Chargement du modèle | Résultat | RSS du processus (pic) | Pic du conteneur |
|---|---|---:|---|---:|---:|
| `p14d-en-IE-classic-10.jpg` | à froid | 444 s (dont téléchargement des poids) | **délai de 300 s dépassé** | 6 436 Mo | 9 793 Mo |
| `p14d-en-IE-grid-08.png` | à froid (processus relancé après le délai) | 102 s | **délai de 300 s dépassé** | 5 221 Mo | 10 219 Mo |
| 3e image | — | — | **interrompue par mes soins** après l'échec des deux premières | — | — |

- **Latence : 0 page sur 2 terminée en 300 s**, soit plus de 2,5 fois le seuil G6 (médiane ≤ 120 s). La latence réelle n'est pas connue : une mesure avec un délai de 900 s a été refusée par le contrôle automatique, car elle dépassait la limite fixée. Je ne l'ai pas contournée.
- **Régime chaud non mesuré** : chaque délai dépassé relance le processus, donc les deux passages sont à froid.
- **Mémoire** : le RSS du processus reste sous la limite (6,4 Go au pic). Le pic du conteneur (9,8 à 10,2 Go) inclut le cache de fichiers ; aucune mort par manque de mémoire. La marge avec 12 Go est faible.
- **Qualité des sorties : non évaluable**, aucune page n'a produit de résultat.
- Aucun document TEST n'a été ouvert, traité ni mesuré.

### Seuils P1.3 (inchangés)

| # | Critère | Statut |
|---|---|---|
| G1 | Faux financiers = 0 | **Non évalué** |
| G2, G3, G4 | Exactitude, couverture, F1 des lignes | **Non évalués** (aucune sortie) |
| G5 ⛔ | RAM ≤ 12 Go | Atteint sur 2 pages (6,4 Go de RSS), à confirmer |
| G6 | Médiane ≤ 120 s, p95 ≤ 240 s | **Échec** : 0/2 pages sous 300 s |
| G7 ⛔ | ≥ 95 % des pages traitées | **Échec** : 0/2 |
| G8 ⛔ | Intégration reproductible, licence du modèle de mise en page | Reproductible : oui. Licence : métadonnée Apache-2.0, sans fichier LICENSE. |

G7 est bloquant : **NO-GO** sur cette configuration (PaddlePaddle CPU, fp32, i7-1365U, 12 Go).

### Proposition : variante GGUF (sans aucun téléchargement à ce stade)

| Élément | Constat |
|---|---|
| Dépôt | `PaddlePaddle/PaddleOCR-VL-1.8-GGUF`, révision `160d75ae…`, Apache-2.0 |
| Fichiers | `PaddleOCR-VL-1.8-GGUF.gguf` 935,8 Mo (SHA-256 `01583c92…`) et `…-mmproj.gguf` 881,8 Mo (SHA-256 `7562bdda…`) : **1,82 Go** au total |
| Déjà disponible | PP-DocLayoutV4 (volume `veriflowx-p14eval_models`, 137 Mo) et l'image Paddle |
| **Manquant** | Un moteur **llama.cpp** (téléchargement ou compilation) et les deux fichiers GGUF (1,82 Go). **Ce n'est donc pas faisable sans nouvelle autorisation** : je n'ai rien téléchargé. |
| Gain attendu | Poids quantifiés d'environ 0,9 Go contre 1,9 Go en fp32, et décodage plus rapide sur CPU. **C'est une attente, non une mesure** ; rien ne garantit de passer sous 120 s par page. |
| Protocole | Mêmes seuils G1 à G8, même jeu TEST scellé, même test de fumée préalable (3 images DEV, délai 300 s). Arrêt immédiat en cas d'échec. |

### État laissé

Conteneur d'évaluation arrêté. Image `veriflowx-p14eval:cpu` (2,8 Go) et volume `veriflowx-p14eval_models` (2,07 Go) **conservés**, aucune suppression. Corpus et scripts dans `%LOCALAPPDATA%\VeriFlowX-P14-eval\` (hors dépôt). Backend, venv et pile VeriFlow inchangés ; aucun commit ni push.

## P1.4 bis : test de fumée PaddleOCR-VL-1.8 GGUF (20/12/2026)

**Décision : NO-GO.** La piste GGUF est arrêtée. TEST n'a pas été exécuté.

Montage : llama.cpp b13548 (CPU), GGUF BF16 non quantifié, PP-DocLayoutV4, i7-1365U, conteneur hors réseau, 12 Go sans swap, un travailleur, 300 s par page. SHA-256 complets conformes :
`01583c92c074f87c87b6b79f40097848fdc79c752eb312dd77dfed4af61414ac` (modèle),
`7562bdda11508e21e988791409a01b2e65a7e7dd97d8ecd5baec475ec76ab567` (projecteur).

| Page DEV | Latence | Mise en page | Champs présents | Montants de lignes |
|---|---|---|---|---|
| classic-10 | 157 s | 10,1 s | 7/7 | 3/3 |
| grid-08 | 248 s | 7,4 s | 6/7 (total absent) | 5/5 |
| modern-11 | arrêt à 300 s | non mesurée | 0/7 | 0/5 |

| Critère figé | Mesure | Résultat |
|---|---|---|
| S1 : 3/3 pages sous 300 s | 2/3 | échec |
| S2 : médiane ≤ 120 s, max ≤ 240 s | médiane 203 s sur les 2 pages réussies, max ≥ 300 s | échec |
| S3 : pic ≤ 12 Go, aucun OOM | 3,2 Go (conteneur), 3,4 Go (processus), 0 OOM | réussite |
| S4 : ≥ 80 % des champs et des montants | champs 13/21 (62 %), montants 8/13 (62 %) | échec |

Chargement : llama-server 5,1 s, pipeline 27,1 s. Durée totale : 12,5 min. Arrêt des processus vérifié.

Constats et limites :
- Reconnaissance : environ 12 à 15 s par petite région, 43 s et 62 s pour les deux grands tableaux mesurés. La 3e page avait terminé 19 requêtes à l'arrêt.
- Grid-08 : le cadre du tableau détecté s'arrête au-dessus de la ligne « Total », qui manque dans la sortie.
- La reconstruction du tableau (OTSL vers HTML) prend 2 ms ; la reconnaissance du tableau est incluse dans le temps du modèle.
- Le temps cumulé des appels au modèle se chevauche et n'est pas une durée réelle.
- Bug du script de notation corrigé après l'exécution (cellules voisines fusionnées en un seul nombre) : montants 0/13 avant, 8/13 après. Critères et verdicts S1 à S4 inchangés.
- Trois images seulement ; le réglage des fils de llama.cpp (6) n'a pas été étudié.

Preuves (hors dépôt) : `%LOCALAPPDATA%\VeriFlowX-P14-eval\results\smoke-gguf\`.

Alternative proposée, sans téléchargement et non mesurée : conserver EasyOCR (médiane 24,7 s) et le texte natif PyMuPDF, puis reconstruire les tableaux à partir des coordonnées des mots, avec évaluation sur DEV contre G3 et G4.

## P1.4 ter — Clôture PaddleOCR-VL

**NO-GO définitif pour les deux configurations PaddleOCR-VL évaluées sur ce poste.** La voie PaddlePaddle CPU a terminé 0 page sur 2 avant 300 s. La voie GGUF a terminé 2 pages sur 3 avant 300 s, avec des latences de 157 s et 248 s et une couverture de 13/21 champs et 8/13 montants. Ces résultats closent les deux essais de fumée.

La qualification du pipeline hybride sur DEV est consignée dans [P1.4 ter — Document AI hybride](P14ter-document-ai-hybride.md).
