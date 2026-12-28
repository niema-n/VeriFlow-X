# Smart Matching — rapport de clôture (28/12/2026)

## Verdict

| Objet | Verdict |
| --- | --- |
| **SM.36 — qualification de bout en bout (PDF → rapprochement)** | **NO-GO** : 78/104 statuts exacts (seuil 90 %), 93/104 anomalies (89,4 %), 0 faux « cohérent » |
| Moteur de rapprochement seul, sur données structurées | GO : 3 300/3 300 statuts et anomalies, 0 faux « cohérent » |
| Fonctions SM.02 à SM.33 | GO avec réserves (tableau ci-dessous) |

Le produit **n'est pas qualifié sur des documents dont la mise en forme n'a pas été prévue** : quand il échoue, il
s'abstient ou demande une revue ; aucun faux « cohérent » n'a été observé sur les 312 dossiers des trois qualifications.

Rien n'est déployé ni poussé. Les piles 18084 et 18091 n'ont pas été modifiées (lectures seules).

## Historique des qualifications (conservé)

| n° | Moteur gelé | Statuts exacts | Anomalies | Faux « cohérent » | Abstentions | Verdict |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `d309eab` | 56/104 | 77/104 | 0 | 48 | NO-GO |
| 1, diagnostic (en-tête « Reference ») | — | 103/104 | 104/104 | 0 | 0 | non officiel |
| 2 | `abefd57` | 58/104 | 80/104 | 0 | 30 | NO-GO |
| 2, diagnostic après correction `6c42729` (session Documents) | — | 102/104 | 104/104 | 0 | 0 | non officiel |
| **3 (officielle de clôture)** | `4f78958` | **78/104** | **93/104** | **0** | 17 | **NO-GO** |

Critères et protocole : `SM-gel-qualification.md`. Résultats bruts : `SM-qualification*.json`. Aucun corpus n'est
réutilisable. Les corpus sont synthétiques et écrits par l'auteur du moteur.

**Correction du rapport précédent** : il attribuait 10 échecs de la qualification 2 à des en-têtes « non reconnus ».
C'était inexact : les intitulés l'étaient un par un ; la cause, trouvée par la session Documents, était des en-têtes trop
rapprochés lus comme une cellule inconnue (aussi pour les 2 bons de livraison).

### Causes des 26 écarts de la qualification 3 (lecture des documents, lot Documents)

| Dossiers | Constat |
| --- | --- |
| 17 | en-tête de facture « Stock code / Goods description / Qty / Price / Value » non reconnu : abstention |
| 9 | totaux « Total amount » et « Montant total HT » non reconnus comme total HT : extraction « partielle », donc « à examiner » alors que les lignes concordent (cause vérifiée sur 3 dossiers, même signature sur les 9) |

Deux échecs identiques à chaque qualification montrent la même limite : la reconnaissance par **liste d'intitulés**
ne couvre pas la diversité des documents. Ajouter des mots un à un ne suffira probablement pas à atteindre le seuil sur
un corpus neuf.

## Ce que ce dernier lot a changé

- Fusion de l'extraction `6c42729`.
- Les lignes **entièrement vides** (aucune valeur, rien d'imprimé hors numéro de ligne ou filets) sont écartées et
  consignées avec leur source (`ignored_empty_lines`). Un article incomplet ou un texte non interprété est conservé.
- **Prix unitaire** : tolérance à la précision écrite du prix (jusqu'à 6 décimales), distincte de celle des montants.
  Auparavant 1,2390 EUR passait pour 1,2345 EUR sur le contrôle du prix.
- Avoirs et devises à 3 décimales vérifiés ; prix ambigu : « non contrôlable », jamais deviné.

## Preuves (code du commit `4f78958`)

| Contrôle | Résultat |
| --- | --- |
| Suite serveur complète avec PostgreSQL jetable | **2 240 réussis, 0 échec** |
| Frontend | 49 tests, typage, lint, compilation réussis |
| Navigateur, Smart Matching | 7/7 |
| Navigateur, P4 | 10/12 validés (un par un pour ceux que l'enchaînement bloquait) |
| Navigateur, P5 | 10/12 validés |
| Navigateur, P7, tableau de bord, capture, conteneurs | **non exécutés** |
| Migrations sur une **copie** de la base de démonstration | 19 tables aux effectifs identiques, totaux des montants inchangés ; montée, retour arrière, remontée réussis |
| Sélection automatique, 500 commandes + 500 bons | 5,4 s au premier appel, 0,1 s ensuite |

**Les 4 parcours P4/P5 non validés** : recherche de documents et revue humaine (P4), approbation de facture et journal
d'audit (P5). Ils attendent des données du laboratoire d'origine que l'amorçage de ce lot ne reproduit pas entièrement ;
diagnostic non terminé. La branche ne modifie pas les écrans Documents ni les routes d'approbation de facture.

## SM.01 à SM.40 et état des réserves

« Ouverte » : toujours vraie. « Réduite » ou « levée » : changée par ce lot.

| n° | Sujet | Verdict | Réserve et état |
| --- | --- | --- | --- |
| 01 | Audit | GO | — |
| 02 | Sélection automatique | GO* | **ouverte** : sur numéro de commande écrit seulement ; PDF à texte natif |
| 03 | Deux documents | GO | la réception n'est pas vérifiée |
| 04 | Trois documents | GO | — |
| 05 | Plusieurs commandes / factures | GO* | **ouverte** : 5 commandes au plus ; factures prises en compte si enregistrées |
| 06 | Références exactes | GO | — |
| 07 | Désignations approchantes | GO* | **ouverte** : seuil non calibré sur données réelles |
| 08 | Score, ambiguïté, abstention | GO* | **ouverte** : score non calibré |
| 09 | Doublons | GO | — |
| 10-11 | Livraisons, quantités | GO | — |
| 12 | Prix et montants | GO | **levée** : précision propre aux prix fins |
| 13 | Remises, taxes, frais | GO* | **ouverte** : taxes non comparées à la commande ; vocabulaire français/anglais |
| 14 | Devises | GO* | **réduite** : 0, 2, 3 décimales et prix fins testés ; tolérances hors EUR non validées par un comptable |
| 15 | Tolérances | GO | pas d'écran de réglage |
| 16 | Avoirs, retours, annulations | GO* | **réduite** : avoirs à 3 décimales vérifiés ; aucun type de document dédié |
| 17 | Documents manquants | GO | — |
| 18 | Fournisseurs incohérents | GO* | **ouverte** : sans nom lu, aucun contrôle **et aucun avertissement à l'écran** |
| 19 | Double facturation | GO* | **ouverte** : rapprochements enregistrés seulement |
| 20 | Interface | GO* | **ouverte** : appréciation visuelle à confirmer par vous |
| 21-29 | Comparaison, explications, historique, thèmes, décisions, audit | GO | — |
| 30 | Lots | GO* | **ouverte** : synchrone, 50 factures |
| 31-32 | Anomalies, tableau de bord | GO | parcours anomalies et tableau de bord P4 rejoués |
| 33 | Persistance, concurrence | GO* | **ouverte** : garde « accès local » existante |
| 34 | Corpus générique | GO* | **ouverte** : synthétique, même auteur |
| 35 | Scénarios | GO | **réduite** : validation séparée du moteur ajoutée |
| 36 | Qualification indépendante | **NO-GO** | voir ci-dessus |
| 37 | Performances | GO* | **réduite** : sélection automatique mesurée ; pire cas 500 lignes sans correspondance 8,5 s |
| 38 | Tests | GO* | navigateur incomplet (voir preuves) |
| 39 | Non-régression | GO* | **réduite** : P4/P5 20/24 ; P7, tableau de bord, capture non rejoués |
| 40 | Rapport, commit, sauvegarde, restauration | GO | — |

`GO*` : réalisé et testé, avec réserve.

## Comportements modifiés par rapport à la version précédente

Bon de livraison facultatif ; réenregistrement identique sans nouvelle ligne ; annulation requise avant de remplacer un
rapprochement validé ; contrôle du prix plus strict pour les prix fins ; moteur `B3.0`.

## Fusion et déploiement

- `dev/smart-matching` contient `integration/documents-capture-gen` (`6c42729`) : fusion en avance rapide possible.
  **Non exécutée** : la décision vous revient, compte tenu du NO-GO.
- Migrations à appliquer : `b8f4c2d9e1a7` puis `c3a7f1d9e5b2`, après sauvegarde.
- Toute nouvelle qualification exige un corpus neuf et un nouveau gel.
