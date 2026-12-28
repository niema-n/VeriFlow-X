# Smart Matching — rapport de clôture (28/12/2026)

## Verdict

- **Fonctions SM.02 à SM.33 : réalisées et testées**, avec les réserves du tableau ci-dessous.
- **Qualification indépendante (SM.36) : NO-GO.** 56 dossiers sur 104 au statut attendu (seuil 90 %). Aucun faux
  « cohérent ».
- Rien n'est déployé ni poussé. Les piles 18084 et 18091 n'ont pas été modifiées.

Branche `dev/smart-matching`, partie de l'intégration Documents/Capture/Généralisation (`041e716`), puis fusion du
commit documentaire `0e07970`.

## Preuves

| Contrôle | Résultat |
| --- | --- |
| Référence avant travaux, périmètre rapprochement | 870 réussis |
| Suite serveur complète, avec PostgreSQL jetable | **2 094 réussis, 0 échec, 0 ignoré** |
| Frontend | 49 tests, typage, lint et compilation réussis |
| Navigateur (`e2e/matching.spec.ts`, Edge) | 7 sur 7 : trois rôles, clair et sombre, 390 / 820 / 1440 px |
| Concurrence PostgreSQL | 6 enregistrements simultanés = 1 ligne ; 2 factures sur 1 commande jamais toutes deux cohérentes (5 essais) |
| Migration `c3a7f1d9e5b2` | données conservées ; retour arrière refusé si des décisions seraient perdues |
| Sauvegarde/restauration des données | 4 rapprochements, 2 décisions, empreintes identiques |
| Non-régression documents #7 à #10 (lecture seule) | avec bon de livraison : résultats identiques à la référence |

## Qualification (SM.36)

Critères fixés avant exécution : `SM-gel-qualification.md`. Moteur gelé au commit `d309eab`.

| Critère | Seuil | Résultat officiel | Verdict |
| --- | --- | --- | --- |
| C1 faux « cohérent » | 0 | 0 | atteint |
| C2 statut attendu | ≥ 90 % | 56/104 (54 %) | **non atteint** |
| C3 anomalie attendue | ≥ 90 % | 77/104 (74 %) | **non atteint** |
| C4 abstentions | publiées | 48 | — |
| C5 temps médian par dossier | ≤ 2 s | 0,11 s | atteint |

**Cause unique des 48 échecs** : l'extraction des lignes de facture ne reconnaît pas l'en-tête de colonne
« Item ref » et s'abstient (les bons de commande et de livraison, eux, l'acceptent). Ce composant appartient au lot
Documents et n'a pas été modifié. Correction proposée : ajouter `item ref(erence)?` au motif `reference` dans
`backend/app/services/line_item_extraction_service.py` (ligne 44), puis rejouer une qualification sur un **nouveau**
corpus.

**Diagnostic (ne remplace pas le résultat officiel)** : les mêmes dossiers avec l'en-tête « Reference » donnent
103/104, 104/104 anomalies, 0 abstention, 0 faux « cohérent ». Le dossier restant est un avoir en TND dont le prix
« 12.345 » est ambigu (milliers ou décimales) : l'extraction s'abstient.

Données brutes : `SM-qualification-resultat.json` et `SM-qualification-diagnostic.json`.

## Seconde qualification, après correction de l'extraction — toujours **NO-GO**

Le lot Documents a corrigé l'extraction (`524ee39`, fusionné). Second gel : `abefd57` (moteur inchangé, critères
inchangés), corpus neuf, une seule exécution.

| Critère | Résultat | Verdict |
| --- | --- | --- |
| C1 faux « cohérent » (0) | 0 | atteint |
| C2 statut attendu (≥ 90 %) | 58/104 (56 %) | **non atteint** |
| C3 anomalie attendue (≥ 90 %) | 80/104 (77 %) | **non atteint** |
| C4 abstentions | 30 | — |
| C5 temps médian (≤ 2 s) | 0,23 s | atteint |

Les 46 écarts, côté extraction des documents (lot Documents) :

| Dossiers | Constat |
| --- | --- |
| 20 | facture, en-têtes « Article No. / Description / Quantity / Net price / Net amount » non reconnus : abstention |
| 10 | facture, en-têtes « Référence article / Libellé / Quantité / PU HT / Total HT » non reconnus : abstention |
| 13 | **ligne fantôme vide** ajoutée à la facture : fausse alerte « facturé sans commande ». Vérifié sur un dossier (même signature sur les 13) ; cause probable : libellé de total « Net total » non reconnu |
| 2 | bon de livraison « Référence article / Libellé / Quantité livrée » (colonnes inversées) illisible |
| 1 | avoir en BHD, prix à 3 décimales ambigu : abstention prudente |

La ligne fantôme produit des **fausses alertes sur des dossiers sains** : à corriger dans l'extraction, ou à écarter
dans le moteur (ligne sans référence, désignation ni quantité). Non fait : délai de développement dépassé.
Données brutes : `SM-qualification2-resultat.json`. Ce corpus a maintenant servi au diagnostic.

La suite serveur complète (2 094) a été exécutée **avant** la fusion de `524ee39` et n'a pas été rejouée après.

## SM.01 à SM.40

GO = réalisé et testé. GO* = réalisé et testé, avec réserve.

| n° | Sujet | Verdict | Réalisation / réserve |
| --- | --- | --- | --- |
| 01 | Audit | GO | manques traités ci-dessous |
| 02 | Sélection automatique | GO* | uniquement sur le numéro de commande écrit ; sinon abstention et candidats. PDF à texte natif seulement |
| 03 | Deux documents | GO | la réception n'est pas vérifiée ; si un bon cite la commande sans être sélectionné, « à examiner » |
| 04 | Trois documents | GO | existant conservé |
| 05 | Un-à-plusieurs, plusieurs-à-plusieurs | GO* | jusqu'à 5 commandes par facture ; les autres factures comptent si leur rapprochement est enregistré ; pas de résolution conjointe de plusieurs factures à la fois |
| 06 | Références exactes | GO | |
| 07 | Désignations approchantes | GO* | suggestion seulement, chaque mot significatif doit correspondre ; seuil non calibré sur données réelles |
| 08 | Score, ambiguïté, abstention | GO* | score explicable de fiabilité du rattachement ; ce n'est pas une probabilité calibrée |
| 09 | Rapprochements incorrects ou dupliqués | GO | bon en double compté une fois ; enregistrement identique non répété |
| 10 | Livraisons partielles, multiples, excédentaires | GO | |
| 11 | Écarts de quantité | GO | |
| 12 | Écarts de prix et de montant | GO | total HT différent des lignes et HT + TVA ≠ TTC : « à vérifier » |
| 13 | Remises, taxes, frais | GO* | frais et remises reconnus par vocabulaire français/anglais ; les taxes ne sont pas comparées à la commande |
| 14 | Devises et précisions | GO* | services centralisés, aucune conversion ; tolérances hors EUR non validées par un comptable |
| 15 | Tolérances configurables | GO | `matching_rules.json` ou `MATCHING_RULES_FILE` ; pas d'écran de réglage |
| 16 | Avoirs, retours, annulations | GO* | aucun type de document dédié : reconnus par le titre ou un total négatif |
| 17 | Documents manquants | GO | |
| 18 | Fournisseurs incohérents | GO* | seulement si le nom est lu (facture analysée, libellé « Fournisseur » sur les bons) ; sinon **non contrôlé** |
| 19 | Double facturation | GO* | ne voit que les rapprochements enregistrés ; doublon de facture : numéro et fournisseur enregistrés requis |
| 20 | Interface | GO* | captures dans `captures-sm/` ; l'appréciation esthétique vous revient |
| 21 | Comparaison visuelle | GO | |
| 22 | Indicateurs et écarts par ligne | GO | |
| 23 | Explications en français | GO | |
| 24 | Recherche, filtres, tri, pagination | GO | |
| 25 | Historique | GO | les enregistrements antérieurs n'ont pas de détail |
| 26 | Thèmes, responsive | GO | les tableaux larges défilent sur mobile |
| 27 | Validation, rejet | GO | rôle validateur (`matching:decide`) ; n'approuve ni facture ni paiement |
| 28 | Justification des dérogations | GO | 10 caractères au moins ; bloqué non validable ; auteur ≠ validateur |
| 29 | Traçabilité et audit | GO | |
| 30 | Lots automatiques | GO* | synchrone, 50 factures par appel, ne valide jamais |
| 31 | Anomalies | GO | section distincte : les compteurs du tableau de bord sont inchangés |
| 32 | Tableau de bord | GO | les rapprochements annulés sont exclus ; écran inchangé |
| 33 | Persistance, sécurité, concurrence, idempotence | GO* | la garde « accès local uniquement » existante reste en place |
| 34 | Corpus générique | GO* | synthétique, écrit par l'auteur du moteur |
| 35 | Scénarios | GO | 22 scénarios × 3, plus les tests ciblés |
| 36 | Gel et qualification indépendante | **NO-GO** | voir ci-dessus ; « indépendante » au sens d'un corpus neuf, pas d'un tiers |
| 37 | Performances | GO* | voir ci-dessous ; sélection automatique non mesurée sur des milliers de documents |
| 38 | Tests serveur, frontend, navigateur | GO | |
| 39 | Non-régression | GO* | suite serveur complète ; les parcours navigateur P4, P5, P7, tableau de bord et capture n'ont pas été rejoués |
| 40 | Rapport, commit, sauvegarde, restauration | GO | vérification écrite à côté de la sauvegarde |

## Volumétrie (`scripts/p7/perf_matching.py`)

| Cas | 10 lignes | 100 lignes | 500 lignes |
| --- | --- | --- | --- |
| Références présentes | 0,02 s | 0,02 s | 0,10 s |
| Sans référence, désignations identiques | < 0,01 s | 0,04 s | 0,61 s |
| Sans référence, aucune correspondance (pire cas) | 0,01 s | 0,47 s | 8,5 s |

Sur 10 000 rapprochements enregistrés (SQLite) : historique d'une commande 0,14 s, page de recherche 0,05 s.

## Comportements modifiés

- Le bon de livraison n'est plus obligatoire (rapprochement à deux documents).
- Réenregistrer un dossier inchangé n'ajoute plus de ligne (réponse 200 au lieu de 201).
- Après validation, il faut annuler avant d'enregistrer un résultat différent (409).
- Version du moteur : `B2.1` devient `B3.0`.
- Tests existants adaptés en conséquence : `test_matching_b2.py` (bon facultatif), `test_matching_runs.py`
  (idempotence).

## Défauts trouvés et corrigés pendant le lot

- L'interface refusait un document sans référence de commande (valeur absente).
- Le proxy de l'interface ne relayait pas les nouvelles routes (vu par le test navigateur).
- Un avoir aux montants négatifs restait toujours « à examiner ».

## Avant tout déploiement

- Appliquer les migrations `b8f4c2d9e1a7` (lot Généralisation) puis `c3a7f1d9e5b2` : la base de la démonstration est
  en `a4c9e2f7b1d6`. Sauvegarder avant.
- Si le lot Documents ajoute une migration après `b8f4c2d9e1a7`, il y aura deux têtes à réconcilier.
