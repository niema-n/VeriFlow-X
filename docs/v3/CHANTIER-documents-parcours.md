# Chantier Documents — six parcours navigateur non validés (transférés le 28/12/2026)

Origine : lot Centre des anomalies (ANO.FIN.07 et 08). Statut : **ouvert, non commencé**.

| id | Parcours | Constat | Comparé à la référence `12d9c91` |
| --- | --- | --- | --- |
| DOC-NAV-01 | P4 `p4.spec.ts` « documents : recherche, filtres, import PDF… » | la recherche attend un document unique du laboratoire d'origine ; données non recréées | échoue à l'identique |
| DOC-NAV-02 | P5 `p5.spec.ts` « approbation humaine » | l'approbation réussit ; la correction envoyée ensuite par le validateur est refusée ; **cause non diagnostiquée** | échoue à l'identique |
| DOC-NAV-03 | P5 « audit, état du système et export » | attend l'événement d'approbation du parcours précédent (enchaînement) | échoue à l'identique |
| DOC-NAV-04 | P7 `p7.spec.ts` « extraction historique » | suppose un document lu par l'ancien moteur | **non comparé** |
| DOC-NAV-05 | P7 « import : type et fournisseur proposés… » | proposition « Bon de commande » attendue et non affichée ; cause non diagnostiquée | **non comparé** |
| DOC-NAV-06 | P7 « panneau d'import : aperçu, état par fichier… » | état attendu non affiché pour un fichier ; cause non diagnostiquée | **non comparé** |

Observation annexe : la préparation P7 (`scripts/p7/prepare_e2e.py`) retrouve les documents par leur numéro tiré au hasard
avec des lettres ; l'OCR les confond parfois sur les scans et la préparation échoue.

## Critère de clôture

Chaque parcours réussit sur une pile isolée dont les données de départ sont créées par un script versionné, ou son
échec est expliqué par un défaut identifié. Aucun test assoupli pour obtenir un succès.

## Reprise FINAL.DOC (29/12/2026)

Les six parcours sont repris sur copie PostgreSQL avec préparation native versionnée et historique par ID, sans OCR de recherche. La recherche utilise des références distinctes et neuves. Les routes d'inspection et de réessai avaient été placées après un commentaire dans le relais ; elles sont rétablies sous les gardes existantes. Approbation et audit sont exécutés sans assouplissement de sécurité. Les anciens constats ci-dessus sont conservés comme historique ; verdicts actuels dans [FINAL-DOC-documents.md](FINAL-DOC-documents.md). Cela ne lève pas SM.CLOT.08 ni les réserves des autres parcours.
