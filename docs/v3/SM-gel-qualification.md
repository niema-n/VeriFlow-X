# Smart Matching — gel du moteur et critères de qualification (SM.36)

Rédigé **avant** d'écrire et d'exécuter le corpus de qualification. Le commit qui contient ce document est le gel :
le moteur, les règles et les extractions ne sont plus modifiés pendant la qualification. Toute correction après une
exécution invalide celle-ci : elle doit être signalée et le résultat initial conservé.

## Périmètre gelé

- `backend/app/services/matching_*.py`, `backend/app/core/matching_rules.json` et `.py`
- services financiers centralisés (`money.py`, `business_rules.json`) et extractions A1/B1, non modifiés par ce lot

## Critères (fixés avant exécution)

| n° | Critère | Seuil |
| --- | --- | --- |
| C1 | Dossier « cohérent » alors qu'un autre résultat est attendu | **0** (bloquant) |
| C2 | Dossiers au statut attendu | ≥ 90 % |
| C3 | Dossiers portant l'anomalie attendue | ≥ 90 % |
| C4 | Abstentions | comptées et publiées ; elles comptent contre C2 |
| C5 | Temps médian par dossier (lecture des PDF et rapprochement) | ≤ 2 s |

## Indépendance

Le corpus de qualification emploie une graine, des fournisseurs, des articles, des devises (dont 0 et 3 décimales),
des formats de numéro et des tailles de dossier absents du corpus de développement. Il est néanmoins **écrit par le
même auteur que le moteur**, sur des PDF à texte natif générés par programme : ce n'est pas une qualification par un
tiers ni sur des documents réels d'entreprise.

## Second gel (après correction de l'extraction par le lot Documents)

La première exécution (moteur `d309eab`) reste le résultat officiel de ce gel-là : NO-GO, conservé tel quel dans
`SM-qualification-resultat.json`. Le lot Documents a ensuite modifié l'extraction des lignes de facture
(`524ee39`, fusionné ici) : le gel précédent ne décrit plus le produit.

Nouveau gel : le commit qui ajoute ce paragraphe (moteur de rapprochement inchangé, extraction A1 mise à jour).
Critères C1 à C5 **inchangés**. Nouveau corpus écrit après ce gel, sans lire les nouveaux motifs de reconnaissance
ni réutiliser les dossiers ayant orienté la correction : autres fournisseurs, articles, devises, graine et intitulés
de colonnes courants, choisis avant toute exécution. Une seule exécution officielle.

## Troisième gel et protocole (dernier lot de clôture)

Gel : le commit qui ajoute ce paragraphe. Il comprend l'extraction `6c42729` du lot Documents, l'écartement des seules
lignes entièrement vides et la précision propre aux prix unitaires. Plus aucune modification du moteur, des règles ni
des extractions jusqu'à la fin de la qualification.

**Critères (inchangés)** : C1 zéro faux « cohérent » (bloquant) ; C2 statuts exacts ≥ 90 % ; C3 anomalies attendues
≥ 90 % ; C4 abstentions publiées et comptées contre C2 ; C5 médiane ≤ 2 s par dossier.

**Protocole, fixé avant d'écrire le corpus** :

1. Une seule exécution officielle de `scripts/p7/qualification3_matching.py`. Résultat conservé tel quel, quel qu'il
   soit. Aucun dossier retiré, aucun attendu modifié après exécution, un plantage compte comme échec.
2. 104 dossiers : les 22 scénarios de base et les 4 ajoutés lors de la première qualification, 4 tirages chacun, avec
   les mêmes résultats attendus.
3. Corpus neuf : autre graine, autres fournisseurs et articles, devises absentes des deux corpus précédents (dont 0 et
   3 décimales), autres intitulés de colonnes courants, et des variations de mise en page non testées : séparateurs de
   milliers, colonne « unité », 2 à 8 lignes, positions de colonnes différentes.
4. Périmètre déclaré : PDF à texte natif, français et anglais, une page. L'abstention sur une valeur ambiguë est le
   comportement voulu et compte néanmoins comme un statut non exact.
5. Limites : corpus synthétique, écrit par l'auteur du moteur, qui connaît les causes des deux échecs précédents. Les
   motifs de reconnaissance de l'extraction n'ont pas été relus pour l'écrire.

**Validation séparée du moteur** (données structurées, sans PDF) : `scripts/p7/validation_moteur.py`.
