# P1.7 – P1.10 — Sujet 4 : extraction d'informations par OCR (images et PDF)

> **Mise à jour** : la suite fonctionnelle (OCR hybride intégré, extracteur généralisé, export, licence SROIE, matrice révisée) est dans [P1-11-a-15-finalisation.md](P1-11-a-15-finalisation.md). Ce document reste la référence du benchmark initial et du prétraitement.

22 décembre 2026. Référence : *Cahiers des charges corrigés, Sujet 4 (OCR-Based Information Extraction from Images and PDFs)* : prétraitement (PDF en images à 150 DPI, redressement optionnel), Tesseract sur CPU, modélisation par expressions régulières, extraction de la date, du total et du numéro de facture ; base suggérée : Receipt OCR / SROIE. Le backend V2 n'a **pas** été modifié (832 tests verts, 12 ignorés) ; aucun fichier du pipeline de segmentation ni de la campagne P2.15 n'a été touché ; aucun commit.

## Bilans GO / NO-GO

| Tâche | Décision | En une ligne |
| --- | --- | --- |
| P1.7 Prétraitement | **GO** | Module additif testé (16 tests) : 150 DPI, redressement, amélioration quand nécessaire ; **désactivé par défaut**, comportement validé inchangé ; gain non mesurable sur ce corpus. |
| P1.8 Benchmark Tesseract / EasyOCR | **GO** | Exécuté sur CPU dans l'image backend : Tesseract bat EasyOCR sur CER, WER, champs, latence et RAM. Le remplacement d'EasyOCR est **justifié pour les PDF** mais **non appliqué** (autorisation requise). |
| P1.9 Corpus public | **GO sélection, téléchargement en attente** | SROIE (652 tickets, 217 Mo, licence à confirmer) retenu ; rien n'a été téléchargé. |
| P1.10 Conformité | **GO (matrice produite)** ; conformité du sujet 4 : **partielle** | Trois écarts : Tesseract absent du backend, SROIE non mesuré, pas d'export. |

## P1.7 — Prétraitement ([image_preprocessing_service.py](../../backend/app/services/image_preprocessing_service.py), [tests](../../tests/test_image_preprocessing.py))

**Vérifié** : `ocr_service` rend les PDF à l'échelle 2,0, soit 144 DPI, sans redressement ni amélioration. **Complété** (module additif, non appelé par défaut) : `render_pdf_page(dpi=150)` (A4 = 1241 × 1754 px, plafonné comme l'existant), `estimate_skew` par profil de projection (erreur < 0,7° de −8° à +11° sur pages synthétiques), `deskew`, `enhance` (CLAHE et masque flou) et `preprocess`, qui n'agit que si c'est justifié (inclinaison entre 0,5° et 15° avec confiance suffisante ; contraste encre/papier < 100 ou netteté < 1 000).

**Défaut trouvé par le benchmark et corrigé** : la première version jugeait le contraste par l'écart-type global du gris. Une page blanche à texte clairsemé est ainsi prise pour une page terne : 22 des 28 documents étaient « améliorés » et le CER Tesseract des factures synthétiques passait de **0,013 à 0,283** ([preuve conservée](../../data/p1_ocr/runs/v1-defective-criterion/tesseract-pre-v1.json)). Critère remplacé par l'écart des classes d'Otsu et la netteté près de l'encre ; test de non-régression ajouté. Avec le critère corrigé, 1 document sur 28 est amélioré, 0 redressé, et les résultats sont identiques ou meilleurs (CER Tesseract 0,174 dans les deux cas ; champs justes 0,274 → 0,279). **Conclusion** : sur un corpus de pages propres, le prétraitement n'apporte rien de mesurable ; il reste une option protégée par ses critères, pour les photos inclinées ou floues, non représentées ici.

## P1.8 — Benchmark Tesseract contre EasyOCR ([bench_ocr.py](../../scripts/p1_ocr/bench_ocr.py), [données](../../data/p1_ocr/))

**Reproductibilité.** Image backend `veriflowx-demo:local` (Debian 13, Python 3.11, EasyOCR 1.7.2, torch 2.15 CPU) ; Tesseract 5.5.0 installé dans le conteneur éphémère (apt, 31 Mio, `fra+eng`) ; 6 cœurs et 8 Go alloués ; sous-ensemble tiré avec la graine 20261222 dans le manifeste P0 (28 documents : 8 synthétiques VeriFlow, 10 PDF et 10 images IEB v1, CC BY 4.0) avec empreintes vérifiées ; chaque configuration dans son propre processus ; mémoire = pic du processus et de ses enfants. Lancement : `scripts/p1_ocr/run_benchmark_docker.sh`. **Vérité** : couche texte du PDF natif (14 documents, CER/WER) et champs attendus du manifeste (28 documents). Extraction des champs : `extract_invoice_fields` inchangé. Page 1 seulement, PDF rendus à 150 DPI.

| Moteur | Prétraitement | CER | WER | F1 mots | Champs justes | dont date/total/n° | Faux | Abstention | Latence méd. / p95 (s) | RAM pic (Mo) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Tesseract psm 3** | non | 0,174 | 0,186 | 0,963 | 0,274 | 0,296 | 0,026 | 0,700 | 0,75 / 2,30 | 356 |
| Tesseract psm 3 | oui | 0,174 | 0,186 | 0,963 | 0,279 | 0,309 | 0,026 | 0,695 | 0,74 / 1,37 | 402 |
| **Tesseract psm 6** | non | **0,160** | 0,185 | 0,942 | **0,300** | 0,309 | **0,011** | 0,689 | 0,70 / 2,15 | 350 |
| EasyOCR (config. backend) | non | 0,323 | 0,466 | 0,861 | 0,211 | 0,198 | 0,016 | 0,774 | 24,8 / 86,4 | 4 251 |
| EasyOCR | oui | 0,323 | 0,466 | 0,861 | 0,211 | 0,198 | 0,011 | 0,779 | 12,2 / 23,5 | 4 267 |

Par type : **factures synthétiques FR** (champs justes) Tesseract psm 6 **100 %**, psm 3 89 %, EasyOCR 71 % ; **PDF IEB** : CER 0,22-0,24 contre 0,32, mais champs justes 2-3 % (EasyOCR 0 %) ; **images IEB** : 0-1,4 %. **Plafond de l'extracteur** : même avec la couche texte exacte, il ne donne que 12,5 % de champs justes sur les 10 PDF IEB (86 % d'abstention) et 100 % sur les synthétiques ([p18-ceiling-text-layer.json](../../data/p1_ocr/p18-ceiling-text-layer.json)) : l'écart sur IEB vient de l'extracteur (factures anglo-saxonnes), pas de l'OCR.

**Lecture.** Tesseract est 17 à 35 fois plus rapide, utilise 12 fois moins de mémoire, a un CER deux fois plus bas et plus de champs justes. **Réserves** : 28 documents seulement ; CER sur 14 PDF propres rendus (aucune vérité texte pour les images, scans et photos, où EasyOCR pourrait mieux faire) ; la latence d'EasyOCR a varié du simple au double entre deux passages identiques (24,8 s puis 12,2 s pour des sorties identiques) à cause de la charge de la machine : l'ordre de grandeur est sûr, pas la valeur exacte ; init EasyOCR 8-11 s. **Remplacement d'EasyOCR** : justifié expérimentalement pour les pages PDF imprimées, non établi pour les photos ; **non fait** (backend préservé). Proposition, à autoriser : Tesseract comme moteur par défaut des PDF rastérisés derrière un drapeau, EasyOCR en repli, ajout de Tesseract à l'image Docker (≈ 31 Mo).

## P1.9 — Corpus public ([sélection](../../data/p1_ocr/p19-corpus-selection.json), [script](../../scripts/p1_ocr/p19_corpus_selection.py), [adaptateur](../../scripts/p1_ocr/sroie_adapter.py))

Métadonnées interrogées seulement (API Hugging Face, serveur de visualisation, API GitHub) ; **rien n'a été téléchargé**.

| Candidat | Licence affichée | Taille | Lignes | Verdict |
| --- | --- | ---: | ---: | --- |
| **`arvindrajan92/sroie_document_understanding`** (SROIE 2019) | MIT (affirmée par le dépôt tiers) | **217 Mo**, 1 fichier | 652 | **Retenu** : image + boîtes, textes et étiquettes company/date/address/total, révision `3e9c4eb6` |
| `naver-clova-ix/cord-v2` | **CC BY 4.0** | 2,3 Go | 1 000 | Licence la plus claire, trop volumineux sans autorisation |
| `rajistics/sroie` | aucune | 577 Mo | 626 | Écarté (licence absente) |
| `katanaml-org/invoices-donut-data-v1` | MIT | 198 Mo | 501 | Factures synthétiques, utile en complément |
| GitHub `zzzDavid/ICDAR-2019-SROIE` | MIT | 285 Mo | - | Référence amont, plus lourd |

**Réserve de licence** : les jeux SROIE viennent de la compétition ICDAR 2019 dont les conditions de réutilisation n'ont pas pu être vérifiées ici ; l'étiquette MIT est celle d'un miroir tiers. Usage académique du sujet 4 : acceptable avec attribution ; usage commercial : non établi. Limite de contenu : SROIE n'a ni numéro de facture ni lignes ; seuls date et total (et société) sont mesurables. L'adaptateur (ordre de lecture, dates sans ambiguïté, jamais devinées, total) est testé sur des lignes synthétiques au schéma publié ; la lecture du parquet exige `pyarrow`, absent, et n'est pas testée. **Téléchargement : en attente de votre autorisation** (`p19_corpus_selection.py fetch --authorized`, 217 Mo).

## P1.10 — Matrice de conformité au sujet 4

| # | Exigence du cahier | Preuve | Résultat mesuré | État |
| --- | --- | --- | --- | --- |
| 1 | Base : Receipt OCR / SROIE | p19-corpus-selection.json | sélectionné, non téléchargé ; benchmark fait sur IEB v1 (CC BY 4.0) et factures synthétiques | **Partiel** |
| 2 | PDF converti en images à 150 DPI | `render_pdf_page`, tests | A4 = 1241 × 1754 px ; le pipeline en production rend à 144 DPI | **Conforme (option)**, non branché par défaut |
| 3 | Correction optionnelle de l'inclinaison | `estimate_skew`, `deskew` | erreur < 0,7° sur −8° à +11° ; aucun document du banc n'en a eu besoin | **Conforme** |
| 4 | Texte brut par Tesseract sur CPU | bench_ocr.py, Docker | Tesseract 5.5.0 : CER 0,16-0,17, 0,7 s/page, 350 Mo ; **le backend utilise EasyOCR** | **Écart** (benchmark fait, intégration à autoriser) |
| 5 | Modélisation par expressions régulières | `field_extraction_service` (regex, garde-fous) | 100 % de champs justes sur factures FR avec Tesseract psm 6 ; 12,5 % de plafond sur IEB en anglais | **Conforme**, généralisation limitée |
| 6 | Extraction de date, total, numéro de facture | `extract_invoice_fields`, `/documents/{id}/fields` | date/total/n° : 0,31 (psm 6) sur le mix ; 100 % sur synthétiques | **Conforme**, mesuré |
| 7 | Structuration des champs | JSON : HT, TVA, TTC, devise, fournisseur, avertissements | « s'abstenir plutôt qu'inventer » : faux 1,1-2,6 % | **Conforme** |
| 8 | Exécution sur CPU | EasyOCR `gpu=False`, Tesseract CPU | aucun GPU requis | **Conforme** |
| 9 | Évaluation chiffrée | CER, WER, champs, latence, RAM | tableau P1.8 | **Conforme** |
| 10 | Correction humaine et export (catalogue des projets, n° 11) | PATCH des champs, historique | 8 champs corrigeables avec motif ; **aucune route d'export trouvée** | **Partiel** |
| 11 | Qualité logicielle | `pytest` | **832 réussis, 12 ignorés** (dont 26 nouveaux : 16 prétraitement, 5 métriques, 5 SROIE) | **Conforme** |

## Fichiers

Créés : `backend/app/services/image_preprocessing_service.py` (additif, appelé par aucun service), `tests/test_image_preprocessing.py`, `tests/test_ocr_benchmark_metrics.py`, `tests/test_sroie_adapter.py`, `scripts/p1_ocr/` (`bench_ocr.py`, `ocr_metrics.py`, `p19_corpus_selection.py`, `sroie_adapter.py`, `run_benchmark_docker.sh`), `data/p1_ocr/` (résultats des cinq configurations, de la première version défectueuse, manifeste, plafond, sélection P1.9), ce document. Aucun fichier existant modifié.

## Blocages et décisions à autoriser

1. **Remplacer ou doubler EasyOCR par Tesseract** dans `ocr_service` et l'image Docker : preuves réunies pour les PDF, pas pour les photos ; non fait.
2. **Télécharger SROIE** (217 Mo) pour mesurer date et total sur de vrais tickets, avec confirmation de la licence ; `pyarrow` (≈ 40 Mo) sera alors nécessaire.
3. **Brancher le prétraitement 150 DPI** : sans effet mesuré ici ; à décider après le corpus SROIE.
4. **Route d'export** (écart n° 10) : développement backend, non commencé.
5. L'extracteur de champs plafonne à 12,5 % sur les factures anglo-saxonnes : chantier d'extraction, indépendant du choix du moteur OCR.
