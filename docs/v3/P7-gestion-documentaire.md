# P7.B1–B2 — Extraction documentaire : moteur, qualification, verdicts

> Date : 2026-12-25. Périmètre : B1 (extraction) et B2 (tableaux). B3 à B6 non commencés.
> Aucun commit, aucun entraînement, aucun téléchargement. Corpus TEST et QUAL scellés non ouverts. Vitrine (18084) non modifiée : elle exécute toujours l'ancien code.

## Synthèse

Sur 149 documents jamais utilisés pour le développement, le nouveau moteur extrait **796 champs exacts contre 378** pour l'ancien, affirme **18 valeurs fausses contre 43**, et **aucune valeur critique fausse** (date, HT, TVA, TTC, devise). Aucun champ juste sur PDF natif n'est perdu.

**Un critère fixé à l'avance échoue (P2, taux de valeurs fausses).** Sur les photos et scans réels, le nouveau moteur affirme 3 valeurs fausses, dont 1 numéro de facture, là où l'ancien s'abstenait presque toujours.

**Verdict : GO avec réserves, et le moteur n'est pas activé** (`DOCUMENT_ENGINE=legacy` par défaut). Aucune capacité d'extraction n'a obtenu un GO sans réserve. L'activation est une décision à prendre (§6).

## 1. Causes racines générales

Les trois factures de démonstration (#11, #12, #13) n'ont servi que de cas de régression. Leurs échecs relèvent de causes générales, réparties en trois familles.

| Famille | Cause | Effet observé |
|---|---|---|
| Lecture OCR | EasyOCR, utilisé en premier sur les images, lit moins bien et bien plus lentement que Tesseract sur les documents DEV (voir §3) | Chiffres perdus, latence élevée |
| Lecture OCR | En-têtes clairs sur fond sombre illisibles pour Tesseract ; « : » supprimé au nettoyage ; dates coupées par une espace (« 23/09 /2025 ») | En-tête de tableau perdu ; libellé sans séparateur ; échéance prise pour la date de facture |
| Reconstruction | Regroupement en paragraphes : plusieurs champs fusionnés sur une ligne, structure spatiale perdue | #12 : numéro, fournisseur et client absents |
| Extraction | Un en-tête de colonne (« Total HT ») traité comme un libellé de sous-total | #11 et #13 : sous-total jugé ambigu |
| Extraction | La lecture d'un montant franchissait un saut de colonne (« 2   50.00 EUR ») | #13 : faux « montant mal lu » |
| Extraction | Libellés exigeant « : » ou un saut de ligne ; synonymes et références voisines (commande, client, facture d'origine) non distingués | Champs absents ou confondus |
| Contrôles | Sous-total perdu → montants OCR « non recoupés » → tous retenus | #12 : aucun montant |
| Interface | Le frontend lisait des champs de provenance que l'API n'envoyait pas ; chaque consultation relançait l'OCR | Provenance fausse ; attente répétée |

Les contrôles existants n'étaient pas la cause première : ils s'abstenaient à juste titre sur une lecture déjà dégradée. Ils sont conservés.

## 2. Architecture et composants

Chaîne `P7.1`, activée par `DOCUMENT_ENGINE=p7` (défaut : voir §6).

```
PDF natif ──► PyMuPDF (mots + coordonnées) ─┐
image / scan ─► préparation ─► Tesseract ───┼─► représentation commune ─► champs par position
                                            │       (pages/lignes/mots)     + extracteur textuel existant
                 repli EasyOCR si la        │                               + garde-fous P1.5 + contrôles P7
                 lecture est insuffisante ──┘                             ─► lignes, preuves, motifs
```

| Composant | Rôle |
|---|---|
| `backend/app/services/document_representation.py` (nouveau) | Représentation commune PyMuPDF / Tesseract / EasyOCR : mots, boîtes, scores natifs, moteur, transformations. Préparation d'image : rotation, redressement, échelle, fonds sombres, filets |
| `backend/app/services/structured_extraction_service.py` (nouveau) | Libellés FR/EN, valeur à droite, sous ou à distance, références à ne pas confondre, avoirs, acomptes, frais, remises |
| `backend/app/services/document_analysis_service.py` (nouveau) | Orchestration, fusion des lectures (désaccord → abstention), contrôles, motifs, cache par empreinte du fichier |
| `backend/app/services/ocr_table_service.py` (nouveau) | Lignes sur images et scans, avec la logique géométrique A1 ; qualification « somme des lignes = sous-total » |
| `field_verification_service.py` | Paramètre optionnel `adjustment` : HT + frais − remise + TVA = TTC, exact ; comportement par défaut inchangé |
| `documents.py`, `ingestion_worker.py`, `config.py` | Drapeau `DOCUMENT_ENGINE` |
| Frontend (`TextPanel`, `FieldsPanel`, `LinesPanel`, `schemas.ts`) | Provenance par page corrigée, motifs en français, texte imprimé à l'appui de chaque valeur, alerte sur les lignes OCR |
| `scripts/p7/` (nouveau) | Critères, corpus, évaluation, sonde des moteurs, exécution en conteneur sans réseau |

Règles conservées : une valeur absente n'est jamais inventée ; deux lectures contradictoires donnent une abstention ; une somme calculée est marquée « calculée » et ne remplace pas une valeur imprimée ; les lignes OCR ne sont ni enregistrées ni utilisées par le rapprochement ; une nouvelle extraction n'écrase pas une correction humaine (409) ; RBAC, audit et séparation des rôles inchangés.

**Changement par rapport à P1.8 :** les images passent d'abord par Tesseract (au lieu d'EasyOCR). Tesseract n'est présent que dans l'image `p1-tesseract` ; sans lui, la chaîne revient à EasyOCR.

## 3. Matrice des cas couverts

| Cas | Développement (DEV) | Évaluation (EVAL) |
|---|---|---|
| Synthétique : documents / sources / gabarits | 73 / 21 / D1–D6 + avoir, lettre | 90 / 27 / E1–E6 + avoir, lettre |
| IEB (tiers) : documents | 122 | 59 |
| PDF natifs | 21 + 78 | 27 + 35 |
| PNG / JPG | 38 + 44 | 48 + 24 |
| PDF scannés (synthétique) | 14 | 15 |
| Multipage | 4 synthétiques + 7 IEB | 6 synthétiques + 3 IEB |
| Incohérents / incomplets (synthétique) | 9 / 8 | 9 / 4 |
| Langues | FR, EN (IEB : EN seul) | idem |
| Devises | MAD, EUR, USD, GBP ; IEB : ZAR, NAD, ZMW | idem |
| Dégradations | rotation, 90°, bruit, flou/contraste, perspective, basse résolution | idem |
| Photos, manuscrit (IEB) | 30 photos, 3 manuscrits | 15 photos, 5 manuscrits |

Les deux partitions synthétiques ont des fournisseurs, clients, articles et gabarits disjoints ; les variantes PDF, PNG et dégradées d'un document restent dans la même partition. IEB reprend le découpage P1.12 par SHA-256. TEST et QUAL scellés : non ouverts.

Tableaux : avec et sans bordures, cellules multilignes et multipage à en-tête répété sont présents dans les gabarits synthétiques (résultats par gabarit au §4).

**Non couverts :** exonérations de TVA, tableaux multipages sans en-tête répété, factures réelles de l'auteur, documents réels en français.

**Choix du moteur, mesuré sur 38 images DEV :**

| | Chiffres retrouvés | Mots retrouvés | Précision des mots | Latence médiane |
|---|---|---|---|---|
| Tesseract (psm 4, filets retirés) | 0,889 | 0,913 | 0,961 | 2,2 s |
| EasyOCR | 0,776 | 0,862 | 0,950 | 57 s (≈ 22 s machine au repos) |

EasyOCR reste en repli : sur les 52 images synthétiques DEV, il a été déclenché 21 fois, a ajouté 2 champs exacts et a transformé 4 valeurs fausses en abstention. Le repli est supprimé pour les avoirs, où il ne peut rien changer.

## 4. Résultats avant / après

« Avant » est une copie figée du code antérieur ; « après » est la chaîne `P7.1`. Mêmes documents, une seule mesure par système, code gelé et vérifié avant et après. Aucun résultat EVAL individuel n'a été consulté.

Définitions : *champs attendus* = champs présents dans le document ; *rappel* = exacts / attendus ; *précision* = exacts / affirmés ; *abstention* = non affirmés / attendus.

| Catégorie (documents, champs attendus) | Rappel avant → après | Précision | Valeurs fausses | Abstention | Documents entièrement corrects |
|---|---|---|---|---|---|
| Synthétique, PDF natif (27, 195) | 0,523 → **0,928** | 0,911 → 0,968 | 10 → 6 | 43 % → 4 % | 0 → 13 |
| Synthétique, image et scan (63, 451) | 0,269 → **0,871** | 0,786 → 0,978 | 33 → 9 | 66 % → 11 % | 1 → 26 |
| IEB, PDF natif (35, 238) | 0,630 → **0,693** | 1,000 → 1,000 | 0 → 0 | 37 % → 31 % | 4 → 6 |
| IEB, image et scan réels (24, 168) | 0,030 → **0,339** | 1,000 → 0,950 | **0 → 3** | 97 % → 64 % | 0 → 0 |

| Champ (149 documents) | Exacts avant → après | Faux | Abstentions |
|---|---|---|---|
| Numéro de facture | 33 → 109 | 0 → **1** | 103 → 26 |
| Date | 51 → 98 | 0 → 0 | 90 → 43 |
| Fournisseur | 52 → 95 | 42 → 13 | 54 → 41 |
| Client (synthétique) | 2 → 75 | 1 → 4 | 80 → 4 |
| Sous-total HT | 48 → 107 | 0 → 0 | 86 → 27 |
| TVA | 48 → 102 | 0 → 0 | 86 → 32 |
| Total TTC | 49 → 107 | 0 → 0 | 85 → 27 |
| Devise | 95 → 103 | 0 → 0 | 46 → 38 |

| Qualité (rappel avant → après) | |
|---|---|
| Synthétique : net, flou/contraste, bruit | 0,40 → 0,89 ; 0,31 → 0,97 ; 0,19 → 0,81 |
| Synthétique : perspective, rotation, 90°, basse résolution, scan | 0,21 → 0,83 ; 0,19 → 0,87 ; 0,00 → 0,76 ; 0,24 → 0,84 ; 0,40 → 0,94 |
| IEB : photo, scan, manuscrit, multipage | 0,04 → 0,41 ; 0,04 → 0,29 ; 0,00 → 0,17 ; 0,62 → 0,76 |

Texte OCR (63 images synthétiques avec vérité) : CER 0,307 → 0,095 ; WER 0,383 → 0,109.

**Par format**

| Format | Documents / champs attendus | Rappel avant → après | Précision | Faux | Entièrement corrects | Latence médiane / P95 (s) |
|---|---|---|---|---|---|---|
| IEB, JPG | 20 / 140 | 0,03 → **0,35** | 1,00 → 0,96 | 0 → 2 | 0 → 0 | 51,6 / 146,9 → 31,3 / 45,9 |
| IEB, PDF natif | 35 / 238 | 0,63 → **0,69** | 1,00 → 1,00 | 0 → 0 | 4 → 6 | 0,4 / 0,8 → 0,4 / 1,0 |
| IEB, PNG | 4 / 28 | 0,04 → **0,29** | 1,00 → 0,89 | 0 → 1 | 0 → 0 | 36,7 / 53,3 → 41,0 / 44,4 |
| Synthétique, JPG | 24 / 171 | 0,19 → **0,85** | 0,70 → 0,97 | 14 → 4 | 1 → 9 | 37,5 / 67,8 → 10,8 / 37,7 |
| Synthétique, PDF natif | 27 / 195 | 0,52 → **0,93** | 0,91 → 0,97 | 10 → 6 | 0 → 13 | 1,0 / 2,2 → 1,3 / 1,8 |
| Synthétique, PDF scanné | 15 / 109 | 0,40 → **0,94** | 0,94 → 0,98 | 3 → 2 | 0 → 9 | 2,1 / 11,0 → 3,0 / 33,0 |
| Synthétique, PNG | 24 / 171 | 0,26 → **0,85** | 0,73 → 0,98 | 16 → 3 | 0 → 8 | 37,6 / 76,9 → 1,9 / 32,7 |

**Par langue**

| Langue | Documents / champs attendus | Rappel avant → après | Précision | Faux | Entièrement corrects | Lignes : précision / rappel (attendues) |
|---|---|---|---|---|---|---|
| IEB, EN | 59 / 406 | 0,38 → **0,55** | 1,00 → 0,99 | 0 → 3 | 4 → 6 | 0,58 / 0,80 (402) |
| Synthétique, EN | 28 / 220 | 0,29 → **0,82** | 0,83 → 0,98 | 13 → 4 | 0 → 2 | 1,00 / 1,00 (98) |
| Synthétique, FR | 62 / 426 | 0,37 → **0,92** | 0,84 → 0,97 | 30 → 11 | 1 → 37 | 0,73 / 0,90 (208) |

**Par gabarit (synthétique) ou catégorie (IEB)**

| Gabarit | Documents / champs attendus | Rappel avant → après | Précision | Faux | Entièrement corrects | Lignes : précision / rappel (attendues) |
|---|---|---|---|---|---|---|
| IEB : clean | 8 / 56 | 0,71 → **0,80** | 1,00 → 1,00 | 0 → 0 | 2 → 3 | 0,34 / 1,00 (19) |
| IEB : credit | 1 / 7 | 0,14 → **0,29** | 1,00 → 1,00 | 0 → 0 | 0 → 0 | 0,00 / 0,00 (2) |
| IEB : currency | 6 / 42 | 0,81 → **0,81** | 1,00 → 1,00 | 0 → 0 | 0 → 0 | 0,45 / 1,00 (24) |
| IEB : freight | 5 / 35 | 0,51 → **0,60** | 1,00 → 1,00 | 0 → 0 | 0 → 1 | 0,33 / 0,09 (22) |
| IEB : handwritten | 5 / 35 | 0,00 → **0,17** | — → 1,00 | 0 → 0 | 0 → 0 | 0,08 / 0,21 (14) |
| IEB : hard | 8 / 49 | 0,63 → **0,69** | 1,00 → 1,00 | 0 → 0 | 2 → 2 | 0,47 / 1,00 (28) |
| IEB : multipage | 3 / 21 | 0,62 → **0,76** | 1,00 → 1,00 | 0 → 0 | 0 → 0 | 0,85 / 1,00 (205) |
| IEB : photo | 15 / 105 | 0,04 → **0,41** | 1,00 → 0,96 | 0 → 2 | 0 → 0 | 0,48 / 0,47 (60) |
| IEB : scan | 4 / 28 | 0,04 → **0,29** | 1,00 → 0,89 | 0 → 1 | 0 → 0 | 0,23 / 0,25 (16) |
| IEB : tax | 4 / 28 | 0,46 → **0,46** | 1,00 → 1,00 | 0 → 0 | 0 → 0 | 0,45 / 0,75 (12) |
| Avoir | 7 / 35 | 0,57 → **0,80** | 0,80 → 1,00 | 5 → 0 | 0 → 0 | — |
| E1 : FR, MAD, sans bordures | 14 / 112 | 0,18 → **0,92** | 0,67 → 0,98 | 10 → 2 | 0 → 9 | 0,52 / 0,93 (42) |
| E2 : EN, EUR, avec bordures | 14 / 108 | 0,22 → **0,79** | 0,67 → 1,00 | 12 → 0 | 0 → 0 | 1,00 / 1,00 (56) |
| E3 : FR, EUR, sans bordures | 14 / 112 | 0,48 → **0,92** | 1,00 → 0,99 | 0 → 1 | 0 → 9 | 1,00 / 1,00 (42) |
| E4 : FR, MAD, avec bordures | 14 / 112 | 0,43 → **1,00** | 0,86 → 1,00 | 8 → 0 | 0 → 14 | 0,71 / 0,93 (70) |
| E5 : EN, USD, sans bordures | 14 / 112 | 0,36 → **0,86** | 0,98 → 0,96 | 1 → 4 | 0 → 2 | 1,00 / 1,00 (42) |
| E6 : FR, EUR, multiligne et multipage | 6 / 48 | 0,35 → **0,98** | 0,94 → 0,98 | 1 → 1 | 0 → 5 | 0,88 / 0,78 (54) |
| Lettre (non-facture) | 7 / 7 | 0,00 → **0,00** | 0,00 → 0,00 | 6 → 7 | 1 → 0 | — |

Les lignes « avant » sur image n'existent pas ; les lignes « après » sont données pour le nouveau moteur seul. Les effectifs par gabarit sont petits (1 à 15 documents) : ils situent les échecs, ils ne mesurent pas un gabarit.

**Lignes**

| Catégorie | Attendues | Précision / rappel / F1 avant | Après | Qualifiées exactes |
|---|---|---|---|---|
| Synthétique natif | 99 | 0,81 / 1,00 / 0,90 | identique | — (module inchangé) |
| IEB natif | 312 | 0,65 / 0,92 / 0,76 | identique | — (module inchangé) |
| Synthétique image et scan | 207 | non disponible | 0,81 / 0,90 / 0,85 | 87 / 87 |
| IEB image et scan | 90 | non disponible | **0,31 / 0,39 / 0,35** | 0 / 0 |

**Latence et mémoire** (PC sur batterie, autres conteneurs actifs : valeurs indicatives, comparables entre elles seulement)

| | Avant | Après |
|---|---|---|
| Image synthétique, médiane / P95 | 32,6 s / 68,9 s | 3,0 s / 34,0 s |
| Image IEB, médiane / P95 | 49,8 s / 133,9 s | 31,5 s / 44,4 s |
| PDF natif, médiane | 0,4 à 1,0 s | 0,4 à 1,3 s |
| Mémoire maximale | 6,9 Go | 5,6 Go |

**Critères fixés avant tout développement** (`scripts/p7/criteres.json`)

| Critère | Résultat |
|---|---|
| B1 : 0 valeur critique fausse (synthétique) | Atteint (0) |
| B2 : faux critiques IEB ≤ avant | Atteint (0 ≤ 0) |
| B3 : aucune régression sur PDF natif | Atteint (0 champ juste perdu sur 455 champs notés) |
| B4 : mémoire ≤ 6 Go | Atteint (5,6 Go) |
| B5 : ≥ 95 % des documents traités | Atteint (149 / 149) |
| P1 : rappel image ≥ avant + 0,15 | Atteint (+0,60) |
| P2 : faux ≤ 1 % (synthétique) ; ≤ avant + 0,5 point (IEB) | **Échec** : 2,5 % ; 1,3 % contre 0 % |
| P3 : latence image médiane ≤ avant, P95 ≤ 120 s | Atteint |

Seuils historiques P1.3 pour les images (rappel ≥ 0,80, couverture ≥ 0,80, précision ≥ 0,98, F1 lignes ≥ 0,80, 0 faux financier) :

- **Synthétique :** 0,87 ; 0,89 ; **0,978 (manqué de peu)** ; 0,85 ; 0.
- **IEB réel :** **0,34 ; 0,36 ; 0,95 ; 0,35** ; 0.

Sur les #11, #12 et #13 (régression seulement) : tous les champs sont exacts, l'incohérence du #13 est signalée, le #12 est lu en 1,3 s sans repli.

## 5. Tests et preuves d'exécution

| Exécution | Résultat |
|---|---|
| Suite backend complète (hôte, SQLite en mémoire) | **1060 passés, 14 ignorés, 3 échecs** |
| Les 3 échecs (`test_settings.py`) | DLL `psycopg` bloqué par le contrôle d'application Windows ; mêmes 3 échecs sur l'ancien code |
| Tests P7 et moteur OCR dans l'image avec Tesseract | 43 / 43 |
| Frontend : types, lint, tests, build | OK, 0 avertissement, 36 / 36, OK |
| Évaluation | 149 / 149 documents par système, sans erreur |
| Recette P6 sur pile Docker isolée avec `DOCUMENT_ENGINE=p7` | **15 / 15 étapes** |
| Vérifications P7 sur la même pile | #11, #12, #13 exacts ; incohérence du #13 signalée ; provenance par page et aperçu des lignes corrects ; consultation de `/fields` < 0,1 s (cache) ; ré-analyse d'une facture corrigée refusée (409), correction conservée |
| Contrôle visuel (Edge) | Onglets champs, texte et lignes |

**Retouches après l'évaluation (affichage seul).** Le contrôle visuel a révélé quatre défauts, corrigés : un libellé interne (« Invoice No: ») présenté comme preuve imprimée ; un « : » parasite dans le texte cité ; l'état des lignes et le motif du choix du moteur affichés en codes anglais. Les 52 documents synthétiques DEV (images et scans) rejoués donnent des valeurs et des lignes identiques ; EVAL n'a pas été relancé. Après retouches : 333 tests ciblés passés, 7 ignorés ; frontend au vert.

La roadmap cite 1189 tests (P6). Ici, l'ancien code en collecte 1047 et le nouveau 1077 (+30 P7) : l'écart précède P7 et n'a pas été analysé.

Preuves, hors dépôt, dans `%LOCALAPPDATA%\VeriFlowX-P7\` : `resultats\eval-v1.jsonl`, `eval-v2.jsonl`, `eval-resume.json`, `gel-avant-developpement.sha256`, `gel-avant-eval.sha256`, `avant\` (ancien code).

```bash
python scripts/p7/corpus.py                      # corpus synthétique (refuse d'écraser un corpus figé)
bash scripts/p7/conteneur.sh -m scripts.p7.evaluer run v2 DEV /resultats/dev.jsonl
python -m scripts.p7.evaluer resume <fichiers.jsonl>
```

## 6. Verdicts par capacité

| Capacité | Verdict | Raison |
|---|---|---|
| Champs sur PDF natifs | **GO avec réserves** | Aucune régression, rappel en hausse ; fournisseur encore faux sur des documents non-factures |
| Champs sur images et scans nets ou dégradés (synthétique) | **GO avec réserves** | Fort progrès ; P2 non atteint ; précision 0,978 < 0,98 ; corpus non indépendant |
| Champs sur photos et scans réels | **GO avec réserves, aide à la saisie seulement** | Seuils historiques loin d'être atteints ; 3 valeurs fausses dont 1 numéro : relecture de chaque champ obligatoire |
| Lignes OCR, aperçu en lecture seule | **GO avec réserves** sur documents nets ; inutilisable sur photos réelles | 87 / 87 qualifiées exactes ; sur IEB, 31 % des lignes proposées sont justes et aucune n'est qualifiée |
| Lignes des PDF natifs | Inchangé | Module A1 non modifié |
| Lignes OCR dans le Smart Matching | **Non activé** | Hors qualification |
| Politique OCR (Tesseract puis repli EasyOCR) | **GO avec réserves** | Plus rapide et plus exacte ; le repli reste coûteux |
| Représentation commune, provenance par page, cache, interface | **GO** | Tests |
| Protection des corrections humaines, RBAC, audit | **GO** | Inchangés ; ré-analyse sur correction refusée (409) |

**Activation.** Le moteur reste désactivé. Pour l'essayer : variable d'environnement `DOCUMENT_ENGINE=p7`. Sous Docker, il faut en plus l'ajouter à `compose.v3.yaml` (non transmise aujourd'hui) et reconstruire l'image **sous un nouveau nom**, car la vitrine utilise `veriflowx-demo:p1-tesseract`.

## 7. Limites et tâches restantes

**Limites**

- Les documents synthétiques DEV et EVAL ont le même auteur : les scores synthétiques sont optimistes. IEB est tiers, mais en anglais et majoritairement dans des devises non prises en charge (abstention voulue).
- Aucune facture réelle de l'auteur, aucun document réel en français.
- Sur un document qui n'est pas une facture (lettre), un fournisseur peut être affirmé (7 des 15 faux synthétiques). Sans ces cas, le taux reste d'environ 1,4 %, au-dessus du seuil.
- Un numéro de facture faux a passé les garde-fous sur une photo réelle : la confiance du moteur OCR ne suffit pas.
- Montants négatifs : non pris en charge, donc retenus avec leur motif. Un avoir à montants positifs les affiche ; son numéro est souvent retenu ; son approbation comme facture est bloquée.
- **Aucune correction de perspective** dans le moteur (rotation et redressement seulement). La correction OpenCV confirmée par l'utilisateur (P2) reste le parcours de capture.
- Cellules de ligne : chacune garde son texte et sa boîte dans la réponse de l'API ; la mise en évidence des cellules n'existe que pour les PDF natifs. Les lignes OCR n'ont pas de contrat de saisie pour la revue : elles sont seulement consultables.
- Le repli EasyOCR prend des dizaines de secondes par page et jusqu'à 5,6 Go de mémoire.
- Sans Tesseract (hors image `p1-tesseract`), la chaîne revient à EasyOCR, avec de moins bons résultats.
- Les routes `/extract` et `/ocr`, non modifiées, relancent EasyOCR à chaque appel sans cache (plus de 5 minutes constatées sur une image). L'interface ne les utilise pas. L'onglet Lignes recalcule encore les lignes à la demande en configuration par défaut.
- CI non exécutée.
- Défaut antérieur à P7, non corrigé : le journal d'accès de l'API émet des « Logging error » (aussi présents sur la vitrine, ancien code).
- **EVAL est désormais consommé :** tout nouveau réglage devra être évalué sur de nouveaux documents.

**Tâches réellement nécessaires**

1. Décider de l'activation.
2. Si activation : transmettre `DOCUMENT_ENGINE` dans `compose.v3.yaml` et construire une image sous un nouveau nom (le parcours est déjà vérifié avec le code monté).
3. Pour un GO sans réserve : réunir des factures réelles (français, MAD) comme nouvel ensemble d'évaluation, puis traiter les non-factures et la lecture des photos.

## 8. Complément P7.B.19–B.32 — persistance, preuves, interface (2026-12-26)

Vérifié sur deux piles Docker isolées ; vitrine (18084) non modifiée ; moteur toujours désactivé par défaut. La campagne sur de nouvelles factures réelles n'a pas eu lieu (aucune facture fournie) : elle reste à regrouper avec toute requalification de l'extraction.

**Qualification d'ensemble**

| Exécution | Résultat |
|---|---|
| Suite backend complète | **1082 passés, 14 ignorés, 0 échec** |
| P7 et moteur OCR dans l'image Tesseract | 62 / 62 |
| Frontend : types, lint, tests unitaires | OK, OK, 36 / 36 |
| Playwright P7 (moteur `p7`, port 18091) | **8 / 8** |
| Playwright P4 et P5 (moteur par défaut, pile vierge jetable) | **28 / 28** |
| Migration `d1e4b7a9c3f2` sur PostgreSQL | 12 extractions antérieures inchangées (empreinte identique) ; retour arrière non testé |
| Valeurs extraites après ces changements | identiques sur les 52 documents synthétiques DEV ; EVAL non relancé |

Trois assertions des parcours P4 ont été adaptées : libellé français du code de rapprochement, désignation d'un texte natif, sélecteur « Documents » rendu exact.

**Matrice de traçabilité** (captures : `docs/v3/captures-p7/`, documents fictifs ; « PW » = `frontend/app/e2e/p7.spec.ts`, « TB » = `tests/test_p7_provenance.py`)

| Tâche | État initial → cause | Modification | Tests et preuves | Verdict et réserve |
|---|---|---|---|---|
| B.19 Texte brut | Texte déjà persisté, mais normalisé par la chaîne P7 et relu en relançant l'extraction | Texte brut conservé à part ; lecture seule depuis la base | TB persistance ; PW 1 ; capture 01 | **GO**. La chaîne historique n'a qu'une variante |
| B.20 Preuves visuelles | Libellé et texte cités, sans zone enregistrée | Zones libellé/valeur en proportions de la page ; valeurs extraites, calculées et corrigées distinguées | TB ; PW 4, 5 ; captures 03, 06, 07 | **GO avec réserves** : aucune zone avec le moteur par défaut, ni pour la devise |
| B.21 Surlignage | Inexistant pour les champs ; rotation propre d'un PDF ignorée | Surlignage sur la bonne page ; géométrie (échelle, redressement, rotation) annulée | TB géométrie (8 cas + PDF pivoté) ; PW 4, 5 (écart < 1,2 %) ; captures 03–06 | **GO avec réserves** : non vérifié à l'écran sur photo ou PDF pivoté réels |
| B.22 Moteur alternatif | Aucun | Réextraction Tesseract/EasyOCR conservée à part ; facture, corrections, export et approbation inchangés | TB ; PW 6 ; capture 08 | **GO avec réserves** : synchrone (EasyOCR ≈ 1 min ou plus) ; un essai ne peut pas devenir la référence |
| B.23 Anomalies en français | Codes de champ et de rapprochement affichés bruts | Traduction à l'affichage ; codes conservés dans l'API et l'audit | Lint, build ; PW ; P4 « Smart Matching » | **GO avec réserves** : traduction par table, un code nouveau reste visible |
| B.24 Scores | Non affichés | Score natif par mot, page et champ ; « indisponible » sinon ; mention « non calibré » | TB ; PW 1 ; captures 01, 06 | **GO** |
| B.25 Visualiseur | Largeur fixe | « 100 % » = ajusté à la largeur ; rotation de page respectée | PW 4 (1600, 1024, 700 px), 5 ; P4 visionneuse ; capture 05 | **GO** |
| B.26 États des champs | Statuts techniques, certains non traduits | Sept états, motifs et preuves | TB vocabulaire ; PW 4, 6 | **GO avec réserves** : « calculé » ne concerne que la somme des lignes (aucun champ n'est calculé) ; « ambigu » et « invalide » testés hors navigateur |
| B.27 Onglet vide | **Cause :** l'onglet dépendait de `/fields`, qui relance l'extraction, donc non chargé pour un document OCR | Route de relecture `text-provenance` ; état affiché même sans facture | PW 1 (aucun appel d'extraction, rechargement) | **GO** |
| B.28 Métadonnées | Moteur par page seulement | Colonnes `run_kind` et `ocr_run` (exécution, empreinte, moteur, version, date, mots, coordonnées, prétraitements, scores, durées, statut, erreur) | TB ; migration PostgreSQL ; PW 1, 8 ; captures 01, 09 | **GO avec réserves** : mots et coordonnées avec `p7` ou réextraction seulement ; l'échec d'une analyse principale reste dans le suivi des travaux |
| B.29 États d'interface | Chargement et erreur partiels | Chargement, traitement, succès, vide, échec, non analysé | TB ; PW 3 ; capture 02 | **GO avec réserves** : « traitement », « échec » et « vide » simulés dans le navigateur |
| B.30 Durée réelle | Non mesurée (hors cache P7) | Horloge monotone ; chargement, prétraitement, OCR, extraction, validation ; attente en file | TB ; PW 1 ; capture 01 | **GO avec réserves** : attente en file sur horloge murale ; chaîne historique : durée totale seule |
| B.31 Copie et export | Aucun | Copie ; TXT UTF-8 brut ou normalisé ; droit `documents:read`, export audité | TB ; PW 2, 7 ; journal d'audit vérifié | **GO** |
| B.32 Playwright | Aucun parcours P7 | 8 scénarios et préparation `scripts/p7/prepare_e2e.py` | PW 8 / 8 | **GO avec réserves** : « isolation des utilisateurs » non applicable, l'application n'a pas de cloisonnement des documents par utilisateur (rôles seulement) |

**Clôture.** La gestion documentaire n'est **pas** déclarée clôturée : l'activation du moteur `p7` reste à décider, le critère P2 (taux de valeurs fausses) reste non atteint, les preuves surlignées dépendent de ce moteur, le contrat de saisie des lignes OCR (B2.2) n'est pas fait, et aucune facture réelle n'a été évaluée.

**Mise en service.** Ces écrans exigent la migration (`alembic upgrade head`) et une image reconstruite sous un nouveau nom ; le relais `frontend/serveur_local.py` a trois routes de plus.

## 9. Finalisation avant soutenance (2026-12-26)

Ce paragraphe remplace, pour leur état actuel, les limites des §6 à §8 sur la revue des lignes, la réextraction, `/extract` et le journal. Rien n'est commité ; aucun entraînement ; corpus scellés et EVAL non rouverts.

### 9.1 Tâches

| Tâche | État | Détail |
|---|---|---|
| T1 Revue des lignes (B2.2) | Terminé | Correction cellule par cellule avec motif, valeurs lues et zones conservées, contrôles recalculés, ajout ou exclusion de ligne, historique, droits `invoices:correct` / `lines:validate` (nouveau, validateur), séparation des tâches, verrou de version, intacte après réanalyse ; rapprochement bloqué tant que les lignes ne sont pas validées et cohérentes |
| T2 Qualification | Terminé | §9.2 et §9.3 |
| T3 Nouvelle campagne | Terminé | §9.4 |
| T4 Gestion documentaire | Terminé | Import multifournisseur (un lot par fournisseur, côté interface) ; progression d'ensemble ; `/extract` relit l'enregistré (`/ocr` reste l'OCR forcé explicite) ; « Logging error » corrigé ; réextraction asynchrone ; ligne de total prise pour un article corrigée |
| T5 Version de démonstration | Terminé | Image `veriflowx-demo:p7-20261226` construite sans réseau ; `compose.p7.yaml`, `scripts/p7_demo.ps1` ; port 18091 |
| T6 Bilan | Ce paragraphe | Scénario : `docs/v3/P7-demonstration.md` |

### 9.2 Comparaison V1/V2 (EVAL historique, 149 documents, inchangée)

Champs exacts 378 → 796 ; valeurs fausses 43 → 18 ; valeurs critiques fausses 0 → 0. Détail au §4.
**Non satisfaits :** P2 (faux ≤ 1 % : 2,5 % sur synthétique ; IEB 1,3 % contre 0 % avant) ; seuils historiques P1.3 sur photos et scans réels (rappel 0,34 ; précision 0,95 ; F1 lignes 0,35) ; précision synthétique 0,978 < 0,98. Aucun seuil n'a été modifié. Ces mesures datent de la version P7.1 : les lignes EVAL n'ont pas été remesurées après la correction des lignes de totaux.

### 9.3 Valeurs fausses sur DEV (195 documents, 7 fausses, 981 exactes)

| Cause | Cas | Recommandation |
|---|---|---|
| Lettre non-facture : raison sociale de l'en-tête affirmée comme fournisseur | 4 (même document, quatre formats) | Retenir le fournisseur quand ni numéro, ni date de facture, ni montant n'est lu ; à évaluer sur de nouveaux documents |
| Nom de fournisseur tronqué sur une page en perspective | 1 | Capture avec correction de perspective |
| Sous-total à deux devises ou taxes incluses (IEB natif, déjà faux en V1) | 2 | Affichés « non corroboré » ; relecture |

Aucun changement du moteur après la recette.

### 9.4 Nouvelle campagne (24 factures PDF fictives, gabarits inédits)

`scripts/p7/nouvelles_factures.py` et `campagne.py` ; aucun fichier joint, annotation, lien ni contenu actif (vérifié à la génération) ; DEV 8 et recette 16, fournisseurs, clients et gabarits disjoints ; code haché avant la recette ; une seule mesure, sur l'image de démonstration.

| | DEV (après correctif) | Recette |
|---|---|---|
| Importées | 8/8 | 16/16 |
| Champs exacts / abstentions / faux | 51 / 12 / **0** | 116 / 10 / **0** |
| Champs exacts avec zone surlignable | 43/51 | 99/116 |
| Lignes exactes | 20/20 | 66/66 |
| Revues de lignes validées | 6/8 | 15/16 |
| Incohérences signalées | 1/1 | 2/2 |
| Correction de champ, de ligne ; réanalyse refusée | oui | oui |

DEV a révélé que les libellés « Total HT » ou « TVA » placés sous la colonne Quantité devenaient des lignes (44 lues pour 20 attendues) ; corrigé avant la recette. **Limites :** même auteur que le moteur, mises en page simples, texte majoritairement natif, pas de photo : ce résultat ne remplace pas une évaluation sur factures réelles et ne modifie pas le verdict du §6.

### 9.5 Tests

| Exécution | Résultat |
|---|---|
| Suite backend | **1093 passés, 14 ignorés, 0 échec** |
| Frontend (types, lint, unitaires, build) | OK, 36/36 |
| Playwright P7, image de démo, moteur P7 | **10/10** ; captures `docs/v3/captures-p7/` |
| Playwright P4 + P5, image de démo, moteur historique | **28/28** |
| Copie de la base stable : migration, retour arrière, remise à niveau | six tables identiques, 16 fichiers présents |

**Assertions Playwright adaptées.** Code de rapprochement → libellé français : même anomalie visée. Texte natif : l'ancienne assertion garantissait aussi l'absence de pourcentage de confiance ; cette garantie, affaiblie, a été rétablie explicitement. Sélecteur « Documents » rendu exact : plus strict.
**Autre test modifié :** `test_matching_b2.py` documentait la limite des lignes de total corrigée ; la garantie (ligne parasite → aucun rapprochement confirmé) est conservée avec un libellé non reconnu, et un cas couvre le comportement corrigé.

**Autorisations documentaires.** Le seul périmètre métier existant est le rôle. Aucun cloisonnement par fournisseur ou par utilisateur n'existe et aucun n'a été ajouté.

**Incident.** La répétition du retour arrière a recréé les conteneurs API et interface de la démonstration stable (même image, mêmes volumes ; données identiques, base non migrée). Le script utilise désormais `start`, qui ne recrée rien.

### 9.6 Décision recommandée sur le moteur

Présenter P7 comme **profil expérimental** (18091) avec relecture humaine ; **ne pas** en faire le défaut général tant que P2 échoue et qu'aucune facture réelle n'a été évaluée. La démonstration stable reste en moteur historique.

