# P1.11 – P1.15 — Finalisation fonctionnelle de P1 Document AI

22 décembre 2026. **875 tests réussis, 12 ignorés** (la suite complète, dont 43 nouveaux tests P1). Aucun fine-tuning, aucun fichier de P2.15, ni TEST, ni QUAL, ni frontend, aucun commit. Suite de [P1.7-P1.10](P1-7-a-10-sujet4-ocr.md) (benchmark Tesseract/EasyOCR, prétraitement).

## Verdicts

| Tâche | Verdict | Mesure clé |
| --- | --- | --- |
| P1.11 Intégration OCR hybride | **GO** (image Docker à reconstruire) | PDF scannés : Tesseract en 0,44 s contre 10-25 s, trace dans la réponse ; images : EasyOCR inchangé |
| P1.12 Généralisation de l'extraction | **GO avec réserves** | Champs justes (API) **DEV 6,9 % → 59,0 %**, **EVAL 8,7 % → 64,8 %** ; faux 0 % → 0,4 % (DEV) et 0 % (EVAL) |
| P1.13 Corpus public | **NO-GO pour SROIE ; GO pour l'alternative (sélection)** | Aucune licence des données d'origine : pas de téléchargement, pas de PyArrow |
| P1.14 Export CSV et JSON | **GO** | 16 tests, garde locale, formules neutralisées |
| P1.15 Qualification et clôture | **GO avec réserves** | Benchmark final et matrice ci-dessous ; réserves en section 6 |

## P1.11 — OCR hybride configurable et traçable

[ocr_engine_service.py](../../backend/app/services/ocr_engine_service.py), appelé par `ocr_service` et `hybrid_extraction_service`. **PyMuPDF reste prioritaire** pour tout PDF avec couche texte : l'OCR n'est appelé qu'aux pages sans texte. Politique `OCR_ENGINE_POLICY` : `easyocr` (historique), `tesseract` (forcé), `hybrid` (défaut) ; `TESSERACT_CMD`, `TESSERACT_LANGS` (`fra+eng`), `TESSERACT_PSM` (6, valeurs validées contre l'injection). En `hybrid`, une seule catégorie est qualifiée pour Tesseract : **page PDF rastérisée** (benchmark P1.8). **Images et photos** : EasyOCR, faute de vérité texte mesurée ; le **mode contextuel** (géométrie des lignes) reste sur EasyOCR. Repli EasyOCR automatique et tracé si Tesseract est absent, plante ou dépasse 120 s.

**Traçabilité** : chaque page traitée par Tesseract ou après repli porte `method`, `ocr_engine`, `ocr_engine_reason` (`category_qualified`, `tesseract_unavailable_fallback`, `tesseract_failed_fallback:…`), `ocr_policy`, `ocr_engine_version` ; l'historique d'extraction enregistre en plus `provenance.pages` (additif). **Contrat d'API validé préservé** : une page EasyOCR sans écart garde exactement ses anciennes clés (le test historique `test_image_extraction` est inchangé et passe). **Docker** : `tesseract-ocr`, `-fra`, `-eng` ajoutés au `Dockerfile` et `OCR_ENGINE_POLICY=hybrid` ; **l'image n'a pas été reconstruite** (téléchargement de torch). Les 73 paquets (31 Mio) sont en revanche validés sur la même base Debian 13.

**Preuve d'exécution** (conteneur de l'image backend, Tesseract 5.5.0 réel, PDF scannés fabriqués à 150 DPI, [integration-smoke.json](../../data/p1_ocr/final/integration-smoke.json)) : politique `easyocr` 66,7 s pour 5 documents (10-25 s la page), politique `hybrid` **2,2 s** (0,41-0,46 s la page), méthode `tesseract` et raison `category_qualified` sur chaque page, champs retrouvés 5/5/5/5/2 contre 3/3/3/3/2. Tests : [test_ocr_engine.py](../../tests/test_ocr_engine.py), 13.

## P1.12 — Généralisation de l'extracteur

**Séparation** : 117 PDF natifs (111 IEB v1 CC BY 4.0 et 6 synthétiques FR) répartis par SHA-256 (graine fixée) : **DEV 80 documents** (diagnostic et corrections), **EVAL 37** (jamais lus un à un ; seuls des agrégats ont été regardés, quatre fois ; deux corrections tardives, VAT sans parenthèses et « Total Exclusive », viennent d'un test unitaire écrit sur du texte synthétique, pas d'EVAL). Mesure sur la couche texte, avec les garde-fous P1.5 comme l'API ([extractor_eval.py](../../scripts/p1_ocr/extractor_eval.py)).

**Diagnostic (DEV)** : l'extracteur n'avait que des motifs français : devises EUR et MAD seulement ; dates JJ/MM/AAAA seulement ; libellés « TVA », « Sous-total » ; montants avec symbole **après** le nombre ; numéro de facture seulement en début de ligne ; deux colonnes d'en-tête non gérées. Sur les factures US, le résultat « wrong » restant (dates) était en réalité retenu par les garde-fous, qui supposaient eux aussi JJ/MM.

**Corrections** : devises USD, GBP, ZAR, CAD, AUD, CHF et « £ » ; « $ » seul reste **ambigu** (abstention) sauf preuve américaine (code USD ou adresse « OH 43215 ») ; montants préfixés (`$346.50`, `R 37 501,09`, `N$ 11,078.41`) ; libellés Subtotal, Sales Tax (7.5 %), VAT 15 %, Total Due, Amount Due, Grand Total, Total Exclusive ; « Tax ID/No » jamais pris pour un montant ; « Due Date » n'est plus un concurrent de la date de facture ; dates en toutes lettres (« March 12, 2024 », « 12 mars 2024 ») et MM/JJ/AAAA **seulement avec preuve** (adresse US ou USD sans indice français) ; « Invoice # » en colonne ; raison sociale d'en-tête seulement avec forme juridique ou bloc rue + code postal américain ; un sous-total égal au total alors qu'une TVA existe devient une abstention. **Garde-fous adaptés sans les affaiblir** : le contrôle des dates connaît maintenant la convention prouvée par le document (une date ambiguë sans preuve reste retenue ; deux conventions mélangées retenues ; la lecture doit suivre la convention prouvée) ; `$` vaut USD pour le contrôle de devise seulement avec la même preuve. Les contrôles de cohérence HT + TVA = TTC, la corroboration OCR des montants et l'abstention sont inchangés.

| Partition (garde-fous API) | Documents | Champs justes avant → après | Faux avant → après | Abstention avant → après |
| --- | ---: | ---: | ---: | ---: |
| **DEV** | 80 | 6,9 % → **59,0 %** | 0,0 % → 0,4 % (2 sous-totaux) | 93,1 % → 40,6 % |
| **EVAL** | 37 | 8,7 % → **64,8 %** | 0,0 % → **0,0 %** | 91,3 % → 35,2 % |

Par champ après correction, DEV : devise 34/79, date 51/79, numéro 49/79, sous-total 52/79 (2 faux), TVA 36/79, total 50/79, fournisseur 55/80 ; EVAL : 18/36, 22/36, 24/36, 29/36, 22/36, 27/36, 22/37. Résultats bruts : [p112-baseline-summary.json](../../data/p1_ocr/p112-baseline-summary.json), [p112-after-summary.json](../../data/p1_ocr/p112-after-summary.json). **Non-régression française** : les 6 synthétiques et toute la suite (dont les tests FR des champs, garde-fous, lignes, rapprochement) passent ; 13 tests ajoutés ([test_extraction_generalisation.py](../../tests/test_extraction_generalisation.py)). **Reste en abstention volontaire** : deux lignes de taxe, devises « R » ou « N$ » sans code, colonnes PDF collées, sous-totaux de section. Les 2 faux DEV sont des sous-totaux de section sur des documents à sections multiples.

## P1.13 — Corpus public

**Licence d'origine de SROIE non établie.** Portail officiel ICDAR 2019 (RRC) : téléchargement derrière inscription ; pages de téléchargement, conditions, FAQ et présentation interrogées : **aucune licence ni condition d'usage** (le seul « licence » trouvé est « license plate »). La licence MIT visible appartient au code d'un dépôt GitHub tiers et l'étiquette MIT du miroir Hugging Face ne peut pas licencier des données issues de la compétition. Preuves : [p19-corpus-selection.json](../../data/p1_ocr/p19-corpus-selection.json) (`licence_verification_p113`, empreintes des pages). Votre condition (droits académiques établis) n'étant pas remplie : **aucun téléchargement de 217 Mo, aucun PyArrow**. **Alternative retenue : CORD v2** (`naver-clova-ix/cord-v2`, **CC BY 4.0** sur la carte officielle du dépôt), split de test de 234 Mo (100 tickets) ; **non téléchargé**, faute d'autorisation explicite pour cette alternative.

**Tickets contre factures** : le banc a maintenant `document_class` ; un ticket est évalué en OCR seulement (CER, WER), **jamais** avec des champs facture (HT, TVA, TTC, n°) ; test dédié. Aucun ticket n'étant disponible localement, le benchmark P1.15 porte sur des factures (IEB v1, synthétiques FR) et **ne dit rien sur les tickets**.

## P1.14 — Export CSV et JSON

`GET /api/v1/exports/invoices.json` et `.csv` ([export_service.py](../../backend/app/services/export_service.py), [exports.py](../../backend/app/api/routes/exports.py)), filtre `status` (pending, approved, rejected) et `limit` 1-5000. Contenu par facture : champs (numéro, date, fournisseur, client, HT, TVA, TTC, devise), **statut de validation**, `requires_review`, **corrections humaines** (champ, ancienne et nouvelle valeur, motif, auteur, date), **provenance** (méthode d'extraction, source du texte natif ou OCR, moteurs OCR par page, date), **anomalies** (avertissements, champs retenus, cohérence des montants). **Accès** : mêmes règles que les routes locales de correction (`APP_ENV=local`, drapeau `ENABLE_LOCAL_INVOICE_CORRECTIONS`, boucle locale, même origine, aucun en-tête de proxy) : sinon 404 ; la route n'existe pas dans l'application par défaut ; lecture seule (POST refusé). **Injection de formules** : toute cellule texte commençant par `=`, `+`, `-`, `@`, tabulation ou retour chariot est préfixée d'une apostrophe (nom de fichier, numéro, fournisseur, client, devise, méthodes, avertissements) ; les montants formatés par l'application (dont `-20.00`) ne sont pas modifiés ; BOM UTF-8, `Cache-Control: no-store`, nom de fichier fixe. 16 tests ([test_exports.py](../../tests/test_exports.py)).

## P1.15 — Benchmark comparatif final (conteneur de l'image backend, CPU, 28 documents, graine 20261222)

| Moteur | Prétraitement | CER | WER | Champs justes avant → après | Faux | Latence méd. / p95 (s) | RAM (Mo) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Tesseract psm 6** | non | **0,160** | 0,185 | 0,300 → **0,421** | 0,0 % | 0,79 / 1,63 | 351 |
| Tesseract psm 3 | non | 0,174 | 0,186 | 0,274 → 0,411 | 0,0 % | 0,86 / 1,68 | 356 |
| Tesseract psm 3 | oui | 0,174 | 0,186 | 0,279 → 0,432 | 0,0 % | 0,78 / 1,74 | 401 |
| EasyOCR | non | 0,323 | 0,466 | 0,211 → 0,258 | 0,5 % | 15,1 / 29,0 | 4 251 |

Les champs sont mesurés avec garde-fous sur le texte OCR (montants à corroborer). **Prétraitement : bénéfice non démontré, donc laissé désactivé par défaut** : +2 points de champs justes, venant d'**un seul** document (photo floue) sur 28, CER inchangé. La latence d'EasyOCR varie du simple au double d'une passe à l'autre (charge machine) : l'ordre de grandeur est solide, la valeur non.

## Matrice de conformité au sujet 4 (mise à jour)

| # | Exigence | Preuve | Mesure | État |
| --- | --- | --- | --- | --- |
| 1 | Base : Receipt OCR / SROIE | p19-corpus-selection.json | licence SROIE non établie : non téléchargé ; alternative CORD v2 (CC BY 4.0) sélectionnée ; mesures sur factures IEB v1 et synthétiques | **Partiel** |
| 2 | PDF en images à 150 DPI | `render_pdf_page`, 16 tests ; routage OCR | A4 = 1241 × 1754 px ; **le chemin de production rend toujours à 144 DPI** (prétraitement désactivé) | **Conforme (option)** |
| 3 | Redressement optionnel | `estimate_skew`, `deskew` | erreur < 0,7° ; aucun gain mesuré sur le banc | **Conforme** |
| 4 | Texte brut par Tesseract sur CPU | `ocr_engine_service`, Dockerfile, smoke Docker | **intégré** pour les pages PDF scannées (0,44 s) ; images : EasyOCR | **Conforme** (image à reconstruire) |
| 5 | Modélisation par expressions régulières | `field_extraction_service` généralisé | 59-65 % de champs justes sur factures EN/FR, 0-0,4 % de faux | **Conforme**, généralisation partielle |
| 6 | Date, total, numéro de facture | `extract_invoice_fields`, garde-fous | date 51/79, total 50/79, numéro 49/79 (DEV) ; 22, 27, 24 sur 36 (EVAL) | **Conforme**, mesuré |
| 7 | Structuration | JSON de l'API, export CSV/JSON | statuts, provenance, anomalies | **Conforme** |
| 8 | CPU seulement | EasyOCR `gpu=False`, Tesseract | aucun GPU | **Conforme** |
| 9 | Évaluation chiffrée | CER, WER, champs, latence, RAM | tableau P1.15 | **Conforme** |
| 10 | Correction humaine et export | PATCH des champs ; `/exports/…` | 8 champs corrigeables avec motif ; export CSV/JSON, formules neutralisées | **Conforme** |
| 11 | Qualité logicielle | `pytest` | 875 réussis, 12 ignorés | **Conforme** |

## Limitations restantes

1. Photos et scans restent sur EasyOCR (lent, 4 Go) : Tesseract n'y est pas qualifié, faute de vérité texte ; à mesurer avant tout élargissement.
2. Le français n'a que 6 synthétiques natifs plus les tests ; la généralisation a été mesurée surtout sur l'anglais (IEB). Un corpus de factures françaises réelles manque.
3. Les champs sur images restent faibles (10-16 % de champs justes) : OCR de photos, mise en page et extracteur ensemble.
4. SROIE et CORD non téléchargés : aucune mesure sur tickets.
5. Image Docker non reconstruite (le `Dockerfile` est modifié ; la reconstruction télécharge torch).
6. Les deux faux sous-totaux DEV (sections multiples) montrent qu'un libellé « Subtotal » reste sémantiquement ambigu.

## Fichiers

Modifiés : `backend/app/services/ocr_service.py`, `hybrid_extraction_service.py`, `field_extraction_service.py`, `field_verification_service.py`, `invoice_persistence_service.py` (provenance additive), `backend/app/main.py` (route d'export dans la branche locale), `Dockerfile`, `tests/conftest.py` (politique `easyocr` dans les tests). Créés : `ocr_engine_service.py`, `export_service.py`, `api/routes/exports.py`, `image_preprocessing_service.py` ; tests `test_ocr_engine.py`, `test_extraction_generalisation.py`, `test_exports.py` ; `scripts/p1_ocr/` (`extractor_eval.py`, `docker_integration_smoke.py`, benchmark, sélection P1.9) ; `data/p1_ocr/` (baselines, résultats, benchmark final, smoke, licence).
