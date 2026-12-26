# VeriFlow X 2.0 — Phase 0 — Livrable 4 : protocole de benchmark reproductible

## 1. Emplacements

| Élément | Emplacement | Versionné Git |
|---|---|---|
| Scripts | `scripts/v2_phase0/` (`telecharger_ieb.py`, `construire_corpus.py`, `benchmark_v1.py`) | oui (pas encore commités) |
| Rapports | `docs/v2/phase0/` | oui (pas encore commités) |
| Données, manifeste, résultats | `%LOCALAPPDATA%\VeriFlowX-Dev\v2-phase0\` (`datasets/`, `corpus-synthetique/`, `corpus-manifeste.json`, `resultats/`) | **non**, pour garder le dépôt léger |

`uploads/` (les 7 documents historiques) n'est jamais lu. Aucune base de données, aucune API ni aucun réseau ne sont utilisés pendant la mesure.

## 2. Reconstruction du corpus

```powershell
$py = "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe"
$p0 = "$env:LOCALAPPDATA\VeriFlowX-Dev\v2-phase0"
# a) Jeu public IEB : révision figée, plafond 50 Mo, vérification SHA-256 contre manifest.json
& $py -I scripts\v2_phase0\telecharger_ieb.py "$p0\datasets\ieb-v1"
# b) Synthétiques VeriFlow et manifeste (le générateur P2 tourne dans un répertoire neutre : le .env n'est pas lu)
& $py -B scripts\v2_phase0\construire_corpus.py . $p0
```

Manifeste `corpus-manifeste.json`, version `v2-phase0-corpus-1`. Une entrée par document, avec ces champs :

- `doc_id`, `source`, `licence` ;
- `chemin`, `format`, `octets`, `sha256` ;
- `type_document`, `rendu`, `categorie` ;
- `annotation`, `split`, `expected`.

La composition est la suivante :

| Source | PDF | JPEG | PNG | Annotés | Split |
|---|---:|---:|---:|---:|---|
| synthétique VeriFlow (factures, BC, BL et rendus PNG à 150 et 300 dpi) | 6 | 0 | 4 | 8 factures | eval |
| IEB v1 (CC-BY-4.0) | 113 | 53 | 15 | 181 | eval (l'IEB ne publie qu'un split test) |

**Règle de split.** Tout le corpus de Phase 0 sert à l'évaluation. Aucun document d'évaluation ne doit servir à régler des seuils ou à entraîner un modèle. Si la Phase 1 a besoin de données de réglage, elles viendront d'un nouveau lot synthétique séparé, `split=dev`.

## 3. Mesure

```powershell
cd $p0   # répertoire neutre
& $py -B -W ignore <projet>\scripts\v2_phase0\benchmark_v1.py <projet> . [source]
```

Chaque document passe dans la chaîne V1 **inchangée**, en quatre étapes :

1. `validate_document_file` ;
2. `extract_hybrid_document` : PyMuPDF, puis EasyOCR CRAFT fr+en sur CPU si une page a peu de texte et contient des images ;
3. `extract_invoice_fields` ;
4. `extract_line_items` (A1).

Le modèle EasyOCR est chargé une fois avant la boucle. Son temps de chargement est mesuré à part.

Les métriques sont les suivantes :

| Métrique | Définition |
|---|---|
| Temps par document | `perf_counter` pour chaque étape. Le résumé donne la médiane, le p95 et le maximum. |
| Mémoire | RSS maximal du processus, échantillonné toutes les 10 ms (psutil). |
| Champs | Pour chaque champ évalué, l'issue est **correct**, **faux** ou **abstention** (valeur `None`). |
| Exactitude | correct / champs évalués. |
| Précision si réponse | correct / (correct + faux). |
| Lignes | Appariement glouton sur le montant de ligne au centime (`alt_amounts` acceptés). Le résumé donne la précision, le rappel et le F1 micro. Ce critère est volontairement lâche : il ne contrôle ni la description ni la quantité. |
| Statut A1 | `complete`, `partial` ou `abstained`, avec la raison d'abstention. |
| Échec / rejet | Une exception est comptée comme `echec` ; un `InvalidDocument` comme `rejet_validation`. |

Pour comparer une valeur extraite à la clé de réponse :

| Champ | Règle |
|---|---|
| Montants | `Decimal` au centime, **signe compris** (un avoir à −100 n'est pas égal à 100). |
| Dates | ISO strict. |
| N° de facture | Insensible à la casse et aux espaces. |
| Fournisseur | Minuscules, sans accents ni ponctuation, formes juridiques courantes retirées. |
| Devise | Code ISO exact. |

Correspondance des champs IEB vers V1 :

| IEB | V1 |
|---|---|
| `vendor_name` | `supplier` |
| `invoice_number` | `invoice_number` |
| `invoice_date` | `invoice_date` |
| `currency` | `currency` |
| `subtotal` | `subtotal_ht` |
| `tax` | `vat_amount` |
| `total` | `total_ttc` |

V1 n'a pas d'équivalent pour `due_date`, `document_type` et `should_flag` : ces champs ne sont pas notés.

**Limites assumées.**

- L'évaluateur officiel de l'IEB n'a pas été exécuté : c'est du code tiers téléchargé, non audité. Nos règles s'en approchent mais ne sont pas identiques. Les chiffres ne sont donc **pas comparables** aux 96,1 % publiés par IPP.
- V1 cible des factures françaises et marocaines (EUR et MAD, libellés FR). L'IEB est majoritairement anglophone et multi-devises. Le score mesure donc aussi l'écart de domaine.
- Les temps mesurés concernent ce seul poste (i7-1365U, CPU uniquement).

## 4. Non-régression

```powershell
& $py -B -m pytest -q -p no:cacheprovider
```

La sortie brute est conservée dans `resultats/pytest-complet.txt`, avec la date, la commande et le commit.
La référence avant Phase 1 est **618 passed**.
Toute tâche de Phase 1 doit :

1. garder ces 618 tests verts ;
2. relancer `benchmark_v1.py` ;
3. comparer le résumé obtenu au résumé de référence, sur le même corpus et le même manifeste (SHA-256).
