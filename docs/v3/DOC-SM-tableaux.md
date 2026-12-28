# DOC.SM.07-18 — Extraction des tableaux de lignes (28/12)

Branche `integration/documents-capture-gen`. Ni déployée ni poussée. Capture non modifiée. Arabe hors périmètre.
Aucune qualification officielle : les corpus de rapprochement déjà exécutés servent ici au diagnostic seulement.

## Causes racines confirmées

| Symptôme signalé | Cause | Correction |
|---|---|---|
| Factures « Référence article \| Libellé » et bons de livraison sans tableau | deux intitulés trop proches, lus comme **une seule cellule inconnue** ; une cellule inconnue rejette tout l'en-tête | cellule découpée en intitulés tous connus, à une limite de mot (factures, commandes, livraisons) |
| Factures « Net price » non lues | intitulé de prix absent | familles génériques : prix net, brut, HT, TTC ; montants de même |
| Ligne vide et fausse alerte « facturé sans commande » | « Net total » non reconnu : la ligne de total devenait un article sans contenu | total reconnu par son vocabulaire ; une ligne sans désignation, référence, quantité ni prix n'est jamais créée, elle est signalée |
| Ligne parasite avec colonnes permutées (trouvé ici) | le montant du total tombait sous la colonne « quantité » | un article a une quantité **et** un prix ou un montant chiffré |

Aussi : en-têtes sur deux lignes, colonnes brute et nette gardées distinctes, avoirs à quantités négatives, prix à trois
décimales tranché seulement quand une seule lecture vérifie quantité × prix = montant.

## Mesures (développement, générateur écrit par l'auteur des règles)

Tableaux PDF natifs tirés au sort, 4 langues (français majoritaire), 5 colonnes dans un ordre variable, avoirs compris.
`python -m scripts.p7.mesure_tableaux <dossier> [graine] [nombre]`.

| Mesure | Avant (`524ee39`), tirage 1 | Après, tirage 1 | Après, tirage neuf (600 documents) |
|---|---|---|---|
| Tableaux reconnus | 219 / 300 | 300 / 300 | 600 / 600 |
| Lignes exactes | 853 / 1173 | 1173 / 1173 | 2451 / 2451 |
| Lignes manquantes | 320 | 0 | 0 |
| Lignes parasites | 38 | 0 | 0 |
| Champs faux | 0 | 0 | 0 |

Un deuxième tirage (graine 77000) a servi à diagnostiquer les lignes parasites : il n'est pas compté comme neuf.
Un score de 100 % signifie que les variations prévues sont tenues, pas que des documents réels le seront.

Corpus de rapprochement (104 dossiers, **diagnostic, non officiel**) : statuts justes 58 → 102, anomalies 80 → 104,
abstentions 30 → 0, faux « cohérent » 0. Les 2 écarts restants sont des avoirs en BHD et OMR dont le prix à trois
décimales reste ambigu : l'extraction s'abstient sur ce prix.

## Non résolu ou non mesuré

- Un intitulé encore inconnu rejette toujours tout le tableau (abstention, jamais de lignes devinées).
- En-tête absent : aucune extraction.
- Tableau poursuivi sur une autre page **sans en-tête répété** : non pris en charge, signalé.
- Quand le format du document impose une lecture (« 12.345 » avec des milliers à point), l'écart reste signalé : il
  n'est pas réinterprété.
- En-têtes fusionnés ou sur deux lignes : traités sur PDF natifs ; non mesurés sur scans.
- Aucun document réel. Allemand et espagnol sans modèle OCR dédié.

Suite backend complète sur le code final : **2165 réussis**, 0 échec. Tableaux fictifs sur image (fr, en, de, es) : 2 lignes sur 2.
