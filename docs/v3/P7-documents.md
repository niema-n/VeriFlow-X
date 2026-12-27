# Module Documents — consolidation (2026-12-27)

Parti du commit `330cbb6`. Livré sur 18091 ; la démonstration stable (18084) n'est pas modifiée. Commité localement, sans push. **En attente de la validation visuelle de l'auteur.**

**Bilan : 42 GO, 1 GO avec réserve (DOC.38, photos réelles), 0 NO-GO** sur 43 tâches. Le moteur P7 reste **expérimental**.

## Résolution des réserves (2026-12-27)

Partie de `065c213`. **Exigence de généralisation :** toutes les règles ajoutées portent sur la structure ou la qualité d'un document, jamais sur un fournisseur, un numéro, un montant ou un modèle. Contrôle : aucune des 202 valeurs connues (base de démonstration et corpus gelé) ne figure dans le code livré, hors l'exemple de saisie « ex. 45.60 ».

| Contrôle | Résultat |
|---|---|
| Suite backend **sans aucun test ignoré** (PostgreSQL jetable, police Arial) | **1158 passés, 0 échec, 0 ignoré** |
| Parcours P7 (pile d'essai) | **21/21** |
| Parcours P4 et P5 (pile vierge) | **28/28** |
| Parcours du tableau de bord sur 18091 | **9/9** |
| Frontend : types, lint, tests unitaires, build | OK, 41/41 |
| Documents #17 et #19, corrections humaines (3), facture de soutenance | inchangés ; facture toujours non importée |

Les 19 tests auparavant ignorés exigeaient un PostgreSQL de test (15) ou la police `arial.ttf` (4) ; les deux sont fournis au conteneur et tous passent.

### DOC.03 : liste paginée côté serveur

`GET /api/v1/documents/search` : recherche, filtres, tri et pagination exécutés par PostgreSQL ; seule la page demandée est construite. Parité avec une référence Python sur 14 combinaisons de filtres. Volumes synthétiques isolés, médiane de 5 mesures :

| Documents | Page 1 | Page 100 | Recherche | Filtres du tableau de bord | Avec anomalie | Compteurs d'en-tête |
|---|---|---|---|---|---|---|
| 1 000 | 68 ms | 97 ms | 41 ms | 105 ms | 87 ms | 42 ms |
| 10 000 | 59 ms | 100 ms | 110 ms | 80 ms | 210 ms | 277 ms |
| 50 000 | 107 ms | 143 ms | 224 ms | 141 ms | 1,3 s | 3,7 s |

Les compteurs d'en-tête sont demandés à part (toutes les 60 s) et ne retardent pas la liste.

### DOC.11 : refus, échecs, relances

`tests/test_document_refusals.py` (13 cas) : pièce jointe, contenu actif, mot de passe, fichiers corrompus, extension déguisée, formats interdits, fichier vide, taille et dimensions, échec OCR, délai dépassé, relance sans duplication.

**Faille corrigée (antérieure à ce lot) :** un PDF dont le JavaScript était écrit directement dans le catalogue passait le contrôle, qui n'inspectait que les actions rangées dans un objet séparé. Le contrôle est renforcé ; 123 PDF légitimes et les 21 fichiers de la base de démonstration passent toujours.

### DOC.15 : TVA par taux

`vat_breakdown_service.py`, en `Decimal` : base et TVA par taux, exonération, remise, frais, arrondis (tolérance 0,05), totaux et écarts. Les valeurs imprimées ne sont jamais modifiées ; les valeurs calculées sont étiquetées ; une ligne ambiguë ne donne aucune conclusion. Deux défauts corrigés au passage : « Base HT 20 % » était prise pour le total HT, et une part exonérée déclenchait une fausse alerte de taux.

**Défaut découvert sur le corpus gelé :** base et TVA côte à côte sur une même ligne n'étaient pas contrôlées (les champs restaient justes). Corrigé ensuite, de façon générique : ce corpus ne constitue donc pas une validation indépendante de la ventilation. Validation sur 6 images neuves (autre graine) : 3 cohérentes, 3 écarts détectés, 0 valeur fausse.

### DOC.33 : profil et recours à EasyOCR

Médianes sur images : Tesseract 0,83 s (préparation 0,12 s, lecture 0,65 s) ; EasyOCR 13,5 s, presque entièrement en lecture. Extraction et contrôles : quelques millisecondes.

Sur 84 images DEV, la seconde lecture se déclenchait 48 fois (21 champs gagnés, 1 perdu, 3 valeurs fausses ajoutées, 1 retirée). Elle est désormais évitée dans deux cas génériques : écart de total prouvé imprimé ; ou première lecture nette (≥ 0,90), champs manquants pour des motifs propres au document (libellé absent, plusieurs dates, devise non prise en charge…) et champs lus localisés avec une confiance ≥ 0,85. **8 secondes lectures évitées sur 48, 84 s gagnées, aucun champ différent.** Sur le corpus gelé : champs identiques avec et sans ces raccourcis.

Limite : les 40 autres cas relancent toujours EasyOCR, car un champ simplement « non détecté » peut y être retrouvé.

### DOC.35 et DOC.36 : évaluation sur corpus neuf

30 documents synthétiques nouveaux (5 mises en page, 8 fournisseurs, taux multiples, remises ; net, bruit, flou, rotation, perspective, basse résolution, scan). **Code, références et critères figés avant mesure** (empreintes dans `gel-doc35.json`, critères dans `scripts/p7/criteres_doc35.json`). Un moteur à la fois.

| Mesure (237 champs présents) | Tesseract | EasyOCR | Chaîne livrée |
|---|---|---|---|
| Champs exacts | 190 | 114 | **190** |
| Abstentions | 47 | 123 | 47 |
| Valeurs fausses (dont critiques) | 0 (0) | 0 (0) | **0 (0)** |
| Documents entièrement exacts | 10 / 30 | 2 / 30 | 10 / 30 |
| CER / WER moyens | 0,041 / 0,047 | 0,089 / 0,172 | 0,045 / 0,053 |
| Durée médiane / P95 | 0,8 / 1,8 s | 13,6 / 26,0 s | 1,4 / 15,1 s |
| Pic mémoire | 481 Mo | 2,7 Go | 5,0 Go |

Les 7 critères fixés sont atteints. **Limites :** documents fictifs, écrits par le même auteur que le moteur (jamais lus, mais pas un corpus tiers) ; 20 % des champs présents sont laissés à la revue humaine ; le pic mémoire de la chaîne (5,0 Go) est proche du plafond de 6 Go. La confiance native du moteur n'est pas une probabilité d'exactitude ; la complétude (champs remplis) n'est pas l'exactitude. La version livrée diffère de la version figée par la seule correction de ventilation décrite en DOC.15 (30 documents rejoués avec Tesseract : champs identiques).

### DOC.38 : photos réelles — **en attente**

Aucune photo réelle n'a été testée. Kit prêt : `%LOCALAPPDATA%\VeriFlowX-P7\photos\a-imprimer.pdf` (6 factures fictives) avec ses références ; photos à déposer dans `photos\recues\`. Aucune image synthétique n'est présentée comme une photo.

## Preuves du premier passage (26-27/12)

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
| DOC.01 | Interface modernisée | **GO** | Panneau d'import redessiné (étapes, aperçus, état par fichier) ; thèmes et 4 largeurs sans débordement ; validation visuelle de l'auteur attendue |
| DOC.02 | Organisation import / traitements / liste | **GO** | Lots du navigateur et du serveur réunis |
| DOC.03 | Recherche, tri, pagination, filtres | **GO** | Exécutés par PostgreSQL ; mesurés jusqu'à 50 000 documents |
| DOC.04 | Filtres reçus du tableau de bord (DASH.34) | **GO** | Parcours P7 n° 18 : nombre affiché égal à la carte |
| DOC.05 | Filtres source, moteur, anomalies | **GO** | Tests unitaires et parcours n° 18 |
| DOC.06 | Responsive et thèmes | **GO** | 1440, 820, 390 px en sombre : aucun débordement |
| DOC.07 | Import individuel, multiple, multitype | **GO** | Parcours n° 10 à 12 |
| DOC.08 | Propositions sans invention | **GO** | Parcours n° 12 |
| DOC.09 | Progression persistante | **GO** | Lots lus sur le serveur |
| DOC.10 | Compteurs, erreurs, relances | **GO** | Parcours n° 15, tests backend |
| DOC.11 | Refus, échec technique, anomalie | **GO** | 13 tests et parcours navigateur ; faille PDF corrigée |
| DOC.12 | Valeurs lues, rejetées, retenues, calculées | **GO** | Document #19, parcours n° 16 |
| DOC.13 | Non détecté / invalide / ambigu | **GO** | Trois états distincts |
| DOC.14 | HT, TVA, TTC lu et attendu, écart | **GO** | Mécanisme général, sans règle propre au document |
| DOC.15 | Lignes, remises, TVA multiples, devises, arrondis | **GO** | TVA par taux ; tests, parcours, images neuves (voir la limite d'indépendance) |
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
| DOC.33 | Traitements redondants | **GO** | 8 secondes lectures évitées sur 48 sans aucun écart ; les autres restent nécessaires |
| DOC.34 | Réextraction sans écrasement | **GO** | Parcours n° 6 |
| DOC.35 | Comparaison Tesseract / EasyOCR | **GO** | 30 documents neufs, moteur et critères figés ; données synthétiques |
| DOC.36 | Exactitude, CER/WER, abstentions, durées, mémoire | **GO** | Toutes mesurées ci-dessus ; limites documentées |
| DOC.37 | Erreurs, délais, ressources ; un seul EasyOCR | **GO** | Verrou partagé entre API et worker (test) |
| DOC.38 | Formats et dégradations | **GO avec réserve** | Photos réelles attendues ; dégradations synthétiques seulement |
| DOC.39 | Parcours complet | **GO** | 18/18 sur pile d'essai |
| DOC.40 | Non-régression du tableau de bord | **GO** | 9/9 sur 18091 ; DASH.27 et 34 clos |
| DOC.41 | Facture de démonstration remplacée | **GO** | `FA-2026/82180`, jamais importée ; `recette-04` conservée à part |
| DOC.42 | Tests et vérification servie | **GO** | Ci-dessous |
| DOC.43 | Livraison, commit, sauvegarde | **GO** | 18091 ; commit local sans push |

## Finition ergonomique (DOC.UI.01 à 08, 2026-12-27)

| Id | Modification | Verdict |
|---|---|---|
| DOC.UI.01, 02 | Hauteurs de l'import et des traitements indépendantes ; la liste suit directement l'import (écart mesuré < 40 px à 1440 px) | **GO** |
| DOC.UI.03, 04 | Panneau « Traitements » : compteurs En cours, Terminés, En échec ; dernier lot visible ; historique replié par défaut, filtres par état et par nom, hauteur bornée, relance des échecs | **GO** |
| DOC.UI.05 | Filtres regroupés dans une grille adaptative (1, 2, 3 puis 5 colonnes), libellés contrastés | **GO** |
| DOC.UI.06 | Total retenu nul mais total lu : montant affiché à part, « Imprimé, incohérent » ou « Imprimé, non validé ». Aucune valeur enregistrée ni calculée avec lui | **GO** |
| DOC.UI.07 | Thèmes clair et sombre, 820 et 390 px sans débordement, pagination et filtres rejoués | **GO** |
| DOC.UI.08 | 18091 déployé, captures dans `captures-documents/finition/`, commit local et sauvegarde | **GO** |

Preuves sur la version finale : suite backend 1171 réussis, 0 échec ; P7 22/22 ; P4 et P5 28/28 ; tableau de bord 10/10 ; frontend 43/43. Le moteur OCR n'est pas modifié.

Limites :
- Les compteurs de traitements portent sur les lots de ce navigateur et les 50 derniers reçus par le serveur, pas sur toute la base.
- Le tri « Total TTC » ne classe que les totaux retenus ; un total imprimé non retenu reste en fin de liste.
- Le défaut constaté ici (alerte financière retirée par une correction sans rapport) est corrigé : voir ci-dessous.

## Anomalies après correction (DOC.FIX.01 à 09, 2026-12-27)

**Cause racine.** `unresolved_extraction_warnings` retirait « HT + TVA différent du TTC » après toute correction, en supposant que l'appelant revérifiait les montants. Quand un montant n'avait pas été retenu, cette revérification était impossible : l'alerte disparaissait sans contrôle, et les alertes par champ qu'elle regroupait réapparaissaient comme non financières.

| Id | Réalisation | Verdict |
|---|---|---|
| DOC.FIX.01, 02 | L'alerte n'est levée que si HT, TVA et TTC sont en base, donc revérifiables (Python et SQL) | **GO** |
| DOC.FIX.03 | Recalcul à chaque lecture : écart résolu, nouvel écart, corrections successives sans doublon de la même alerte | **GO** |
| DOC.FIX.04 | Trois états : active, acceptée (justification, auteur, date), résolue. Table `anomaly_acceptances` (migration `a4c9e2f7b1d6`, ajout seul) | **GO** |
| DOC.FIX.05 | Acceptation réservée au validateur (`anomalies:accept`), jamais à l'auteur d'une correction. Elle ne contourne ni les champs obligatoires, ni la cohérence des montants, ni la revue requise | **GO** |
| DOC.FIX.06 | Liste, fiche, centre des anomalies, tableau de bord, recherche et exports suivent les mêmes règles (parité SQL et Python testée) | **GO** |
| DOC.FIX.07 | `tests/test_anomaly_lifecycle.py`, `test_inconsistency_kept.py`, parcours P7 n° 23 ; persistance vérifiée après redémarrage des conteneurs | **GO** |
| DOC.FIX.08 | Suite backend 1185 réussis, 0 échec ; P7 23/23 ; P4 et P5 28/28 ; tableau de bord 10/10 ; frontend 43/43 | **GO** |
| DOC.FIX.09 | 18091 déployé, sauvegarde, commit local | **GO** |

Règles à connaître :
- Une acceptation cesse de valoir après une nouvelle analyse ou une correction d'un montant ou de la devise ; l'anomalie redevient active.
- Seules les anomalies issues de l'extraction s'acceptent. Les anomalies calculées (doublon, champ absent, fournisseur divergent) se traitent comme avant.
- « Résolues » liste les anomalies d'extraction levées par correction ; une alerte née d'une correction puis levée n'y figure pas, l'historique des corrections la trace.
- Le CSV gagne trois colonnes en fin de ligne : `open_anomalies`, `accepted_anomalies`, `resolved_anomalies`.
- Retour à l'image précédente : `alembic downgrade f1b7d3a9c5e2` avec l'image actuelle d'abord.
- **Limite antérieure, non corrigée :** sur certaines factures, un même écart produit deux alertes (« HT + TVA » et « ventilation de TVA »). La seconde peut aussi signaler une erreur de base : elle n'est pas masquée.
