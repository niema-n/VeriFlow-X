# VeriFlow X 2.0 — P1.5 — Livrables 4 à 6 : benchmark comparatif, régressions, verdict

## 1. Protocole

- **Corpus figé de Phase 0.** Le manifeste `corpus-manifeste.json` (SHA-256 `5cdf4bd7…`) liste 191 documents : 10 synthétiques VeriFlow et 181 de l'IEB v1.
- **Mesure appariée.** `benchmark_v1.py --garde` extrait le texte **une seule fois** par document. Il note ensuite les champs V1 bruts (`champs_v1`), puis les mêmes champs après `verify_extraction_fields` (`champs`). L'avant et l'après portent donc sur le même texte OCR, ce qui neutralise la variabilité d'une exécution à l'autre.
- **Contrôle croisé avec la Phase 0.** Les 18 erreurs « avant » de ce passage sont **exactement les mêmes 18 couples (document, champ)** que dans le benchmark de Phase 0.

Fichiers de preuve, sous `%LOCALAPPDATA%\VeriFlowX-Dev\v2-phase0\` :

| Fichier | Contenu |
|---|---|
| `resultats/benchmark-p15-garde-20261211-001747.jsonl` | Détail par document |
| `resultats/benchmark-p15-garde-20261211-001747.resume.json` | Résumé (clé `avant_garde_meme_passage` pour l'état sans garde-fous) |
| `p15/resultats/benchmark-p15-console.log` | Journal d'exécution |
| `p15/audit/avant-apres-18.json` | Avant/après initial, sur les 18 textes de l'audit |

## 2. Résultats

### 2.1 Robustesse

191 documents sur 191 ont été traités, sans échec et sans rejet.

### 2.2 Champs, corpus complet (1 309 champs évalués)

| | Correct | Abstention | **Faux** | Précision quand le système répond |
|---|---:|---:|---:|---:|
| Avant (V1) | 8,3 % (109) | 90,3 % | **1,4 % (18)** | 85,8 % |
| Après (V1 + P1.5) | 8,1 % (106) | 91,9 % | **0,0 % (0)** | **100 %** |

### 2.3 Par sous-corpus (avant → après)

| Sous-corpus | Correct | Faux | Abstention | Docs entièrement justes |
|---|---|---|---|---|
| Synthétique FR (natif + OCR) | 85,7 % → 85,7 % | 0 → 0 | 14,3 % → 14,3 % | 4 → 4 |
| IEB, texte natif (777 champs) | 7,7 % → 7,5 % | 10 → 0 | 91,0 % → 92,5 % | 0 → 0 |
| IEB, OCR (476 champs) | 0,2 % → 0,0 % | 8 → 0 | 98,1 % → 100 % | 0 → 0 |

### 2.4 Transitions champ par champ

| Transition | Nombre | Détail |
|---|---:|---|
| faux → abstention | **18** | 8 dates, 6 TTC, 4 devises : les 18 erreurs de Phase 0 |
| correct → abstention | **3** | 3 dates (voir § 3) |
| correct → faux, abstention → valeur | 0 | Le service ne fait que retenir |

### 2.5 Statuts produits par le service (191 documents)

| Champ | verified | unverified | accepted | withheld | absent |
|---|---:|---:|---:|---:|---:|
| HT | 8 | 0 | — | 0 | 183 |
| TVA | 8 | 0 | — | 0 | 183 |
| TTC | 8 | 3 | — | 6 | 174 |
| Date | — | — | 13 | 11 | 167 |
| Devise | — | — | 15 | 4 | 172 |

Lecture du tableau :

- **TTC `unverified` (3)** : ce sont les 3 TTC natifs isolés, qui sont justes. Ils sont conservés mais pas présentés comme vérifiés.
- **TTC `verified` (8)** : les 8 factures synthétiques.

### 2.6 Revue humaine

La revue humaine (`requires_review`) est demandée sur 97,9 % des documents avant comme après. Tous les documents touchés par un garde-fou étaient déjà en revue. Ce que P1.5 change, c'est que le champ fautif n'est plus affiché comme une valeur lue : il est vide, avec un avertissement qui le nomme et sa valeur brute tracée.

### 2.7 Temps

| Mesure | Valeur |
|---|---|
| Garde-fous, par document | médiane < 0,5 ms, p95 1 ms, max 2 ms |
| Chaîne complète | médiane 0,035 s, p95 25,5 s |

Le coût du garde-fou est négligeable devant l'OCR. La durée totale du passage (1 572 s contre 1 839 s en Phase 0) varie avec l'OCR et la charge du poste. Elle n'est pas attribuable à P1.5.

## 3. Analyse des régressions

**PDF français (corpus synthétique, natif et OCR) : aucune régression.**

- Les mêmes valeurs sont produites, avec les mêmes 4 documents entièrement justes.
- Le même taux de revue est obtenu (60 %).
- Les 8 triplets HT / TVA / TTC sont `verified`.
- Le test historique `test_fields_endpoint_formats` passe (facture FR, date ambiguë 02/03/2026 avec un libellé français), et `requires_review` reste à False.

**Trois réponses justes perdues, toutes sur des dates :**

| Document | Valeur V1 (juste) | Raison | Analyse |
|---|---|---|---|
| `currency-gbp-2` | 2025-02-06, lu dans `Date: 06/02/2025` | `ambiguous_day_month` | Facture britannique (JJ/MM). Le texte est **indiscernable** des 7 cas américains inversés : « Date: » nu, aucun autre indice. V1 avait raison par convention, pas par preuve. |
| `hard-multiple-invoices-2` | 2025-06-12, lu dans `Date: 12/06/2025` | `ambiguous_day_month` | Même situation. |
| `photo-perspective-severe` | 2025-08-02 | `ocr_multiple_dates` | Texte OCR : `Date: 1N0084778 Due Date: 02/08/2025 PO Number: 16/08/2025`. V1 avait capté la valeur qui suit « Due Date: ». La réponse était **juste par hasard** : c'est le même désordre de paragraphe que le cas 8, où il produisait l'erreur. |

**Bilan.** Il y a 18 erreurs affirmées en moins et 3 réponses justes en moins. Aucune des 3 réponses perdues ne pouvait être distinguée d'une erreur à partir du seul texte. La précision quand le système répond passe de 85,8 % à 100 % sur ce corpus.

**Limites de la mesure.**

- Les règles ont été conçues **à partir** de ces 18 cas, puis mesurées sur le même corpus. Le score « 0 faux » est donc un résultat **sur l'échantillon d'apprentissage des règles**, pas une garantie de généralisation. Un corpus de validation indépendant reste nécessaire (P1.7).
- L'IEB est anglophone. Le comportement sur des factures marocaines et françaises réelles n'est pas mesuré, car aucun document réel n'a été utilisé.
- **Les 18 erreurs ne sont pas corrigées.** Elles ne sont plus affirmées : les champs passent en abstention avec une demande de revue, la valeur brute est tracée, et aucune valeur juste n'est déduite.

## 4. Périmètre respecté

- Ni l'OCR, ni `field_extraction_service`, ni A1/A2/B1/B2/C1 (dont le Smart Matching), ni le frontend D1 n'ont été modifiés.
- `documents.py` : 6 lignes ajoutées, CRLF d'origine préservés.
- Aucune migration ni connexion PostgreSQL, aucun cluster touché.
- `.env` n'a été ni lu ni modifié ; `uploads/` n'a pas été lu.
- Aucune installation.
- Aucun état de validation financière n'est modifié et aucune approbation automatique n'est introduite.
- Aucun commit.

## 5. Verdict

### **GO avec réserves**

Pourquoi c'est un GO :

- les 18 erreurs affirmées mesurées ne sont plus affirmées : 0 faux sur 1 309 champs ;
- aucune régression sur les factures françaises, ni dans les 618 tests existants (647 passed au total) ;
- le coût est négligeable ;
- le contrat d'API est additif, et le parcours d'approbation existant sait lever les nouveaux avertissements après une correction humaine.

Réserves :

1. **Validation hors échantillon manquante.** Les règles sont calibrées sur les erreurs qu'elles traitent. Il faut les revalider sur un corpus indépendant (P1.7, factures FR/MA synthétiques variées).
2. **Abstention accrue sur les dates JJ/MM non françaises** (factures britanniques et européennes anglophones). C'est voulu. Une option future : une locale déclarée par fournisseur, saisie par un humain et jamais devinée.
3. **L'interface D1 n'affiche pas encore le bloc `verification`** (raisons, valeur brute). Le réviseur voit l'avertissement « Champ ambigu ou invalide : … » mais pas la valeur retenue. Une évolution en lecture seule de D1 est à décider.
4. **Revue humaine des documents déjà enregistrés.** Les factures analysées avant P1.5 gardent leurs valeurs en base. Aucune réanalyse n'a été faite : elle relèverait d'une décision explicite.
