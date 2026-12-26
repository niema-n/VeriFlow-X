# Backlog VeriFlow X

## OCR-01 — Extraction OCR des numéros et parties (reporté après 3E-D4-D)

**Constat (3E-D4-D, factures synthétiques PNG, JPG et PDF scanné).** `recognize_image` appelle EasyOCR avec
`detail=0, paragraph=True`. Le regroupement en paragraphes fusionne les libellés « Fournisseur », « Client »
et « Total HT » : les montants, la date et la devise sont exacts, mais le numéro, le fournisseur et le client
sont absents et la facture part en revue.

**Alternatives évaluées puis écartées :**

| Mode | Montants, date, devise | Numéro | Fournisseur / client | Revue requise |
|---|---|---|---|---|
| Paragraphes (actuel) | exacts | absent | absents | oui |
| Boîtes (`paragraph=False`) | exacts | exact sur le PDF, **faux sur PNG/JPG** (« 4 » lu « A ») | exacts | **non** |
| Lignes reconstruites | exacts | même erreur que les boîtes | absents | oui |

Le mode boîtes ferait accepter un numéro de facture faux sans revue. Sur les documents historiques,
il fait aussi perdre le numéro du JPG. Décision : comportement actuel conservé, sans modification du
code OCR.

**Exigences de l'amélioration :**
- Reconstruction géométrique des lignes et des couples libellé/valeur.
- Conservation des coordonnées et des scores de confiance de chaque valeur extraite.
- Vérification des identifiants et des valeurs ambiguës (confusions 4/A, 0/O, 1/l…).
- Revue humaine obligatoire tant que la fiabilité d'un champ n'est pas démontrée.
- Évaluation sur un corpus annoté, avec des tests de non-régression par format (PDF, JPG, PNG).

**Contraintes :** EasyOCR est conservé et YOLO n'est pas introduit.

**Référence :** comparaison reproductible `comparer-ocr-3ed4d.py` du laboratoire 3E-D4-D
(résultats `ocr-comparaison-3ed4d.json`).
