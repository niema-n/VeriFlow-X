# Module Documents — consolidation (2026-12-27)

Parti du commit `330cbb6`. Livré sur 18091 ; la démonstration stable (18084) n'est pas modifiée. Commité localement, sans push. **En attente de la validation visuelle de l'auteur.**

**Bilan : 35 GO, 8 GO avec réserve, 0 NO-GO** sur 43 tâches. Le moteur P7 reste **expérimental**.

## Preuves

| Contrôle | Résultat |
|---|---|
| Parcours P7 (pile d'essai, données jetables) | **18/18** |
| Parcours P4 et P5 (pile vierge) | **28/28** |
| Parcours du tableau de bord sur 18091 | **9/9** |
| Suite backend, dans l'image du projet | **1119 passés, 19 ignorés, 0 échec** |
| Frontend : types, lint, tests unitaires, build | OK, 43/43 |
| Recoupement SQL du tableau de bord | identique (14 anomalies, montants par devise), 17 combinaisons de filtres sans écart |
| Recette (16 factures fictives) | 116 champs exacts, 10 abstentions, 0 faux, 66 lignes sur 66 (identique à la mesure précédente) |

Trois parcours existants ont été adaptés, sans changer les valeurs attendues : l'historique est devenu une liste (P4, P7), et le champ d'import « Fournisseur » est désigné exactement depuis l'ajout du filtre « Fournisseur saisi » (P4).

Captures : `captures-documents/`.

## Latence du document #19 (DOC.32, DOC.33)

Tesseract lit la page en moins d'une seconde. Les montants ne concordant pas (+10,00 MAD imprimé), la chaîne jugeait la lecture insuffisante et relisait tout avec EasyOCR (82 s enregistrées à l'import).

La seconde lecture est désormais évitée **seulement si** : tous les autres champs sont lus, la somme des lignes confirme le HT, et les trois montants, relus sur leur zone agrandie, sont identiques.

| Mesure | Avant | Après |
|---|---|---|
| Copie du document #19, à froid | 35,4 s | **1,7 s** |
| 4 images DEV incohérentes (seules concernées sur 52) | 14,6 à 34,1 s | 1,4 à 2,3 s |
| Champs et alertes différents entre les deux | — | **aucun** |

La durée enregistrée de #19 n'est pas réécrite : elle reflète le traitement d'origine.

## Comparaison des moteurs (DOC.35, DOC.36, DASH.27)

24 images et PDF scannés synthétiques de la partition DEV (netteté, scan, flou, basse résolution, bruit, perspective, rotation, quart de tour), mêmes documents pour les deux, un seul moteur à la fois, sur CPU. Aucun corpus scellé lu.

| Mesure (192 champs par moteur) | Tesseract | EasyOCR |
|---|---|---|
| Champs exacts | **159** | 94 |
| Absents reconnus comme absents | 12 | 12 |
| Abstentions | 20 | 84 |
| Valeurs fausses | 1 (fournisseur) | 2 (client, numéro) |
| Dates, montants ou devises faux | 0 | 0 |
| CER moyen | **0,070** | 0,215 |
| WER moyen | **0,087** | 0,307 |
| Durée médiane / P95 | **1,2 s / 3,1 s** | 19,3 s / 42,9 s |

**Limites :** documents fictifs ; les règles d'extraction ont été développées sur cette partition avec Tesseract comme moteur principal, ce qui le favorise. Les scores natifs des deux moteurs ne sont pas comparés. Rejouer : `python -m scripts.p7.comparer_moteurs run <sortie> 24` puis `resume`.

## Nouvelles règles

- **Une cause, une alerte :** quand HT + TVA ≠ TTC, le rejet des trois montants n'ajoute plus d'anomalie (liste, anomalies ouvertes, tableau de bord). Les avertissements enregistrés et les blocages d'approbation sont inchangés.
- **Fournisseur tranché :** la décision est une entrée de l'historique (même sans changement de valeur). La divergence cesse d'être signalée tant que la valeur retenue ne change pas.
- **Preuve « retrouvée » :** zone des mots réellement lus, avec la ligne imprimée ; rien si la correspondance est ambiguë.

## Matrice

| Id | Tâche | Verdict | Preuve ou réserve |
|---|---|---|---|
| DOC.01 | Interface modernisée | **GO avec réserve** | En-tête, résumé cliquable et filtres refaits ; le panneau d'import est inchangé. Validation visuelle à faire |
| DOC.02 | Organisation import / traitements / liste | **GO** | Lots du navigateur et du serveur réunis |
| DOC.03 | Recherche, tri, pagination, filtres | **GO avec réserve** | Pagination faite dans le navigateur : toute la liste est chargée |
| DOC.04 | Filtres reçus du tableau de bord (DASH.34) | **GO** | Parcours P7 n° 18 : nombre affiché égal à la carte |
| DOC.05 | Filtres source, moteur, anomalies | **GO** | Tests unitaires et parcours n° 18 |
| DOC.06 | Responsive et thèmes | **GO** | 1440, 820, 390 px en sombre : aucun débordement |
| DOC.07 | Import individuel, multiple, multitype | **GO** | Parcours n° 10 à 12 |
| DOC.08 | Propositions sans invention | **GO** | Parcours n° 12 |
| DOC.09 | Progression persistante | **GO** | Lots lus sur le serveur |
| DOC.10 | Compteurs, erreurs, relances | **GO** | Parcours n° 15, tests backend |
| DOC.11 | Refus, échec technique, anomalie | **GO avec réserve** | Refus et échec libellés distinctement ; libellés non couverts par un test. Sécurité PDF inchangée |
| DOC.12 | Valeurs lues, rejetées, retenues, calculées | **GO** | Document #19, parcours n° 16 |
| DOC.13 | Non détecté / invalide / ambigu | **GO** | Trois états distincts |
| DOC.14 | HT, TVA, TTC lu et attendu, écart | **GO** | Mécanisme général, sans règle propre au document |
| DOC.15 | Lignes, remises, TVA multiples, devises, arrondis | **GO avec réserve** | Plusieurs taux de TVA : pas de recoupement par taux ; remise ou frais : contrôle du taux suspendu |
| DOC.16 | Alertes redondantes | **GO** | #19 : 5 messages, 1 anomalie. Base de démonstration : 19 → 14 |
| DOC.17 | Valeurs lues préservées | **GO** | Aucune correction automatique |
| DOC.18 | Fournisseur saisi, lu, retenu | **GO** | Document #17 et parcours n° 17 |
| DOC.19 | Résolution auditée | **GO** | Route dédiée, motif, historique, audit, droit `invoices:correct` |
| DOC.20 | Historique lisible | **GO** | Liste, motif sur toute la largeur |
| DOC.21 | Effacement confirmé | **GO** | Confirmation obligatoire (parcours n° 17) ; la correction groupée ne peut pas effacer |
| DOC.22 | Corrections conservées après réextraction | **GO** | Parcours n° 6 |
| DOC.23 | Transitions selon les rôles | **GO** | P5 et parcours n° 9 |
| DOC.24 | Persistance et journalisation | **GO** | P5 (audit), tests backend |
| DOC.25 | Visionneuse | **GO** | Parcours n° 4 et 5 |
| DOC.26 | Surlignage des preuves et cellules | **GO** | Parcours n° 4, 9, 16 |
| DOC.27 | Preuves fournisseur, devise, montants | **GO** | Valeur retrouvée dans les mots lus quand aucune preuve n'était enregistrée |
| DOC.28 | Aucune preuve fabriquée | **GO** | Montant ambigu : aucune zone (test) |
| DOC.29 | Texte et provenance, copie, export TXT | **GO** | Parcours n° 1 à 3 |
| DOC.30 | Métadonnées d'exécution | **GO** | Parcours n° 1 |
| DOC.31 | Onglet Lignes | **GO** | Parcours n° 9 et 14 |
| DOC.32 | Latence de #19 diagnostiquée | **GO** | Seconde lecture EasyOCR complète déclenchée par un écart imprimé |
| DOC.33 | Traitements redondants | **GO avec réserve** | Évitée seulement quand l'écart est prouvé imprimé ; les autres lectures insuffisantes relancent toujours EasyOCR |
| DOC.34 | Réextraction sans écrasement | **GO** | Parcours n° 6 |
| DOC.35 | Comparaison Tesseract / EasyOCR (DASH.27) | **GO avec réserve** | 24 images synthétiques DEV, partition ayant servi à développer le moteur avec Tesseract |
| DOC.36 | Exactitude, CER/WER, abstentions, durées | **GO avec réserve** | Mesurés ci-dessous, sur données synthétiques seulement |
| DOC.37 | Erreurs, délais, ressources ; un seul EasyOCR | **GO** | Verrou partagé entre API et worker (test) |
| DOC.38 | Formats et dégradations | **GO avec réserve** | Natif, scan, image floue, bruitée, basse résolution, perspective, inclinée, multipage ; aucune vraie photo |
| DOC.39 | Parcours complet | **GO** | 18/18 sur pile d'essai |
| DOC.40 | Non-régression du tableau de bord | **GO** | 9/9 sur 18091 ; DASH.27 et 34 clos |
| DOC.41 | Facture de démonstration remplacée | **GO** | `FA-2026/82180`, jamais importée ; `recette-04` conservée à part |
| DOC.42 | Tests et vérification servie | **GO** | Ci-dessous |
| DOC.43 | Livraison, commit, sauvegarde | **GO** | 18091 ; commit local sans push |
