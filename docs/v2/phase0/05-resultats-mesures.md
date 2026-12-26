# VeriFlow X 2.0 — Phase 0 — Livrable 5 : résultats mesurés

Les chiffres ci-dessous sont tous issus d'exécutions réelles faites le 2026-12-10, sur le poste décrit au livrable 2. Ils suivent le protocole du livrable 4.

## Fichiers de preuve

Ils sont hors dépôt, dans `%LOCALAPPDATA%\VeriFlowX-Dev\v2-phase0\`.

| Fichier | Contenu |
|---|---|
| `resultats/pytest-complet.txt` | Sortie brute de pytest. |
| `resultats/benchmark-v1-20261210-142404.jsonl` | Une ligne de détail par document. |
| `resultats/benchmark-v1-20261210-142404.resume.json` | Agrégats. |
| `resultats/benchmark-console.log` | Journal d'exécution. |
| `corpus-manifeste.json` | SHA-256 `5cdf4bd72d355a32cadacc04196948570edbbd0bc0a840f4b347999957779111`. |
| `datasets/ieb-v1/verification-ieb.json` | 181 empreintes SHA-256 conformes, 0 non conforme. |
| `resultats/essai-fumee-concurrent-*` | Premier passage sur le corpus synthétique, pendant que pytest tournait. **Ses temps ne sont pas retenus.** |

## 1. Non-régression

```
python -B -m pytest -q -p no:cacheprovider   (commit bf3b95d, arbre de travail courant)
618 passed in 116.18s (0:01:56)   exit=0
```

## 2. Robustesse et ressources (191 documents, chaîne V1 inchangée)

| Mesure | Valeur |
|---|---|
| Documents traités | 191 / 191 |
| Échecs (exception) | **0** |
| Rejets de validation | **0** |
| Chargement EasyOCR | 4,5 s ; RSS de 121 Mo à 930 Mo |
| Durée totale du passage | 1 839 s, soit environ 31 min |
| RSS maximal du processus | **4 774 Mo** (photos) |

| Chemin | Docs | Médiane / doc | p95 | Max | RSS max |
|---|---:|---:|---:|---:|---:|
| Texte natif PDF (PyMuPDF) | 119 | **0,014 s** | 0,058 s | 0,232 s | 578 Mo |
| OCR EasyOCR, toutes images | 72 | **24,7 s** | 45,3 s | 49,2 s | 4 774 Mo |
| dont photos JPEG IEB | 45 | 24,4 s | 38,8 s | 49,2 s | 4 774 Mo |
| dont scans PNG IEB | 15 | 36,4 s | 48,6 s | 48,6 s | 3 946 Mo |
| dont manuscrits IEB | 8 | 16,5 s | 18,3 s | 18,3 s | 4 347 Mo |
| dont rendus synthétiques 150 / 300 dpi | 4 | environ 9 s / environ 17 s | | | 4 171 Mo |

**À retenir.** L'OCR coûte environ 1 700 fois plus de temps que le texte natif. Sur ce poste, un lot de 1 000 images prendrait environ 7 h en séquentiel.

## 3. Exactitude des champs

Issues possibles : **correct**, **faux** (valeur affirmée erronée) ou **abstention** (`None`).

| Sous-corpus | Champs évalués | Correct | Abstention | **Faux** | Précision quand V1 répond | Docs entièrement justes |
|---|---:|---:|---:|---:|---:|---:|
| Synthétique VeriFlow (FR, EUR) | 56 | **85,7 %** | 14,3 % | **0 %** | 100 % | 4 / 8 |
| ↳ PDF natifs | 28 | 100 % | 0 % | 0 % | 100 % | 4 / 4 |
| ↳ rendus PNG (OCR) | 28 | 71,4 % | 28,6 % | 0 % | 100 % | 0 / 4 (n° et fournisseur perdus, cf. OCR-01) |
| IEB v1 (anglophone, multi-devises) | 1 253 | **4,9 %** | 93,7 % | **1,4 %** (18) | 77,2 % | 0 / 181 |
| ↳ PDF natifs IEB (113 docs) | 777 | 7,7 % | 91,0 % | 1,3 % (10) | 85,7 % | 0 / 113 |
| ↳ images IEB, OCR (68 docs) | 476 | 0,2 % | 98,1 % | 1,7 % (8) | **11,1 %** | 0 / 68 |

Détail par champ sur l'IEB (correct / faux / abstention) :

| Champ | Correct | Faux | Abstention |
|---|---:|---:|---:|
| Fournisseur | 0 | 0 | 181 |
| N° de facture | 44 | 0 | 133 |
| Date | 8 | **8** | 163 |
| Devise | 6 | **4** | 169 |
| HT | 0 | 0 | 179 |
| Taxe | 0 | 0 | 179 |
| TTC | 3 | **6** | 170 |

Le taux d'abstention très élevé sur l'IEB est **attendu**. Les règles V1 sont écrites pour des libellés français (« Total HT », « TVA », « Fournisseur : ») et pour l'EUR et le MAD seulement. L'IEB mesure ici surtout un **écart de domaine**, pas la qualité de V1 sur son périmètre.

La revue (`requires_review`) a été demandée sur **100 % des documents IEB** et sur 60 % des synthétiques.

### Les 18 erreurs affirmées : trois mécanismes

| # | Mécanisme | Cas | Exemple (attendu → obtenu) |
|---|---|---:|---|
| E1 | **Date US MM/JJ/AAAA lue comme JJ/MM/AAAA**, sans signalement d'ambiguïté | 7 (`clean-us-*`) | 2024-03-12 → 2024-12-03 |
| E1b | Mauvaise date choisie sur une photo déformée | 1 | 2025-08-02 → 2025-08-16 |
| E2 | **Symbole monétaire lu par l'OCR comme un chiffre de tête** : le montant est multiplié par environ 10 à 50 | 6 (photos, scan) | 15 104,64 → **515 104,64** |
| E3 | **Devise déduite d'une seule mention EUR** alors que le document est en ZAR/NAD/USD, devises non reconnues | 4 | ZAR → EUR |

Aucune de ces erreurs n'est apparue sur le corpus synthétique français.

E2 est la plus dangereuse : un TTC faux d'un ordre de grandeur. Le contrôle HT + TVA = TTC ne pouvait pas l'attraper, puisque HT et TVA étaient en abstention.

## 4. Lignes d'articles (A1, PDF natif uniquement)

Critère : appariement par montant au centime. Ce critère est lâche ; il ne contrôle ni la description ni la quantité.

| Sous-corpus | Attendues | Obtenues | Appariées | Précision | Rappel | F1 |
|---|---:|---:|---:|---:|---:|---:|
| Synthétique, PDF natifs | 8 | 8 | 8 | 1,000 | 1,000 | 1,000 |
| IEB, PDF natifs | 978 | 1 334 | 868 | 0,651 | 0,888 | 0,751 |
| ↳ multipage | 631 | 729 | 631 | 0,866 | 1,000 | 0,928 |
| ↳ clean | 96 | 224 | 96 | 0,429 | 1,000 | 0,600 |
| ↳ freight | 70 | 24 | 8 | 0,333 | 0,114 | 0,170 |
| ↳ credit | 19 | 63 | 4 | 0,063 | 0,211 | 0,098 |
| Tous documents image (OCR) | 271 | 0 | 0 | — | 0 | 0 |

Statuts A1 sur les 191 documents :

- 97 `abstained` : les 72 documents OCR (`no_native_text`) et 25 PDF ;
- 89 `partial` ;
- 5 `complete`, dont 4 synthétiques.

Le surplus de lignes obtenues sur l'IEB (1 334 contre 978) n'a **pas** été analysé ligne par ligne en Phase 0 : il peut s'agir de lignes de report, de taxe ou de libellés découpés. Sur les avoirs, le rappel faible vient très probablement du signe : la comparaison inclut le signe, et c'est **non vérifié**.

## 5. Ce qui n'a pas été mesuré

| Point | Raison |
|---|---|
| PaddleOCR-VL-1.6 | Aucune installation ni aucun poids autorisés en Phase 0. |
| CORD-v2, DocILE, images Kaggle / Voxel51 | Au-dessus du plafond de 50 Mo, ou jeton requis. |
| Débit en parallèle et comportement sous charge API | Hors périmètre. Mesure séquentielle seulement. |
| Évaluateur officiel IEB | Code tiers non audité, non exécuté. Nos chiffres ne sont pas comparables au 96,1 % publié par l'éditeur. |
| D1 sur PostgreSQL | Hors mesures de la Phase 0 : le cluster 45434 n'a pas été touché pendant la Phase 0. Mise à jour du 2026-12-11 : démonstration fonctionnelle sur PostgreSQL réalisée par l'utilisateur dans le navigateur (information de l'utilisateur, mise à jour du 2026-12-11). Il s'agit d'une démonstration, pas d'une campagne de tests : aucun test de production, de charge ou de sécurité n'a été réalisé, et aucun journal de cette démonstration n'a été versé aux preuves de la Phase 0. |

Attribution : Invoice Extraction Benchmark v1, © 2026 InvoiceParser Pro, CC-BY-4.0. Utilisé tel quel, non modifié, pour l'évaluation seulement.
