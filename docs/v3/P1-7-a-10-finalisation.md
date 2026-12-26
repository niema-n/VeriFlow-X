# P1.7 – P1.10 : bilan consolidé (sujet 4, pipeline Document AI)

Date : 2026-12-22. Ce rapport complète `P1-7-a-10-sujet4-ocr.md` et `P1-11-a-15-finalisation.md` sans refaire leurs mesures
(banc de 28 documents, extracteur DEV/EVAL, SROIE). Tout chiffre ci-dessous vient d'une exécution réelle ; les fichiers sont cités.

## P1.7 — Prétraitement : GO (module qualifié, activation par défaut non recommandée)

**Résolution.** `render_pdf_page(page, 150)` rend une A4 en 1240×1754 px (test à ±1 px). Balayage DPI, Tesseract psm6, 14 PDF à couche texte (`data/p1_ocr/p17-experiments.json`) :

| DPI | CER moyen | Latence médiane |
|---:|---:|---:|
| 100 | 0,250 | 0,41 s |
| **150** | **0,160** | 0,51 s |
| 200 | 0,154 | 0,67 s |
| 300 | 0,159 | 0,87 s |

150 DPI est sur le plateau (200 DPI : −0,6 pt, non significatif sur 14 documents, +30 % de latence ; 100 DPI dégrade de 9 pts). Conforme au cahier.

**Variantes sur pages dégradées** (même rendu 150 DPI, dégradations seedées 20261222 ; CER moyen, Tesseract psm6, 14 documents) :

| Variante | propre | inclinée 4° | bruit σ22 | faible contraste | flou | inclinée + bruit |
|---|---:|---:|---:|---:|---:|---:|
| brut | 0,160 | 0,195 | 0,168 | 0,161 | 0,544 | **1,613** |
| redressement seul | 0,160 | 0,183 | 0,168 | 0,161 | 0,544 | 0,198 |
| débruitage seul | 0,162 | 0,208 | 0,167 | 0,226 | 0,732 | 0,214 |
| CLAHE + netteté | 0,164 | 0,191 | **1,827** | 0,166 | 0,462 | **1,743** |
| binarisation adaptative | 0,199 | 0,189 | 0,875 | 0,175 | 0,503 | 0,976 |
| redress. + débruit. + binar. | 0,199 | 0,174 | 0,202 | 0,218 | 0,650 | 0,186 |
| **auto (critères mesurés)** | **0,160** | 0,183 | 0,168 | 0,166 | **0,462** | **0,198** |

Lecture : la binarisation et le CLAHE appliqués systématiquement dégradent (CLAHE amplifie le bruit : CER 1,8) ; le débruitage ne sert pas
sur ces pages. La politique **auto** (redresser si inclinaison fiable ≥ 0,5°, améliorer seulement si contraste ou netteté bas) est la moins risquée :
égale au brut sur page propre et bruitée, meilleure sur les pages inclinées (0,195 → 0,183), floues (0,544 → 0,462) et inclinées + bruitées (1,613 → 0,198),
mais **légèrement moins bonne sur le faible contraste (0,161 → 0,166)** : elle n'est donc pas « jamais pire ». Le seul gain net et robuste est le **redressement**
(le cas 1,613 est un échec catastrophique du brut sur 14 documents ; les écarts inférieurs à ~1,5 point de CER ne sont pas distinguables du bruit de mesure à cette taille d'échantillon). EasyOCR (4 factures synthétiques, 48 exécutions) est
insensible : CER 0,326–0,338 quelle que soit la variante, aucun gain.
Sur le banc réel de 28 documents (pages propres), l'auto n'a modifié qu'une photo floue : CER inchangé, +2 pts de champs (`data/p1_ocr/final/`).

**Décision.** Un bénéfice du redressement est observé sur des dégradations **synthétiques** appliquées à 14 documents (un seul moteur complet, pas d'intervalle de confiance,
dégradations choisies par nous) ; il n'est **pas** démontré sur des factures réelles dégradées, le corpus disponible étant propre. Le prétraitement reste donc
**désactivé par défaut** (module additif, jamais appelé par les services). Si vous voulez l'activer, la seule variante défendable est `auto`
(option `OCR_PREPROCESS=auto`, non implémentée : à autoriser). Ajouts : `denoise`, `binarize_adaptive`, `noise_level` (+2 tests, 18 verts).
Limites : dégradations synthétiques, 14 documents, Tesseract seul sur l'ensemble des variantes, EasyOCR sur 4 documents ; la qualification d'une activation exigerait des factures réelles dégradées.

## P1.8 — Tesseract vs EasyOCR : GO pour la politique hybride déjà intégrée, EasyOCR conservé

Disponibilité : **aucun Tesseract sur l'hôte Windows** (`where tesseract` : introuvable). Il est présent (5.5.0, fra+eng) dans l'image backend via apt, et le benchmark
tourne dans un conteneur éphémère, 6 cœurs, mêmes 28 documents, même rendu, même machine (`data/p1_ocr/final/`, `versions.txt`).

| Moteur | CER | WER | Champs justes | Faux | Latence méd./p95 | RAM pic |
|---|---:|---:|---:|---:|---:|---:|
| Tesseract psm6 | 0,160 | 0,185 | 0,421 | 0 | 0,79 / 1,63 s | 351 Mo |
| Tesseract psm3 | 0,174 | – | 0,411 | 0 | 0,86 / 1,68 s | 356 Mo |
| EasyOCR | 0,323 | 0,466 | 0,258 | 0,5 % | 15,1 / 29,0 s (12–25 s selon charge) | 4 251 Mo |

Précision / rappel / F1 par champ (garde P1.5 active ; FP = valeur fausse, FN = abstention ; `data/p1_ocr/final/p18-field-prf.md`) :

| Champ | Tess. psm6 P / R / F1 | Tess. psm3 P / R / F1 | EasyOCR P / R / F1 |
|---|---|---|---|
| n° facture | 1,00 / 0,33 / 0,50 | 1,00 / 0,37 / 0,54 | – / 0,00 / – |
| date | 1,00 / 0,44 / 0,62 | 1,00 / 0,44 / 0,62 | 1,00 / 0,30 / 0,46 |
| fournisseur | 1,00 / 0,32 / 0,49 | 1,00 / 0,57 / 0,73 | 0,86 / 0,21 / 0,34 |
| total TTC | 1,00 / 0,44 / 0,62 | 1,00 / 0,33 / 0,50 | 1,00 / 0,30 / 0,46 |
| sous-total, TVA | 1,00 / 0,44 / 0,62 | 1,00 / 0,33 / 0,50 | 1,00 / 0,30 / 0,46 |
| devise | 1,00 / 0,52 / 0,68 | 1,00 / 0,48 / 0,65 | 1,00 / 0,41 / 0,58 |
| **micro** | **1,00 / 0,42 / 0,59** | 1,00 / 0,41 / 0,58 | 0,98 / 0,26 / 0,41 |

Les erreurs sont presque toutes des **abstentions** (la garde retient la valeur) et non des valeurs fausses : la précision reste ≥ 0,98. EasyOCR ne retrouve **aucun**
numéro de facture (0/27) et fait la seule valeur fausse du banc (fournisseur). Le fournisseur est le seul champ où psm3 > psm6.

**Choix.** Pour les **PDF scannés** : Tesseract (CER −50 %, ~20× plus rapide, ~12× moins de mémoire ; smoke Docker 5 PDF : 66,7 s → 2,2 s). Pour les **images/photos** :
EasyOCR **n'est pas remplacé** : pas de vérité texte pour les photos de factures, et sur les tickets CORD (P1.9) EasyOCR est meilleur (CER 0,487 contre 0,666). La politique
est configurable (`OCR_ENGINE_POLICY=easyocr|tesseract|hybrid`) et le retour à EasyOCR seul tient en une variable.
Limites : 28 documents, 14 avec référence texte ; latence EasyOCR variable ; pas d'intervalle de confiance publié.

## P1.9 — Corpus public : GO (CORD v2 en échantillon léger), SROIE non téléchargé

| Corpus | Licence vérifiée | Taille | Décision |
|---|---|---|---|
| SROIE (ICDAR 2019) | portail RRC : aucune licence trouvée ; « MIT » seulement sur un dépôt de code tiers et une fiche HF miroir | 217 Mo + PyArrow | **non téléchargé** (droits académiques non établis) |
| **CORD v2** (`naver-clova-ix/cord-v2`) | **CC BY 4.0** (fiche) | test : 234 Mo (parquet) ; **échantillon via l'API de lecture : 2,75 Mo** | **retenu** |
| rajistics/sroie, mychen76/invoices-and-receipts_ocr_v1 | aucune licence | 577 Mo / 856 Mo | écartés |

Aucune autorisation de gros téléchargement n'était nécessaire : l'échantillon est de **30 tickets du split test** (2 753 101 octets, SHA-256 dans `data/p1_ocr/p19-cord/cord-manifest.json`,
attribution CC BY 4.0 incluse). Séparation et anti-fuite : split test officiel uniquement, **évaluation seule**, aucun réglage de l'extracteur ni du prétraitement sur ces images (le développement
n'utilise que le corpus V2 interne et IEB) ; vérification d'identifiants disjoints par construction (préfixe `cord-test-`). Classe `receipt` : jamais évalués sur les champs de facture (test dédié).

| Moteur (30 tickets) | CER | WER | F1 mots | Total retrouvé dans le texte | Latence méd./p95 | RAM pic |
|---|---:|---:|---:|---:|---:|---:|
| Tesseract psm6 | 0,666 | 0,980 | 0,333 | 17/30 (57 %) | 0,52 / 2,16 s | 324 Mo |
| Tesseract psm3 | 0,713 | 0,877 | 0,336 | 10/30 (33 %) | 0,46 / 1,54 s | 327 Mo |
| **EasyOCR** | **0,487** | 0,846 | **0,507** | **20/30 (67 %)** | 6,3 / 25,0 s | 3 530 Mo |

Sur photos de tickets, l'ordre est **inversé** par rapport aux PDF de factures : EasyOCR gagne. C'est le motif expérimental de ne pas le remplacer. Limites des métriques CORD : (1) la référence est reconstruite depuis `valid_line` (lignes triées par ordonnée, mots par abscisse) : l'ordre de lecture, les espaces et les formats de nombres diffèrent de ceux de l'OCR, donc le **CER absolu est pessimiste et non comparable** à celui des PDF (il ne sert qu'à comparer les moteurs entre eux) ;
(2) « total retrouvé » est un test de sous-chaîne sur les seuls chiffres (`60.000` → `60000`) : il est **optimiste** (une suite de chiffres peut apparaître par hasard, la ligne « total » n'est pas identifiée) et ne vaut pas exactitude de champ ;
(3) 30 tickets (3 % du corpus), un seul passage, pas d'intervalle de confiance : sur 30 tickets, 20/30 contre 17/30 n'est pas une différence significative, seul l'écart de CER (0,487 contre 0,666) est net ;
(4) tickets photographiés, domaine différent des factures. Ces résultats ne se transposent **pas** aux factures et ne qualifient aucun champ.

## P1.10 — Conformité au sujet 4 : GO (exigences obligatoires couvertes, extensions assumées)

Source : cahier de charges (4 étapes). Niveaux : **O** obligatoire, **R** recommandé, **E** extension avancée.

| # | Étape | Exigence | Niv. | Statut | Preuve |
|---|---|---|---|---|---|
| 1 | Acquisition | Jeu de données public type SROIE / Receipt OCR | O | **Couvert** : CORD v2 (CC BY, 30 tickets) + IEB v1 (CC BY, 181 documents) ; SROIE écarté pour licence | `p19-cord/`, `p19-corpus-selection.json` |
| 2 | Acquisition | Import PDF / images par l'application | O | Couvert (routes documents, tests existants) | suite de tests documents |
| 3 | Prétraitement | PDF → images à 150 DPI | O | **Couvert** et mesuré (plateau 150 DPI) | `p17-experiments.json`, test A4 1240×1754 |
| 4 | Prétraitement | Redressement (deskew) | R | Couvert, option ; gain 1,613 → 0,198 sur page inclinée + bruitée | tableau P1.7, capture 1 |
| 5 | Prétraitement | Débruitage, contraste, binarisation | E | Implémentés et **mesurés** ; non activés (dégradent ou sans gain) | tableau P1.7 |
| 6 | OCR | Tesseract sur CPU, texte brut | O | **Couvert** : Tesseract 5.5 dans l'image backend, PDF scannés | `final/`, smoke Docker |
| 7 | OCR | Comparaison avec un autre moteur | E | Couvert : EasyOCR, CER/WER/latence/RAM, PDF et tickets | tableaux P1.8, P1.9 |
| 8 | OCR | Choix de moteur configurable, tracé | E | Couvert (`OCR_ENGINE_POLICY`, trace dans `provenance`) | `test_ocr_engine.py` |
| 9 | Extraction | Regex Python : date, total, n° de facture | O | **Couvert** ; EVAL non vu pendant le développement : 8,7 % → 64,8 % exact, 0 faux | `extractor_eval.py`, P1.11–15 |
| 10 | Extraction | Champs étendus (fournisseur, HT/TVA, devise) | E | Couvert avec contrôles financiers et abstention | P/R/F1 P1.8 |
| 11 | Extraction | Contrôle/correction par l'utilisateur avant enregistrement, export | R | Couvert : corrections locales, export CSV/JSON protégé contre l'injection de formules | `test_exports.py` |
| 12 | Évaluation | Métriques sur échantillon | R | Couvert : CER, WER, F1 mots, P/R/F1 champs, latence, RAM | ce rapport |
| 13 | Limites | Reconnaître ce qui n'est pas qualifié | R | Couvert (voir limites) | – |

Captures authentiques (sorties réelles d'exécution, pas de maquette), `docs/v3/captures-p1/` : `1-pretraitement-page-degradee.png` (brut CER 4,333 → auto 0,013),
`2-tesseract-facture-synthetique.png`, `3-tesseract-ticket-cord.png`, `4-easyocr-ticket-cord.png`.

## Tests exécutés (réellement)

- `tests/test_image_preprocessing.py` : 18 verts ; `tests/test_p1_finalisation_tools.py` : 4 verts (P/R/F1, référence CORD, classe ticket).
- Suite complète : **882 passés, 12 ignorés, 0 échec** (4 min 47 s).

## Limites restantes

1. Photos et scans de factures sans vérité texte : Tesseract non qualifié, EasyOCR conservé pour les images.
2. Prétraitement : bénéfice démontré seulement sur dégradations synthétiques (14 documents) ; corpus réel propre.
3. SROIE non mesuré (licence) ; CORD : 30 tickets, référence approximative, pas de champs de facture.
4. Français peu représenté (6 synthétiques natifs) ; la généralisation est surtout mesurée en anglais.
5. Image Docker non reconstruite (Tesseract installé à la volée pour les mesures) ; reconstruction à autoriser.

## Fichiers

Créés : `scripts/p1_ocr/{cord_sample,p17_experiments,p18_field_prf,p1_captures,run_p17_docker.sh,run_p19_docker.sh}`, `tests/test_p1_finalisation_tools.py`, `data/p1_ocr/p17-experiments.json`,
`data/p1_ocr/p19-cord/`, `data/p1_ocr/final/p18-field-prf.{json,md}`, `docs/v3/captures-p1/*.png`, ce rapport.
Modifiés : `backend/app/services/image_preprocessing_service.py` (ajouts seuls), `scripts/p1_ocr/bench_ocr.py` (référence/total des tickets), `tests/test_image_preprocessing.py`.
Non touchés : segmentation P2.x, TEST/QUAL, frontend, Git, autres services backend.
