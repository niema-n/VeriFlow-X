# Chantier technique — extraction avancée des tableaux de lignes (ouvert le 28/12/2026)

**Rattachement : lot Documents.** Distinct de Smart Matching, dont le moteur seul obtient 3 300/3 300 sur données
structurées (`scripts/p7/validation_moteur.py`). Statut : **ouvert, non commencé**.

## Objet

Factures, bons de commande et bons de livraison en PDF à texte natif : lire les lignes et les totaux quelle que soit la
formulation courante des en-têtes. Aujourd'hui la reconnaissance repose sur des listes d'intitulés
(`line_item_extraction_service.py`, `procurement_extraction_service.py`).

## Défauts ouverts

TAB-01 et 02 : qualification 3 (moteur gelé `4f78958`, 104 dossiers). TAB-03 : transféré du Centre des anomalies.

| id | Dossiers | Symptôme | Cause établie | Preuve |
| --- | --- | --- | --- | --- |
| TAB-01 | 17 | facture non lue (abstention) | en-tête « Stock code / Goods description / Qty / Price / Value » non reconnu ; l'intitulé fautif n'est pas isolé | `SM-qualification3-resultat.json` (`abstained: true`) |
| TAB-02 | 9 | dossier sain « à examiner » | totaux « Total amount » et « Montant total HT » non reconnus comme total HT : extraction « partielle » | même fichier ; contrôles `not_checkable` observés sur 3 dossiers, même signature sur les 9 |
| TAB-03 | — | pied de page d'un bon de livraison lu comme ligne d'article | non diagnostiquée (« Copie du transporteur ») | `tests/test_anomaly_center.py` (`note_pdf`) |

## Défauts déjà corrigés (à conserver par des tests)

| Origine | Cause | Correction |
| --- | --- | --- |
| qualification 1 | « Item ref » connu des commandes mais pas des factures | `524ee39` |
| qualification 2 | en-têtes trop rapprochés lus comme une cellule inconnue ; « Net price » absent ; « Net total » non reconnu (ligne vide ajoutée) | `6c42729` |

L'abstention sur un prix ambigu (« 12.345 » en devise à 3 décimales) est **voulue** : ce n'est pas un défaut.

## Constat de fond

Trois qualifications, trois séries d'intitulés nouveaux non reconnus (56, 58 puis 78 sur 104). Ajouter des mots un à un
ne garantit rien sur un document inconnu. Piste à évaluer, sans engagement : identifier les colonnes aussi par leur
contenu (nombres, arithmétique quantité × prix = montant, total = somme), l'intitulé n'étant qu'un indice, avec
abstention dès que deux lectures sont possibles.

## Critères de validation

1. **Non-régression** : suite serveur complète sans échec ; documents #7 à #10 aux mêmes résultats ; tests des
   défauts corrigés ci-dessus conservés.
2. **Diagnostic** (ne vaut pas qualification) : les corpus 1 à 3 rejoués, sans faux « cohérent ».
3. **Qualification** : corpus neuf, écrit après gel, de préférence des documents réels réunis par une autre personne.
   Critères inchangés : 0 faux « cohérent » (bloquant), statuts exacts ≥ 90 %, anomalies attendues ≥ 90 %, abstentions
   publiées et comptées, médiane ≤ 2 s par dossier. Une seule exécution officielle ; résultat conservé tel quel.
4. Tant que le point 3 n'est pas atteint, **SM.36 reste NO-GO**.

## Reprise FINAL.DOC (29/12/2026)

Corrections développées, moteur gelé A1.2-final/B1.2-final. Le statut « non commencé » ci-dessus décrit l'ouverture historique du chantier. Résultats et réserves actuels : [FINAL-DOC-documents.md](FINAL-DOC-documents.md). TAB-03 corrigé par critère d'article générique ; TAB-02 partiellement traité seulement pour le HT explicite. Le critère initial de suite serveur complète n'est pas déclaré atteint par une suite ciblée. Le protocole indépendant et les seuils d'origine sont conservés ; SM.36 reste NO-GO.
