# VeriFlow X 2.0 — P1.5 — Livrable 1 : analyse des 18 erreurs de Phase 0

## Sources

| Élément | Emplacement |
|---|---|
| Détail de référence | `%LOCALAPPDATA%\VeriFlowX-Dev\v2-phase0\resultats\benchmark-v1-20261210-142404.jsonl` |
| Audit | `p15/audit/audit-18-erreurs.json` |
| Textes réextraits | `p15/audit/textes/` |

L'audit a été produit par `scripts/v2_phase0/audit_erreurs_p15.py`. Il réextrait chaque document avec la chaîne V1 **inchangée**, puis consigne l'extrait de texte qui porte la valeur fautive, les avertissements, `requires_review` et `amounts_consistent`.

Lors de cette réextraction, les 18 valeurs fausses ont été **reproduites à l'identique**.

## 1. Inventaire

Abréviations :

- **RR** : `requires_review` tel que produit par V1.
- **AC** : `amounts_consistent`.

### 1.1 Dates (8)

| # | Document | Chemin | Attendu | Obtenu V1 | Provenance (texte extrait) | RR | AC |
|---|---|---|---|---|---|---|---|
| 1 | `clean-us-clean-simple` | natif | 2024-03-12 | 2024-12-03 | `Date:  03/12/2024` | True | None |
| 2 | `clean-us-shipping-and-discount` | natif | 2024-03-05 | 2024-05-03 | `Date:  03/05/2024` | True | None |
| 3 | `clean-us-sh-abbrev` | natif | 2024-04-02 | 2024-02-04 | `Date:  04/02/2024` | True | None |
| 4 | `clean-us-trade-discount` | natif | 2024-04-08 | 2024-08-04 | `Date:  04/08/2024` | True | None |
| 5 | `clean-us-fuel-surcharge` | natif | 2024-04-10 | 2024-10-04 | `Date:  04/10/2024` | True | None |
| 6 | `clean-us-two-tax-lines` | natif | 2024-05-03 | 2024-03-05 | `Date:  05/03/2024` | True | None |
| 7 | `clean-us-overpaid-invoice` | natif | 2024-05-09 | 2024-09-05 | `Date:  05/09/2024` | True | None |
| 8 | `photo-perspective-moderate` | OCR | 2025-08-02 | 2025-08-16 | `Invoice Number: 02/08/2025 Date: 16/08/2025 Due Date: PO-41258` | True | None |

**Cas 1 à 7, même mécanisme.** Le libellé est un « Date: » nu, sur un document anglophone. Le jour et le mois sont tous deux ≤ 12, et le texte ne contient **aucune autre date** qui révélerait l'ordre. `_parse_date` lit toujours JJ/MM. V1 n'émet **aucun avertissement sur la date** : `requires_review` vaut True pour d'autres raisons (montants non détectés).

**Cas 8.** La lecture OCR en mode paragraphe place les valeurs **avant** leur libellé : « Invoice Number: 02/08/2025 » est en réalité la date de facture, et « Date: 16/08/2025 » la date d'échéance. C'est la même famille que la limite OCR-01 de `docs/backlog.md`.

### 1.2 Totaux TTC (6), tous issus de l'OCR

| # | Document | Attendu | Obtenu V1 | Provenance | HT / TVA lus par V1 |
|---|---|---|---|---|---|
| 9 | `photo-motion-blur-mild` | 17 943,95 | 217 943,95 | `TOTAL ⏎ 217,943.95` | non / non |
| 10 | `photo-low-res-mild` | 15 104,64 | 515 104,64 | `813,873.38 S1,231.26 ⏎ TOTAL ⏎ 515,104.64` | non / non |
| 11 | `photo-low-res-moderate` | 15 104,64 | 815 104,64 | `513,873,38 51,231.26 ⏎ TOTAL ⏎ 815,104.64` | non / non |
| 12 | `photo-low-res-severe` | 15 104,64 | 515 104,64 | `513,873.38 51,231.26 ⏎ … ⏎ TOTAL ⏎ 515,104.64` | non / non |
| 13 | `photo-combo-mild` | 15 104,64 | 515 104,64 | `513,873.38 51,231.26 ⏎ … ⏎ TOTAL ⏎ 515,104.64` | non / non |
| 14 | `scan-grayscale-scan-mild` | 17 943,95 | 417 943,95 | `{14,953.29 {2,990.66 ⏎ VAT 20% ⏎ TOTAL ⏎ 417,943.95` | non / non |

**Mécanisme.** Le symbole « $ » (ou « R ») qui précède le montant est lu comme un chiffre : 5, 8, 2 ou 4. Il est visible aussi sur le HT et la taxe du même document (« 513,873.38 », « 51,231.26 »).

Dans **les 6 cas**, le TTC est **isolé** : HT et TVA sont absents des champs V1. Le contrôle HT + TVA = TTC n'a donc pas pu s'exécuter (`amounts_consistent` = None).

Au benchmark de Phase 0, les TTC isolés se répartissent ainsi :

| Chemin | TTC isolés justes |
|---|---|
| Texte natif | 3 / 3 |
| OCR | 0 / 6 |

### 1.3 Devises (4)

| # | Document | Chemin | Attendu | Obtenu V1 | Provenance | Autres devises présentes dans le texte |
|---|---|---|---|---|---|---|
| 15 | `currency-dual-eur-nad-2` | natif | NAD | EUR | `Currency: EUR` ; `Subtotal € 162.48` | NAD, `$` |
| 16 | `currency-multi-line-zar` | natif | ZAR | EUR | `Origin handling  EUR  341,75` (une ligne d'article) | ZAR, USD |
| 17 | `currency-multi-line-nad` | natif | NAD | EUR | `Origin handling  EUR  371.04` (une ligne d'article) | NAD, USD, `$` |
| 18 | `photo-orientation-moderate` | OCR | USD | EUR | photo tournée : `88*828'€$` (glyphes « € » parasites) | `$` |

**Mécanisme.** L'expression régulière V1 ne connaît que EUR et MAD. Les autres codes sont invisibles pour elle. Une seule mention EUR suffit donc à produire `EUR`, faute de candidat concurrent. `_unique` ne voit aucune contradiction.

## 2. Alerte générale existante

- **Les 18 documents avaient `requires_review = True`.** Mais aucun avertissement ne visait le champ fautif lui-même. Les avertissements portaient sur d'autres champs (« Champs non détectés ou non fiables : invoice_number, supplier, … »). La valeur fausse était donc **présentée comme une valeur lue**, et c'est elle qui aurait été enregistrée dans `invoices` par `analyze-and-save`.
- **Aucune de ces factures n'aurait pu être approuvée automatiquement**, et aucune approbation automatique n'existe. `decide_invoice` exige une décision humaine explicite. Il refuse l'approbation si `requires_review` vaut True, si `amounts_consistent` n'est pas True, ou s'il reste des avertissements non résolus.

Le risque mesuré n'est donc **pas** une approbation erronée. C'est une valeur fausse affirmée, affichée et persistée. Elle pouvait :

- induire en erreur le réviseur humain ;
- se propager si le réviseur la confirmait sans la vérifier ;
- fausser des statistiques.

`matching_source_service` (C1) n'utilise pas `extract_invoice_fields`. Le Smart Matching n'a jamais consommé ces valeurs.

## 3. Règles retenues

Chaque règle est rattachée aux cas qui la justifient.

| Règle | Cas | Décision |
|---|---|---|
| D1 — date JJ/MM ou MM/JJ ambiguë sans indice fiable | 1–7 | Retenir. Les indices fiables sont : un libellé ou un marqueur français dans le document, ou une autre date du document qui prouve l'ordre JJ/MM. Une preuve MM/JJ contredit la lecture JJ/MM, et la date est alors retenue. |
| D2 — date lue par OCR alors que le texte contient plusieurs dates | 8 | Retenir. Le mode paragraphe ne garantit pas l'association libellé–valeur. |
| C1 — devise affirmée alors qu'une autre devise est présente | 15–18 | Retenir. Une devise non prise en charge est seulement signalée dans le bloc de vérification, jamais affirmée. |
| M1 — montant lu par OCR non corroboré par HT + TVA = TTC | 9–14 | Retenir le montant. Aucune « réparation » du chiffre de tête : ce serait une supposition. |
| M2 — montant natif non corroboré | 3 TTC natifs isolés justes | Conserver, avec le statut `unverified`. L'approbation l'exige déjà corroboré (`amounts_consistent` True). |

Règles envisagées mais **non retenues**, faute de cas mesuré :

- seuil de vraisemblance d'un montant (ordre de grandeur) ;
- détection du « chiffre de tête » par motif ;
- liste de devises par pays du fournisseur.
