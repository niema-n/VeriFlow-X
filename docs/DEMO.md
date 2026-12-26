# Scénario de démonstration (6 minutes)

Données exclusivement synthétiques, dans [demo/data/](../demo/data/). Aucune donnée réelle, aucun service externe.
Prérequis : pile Docker démarrée (voir le [README](../README.md#démarrage-docker)), interface sur http://127.0.0.1:18080/.

| Fichier | Contenu |
|---|---|
| `facture-nominale.pdf` | Facture F2026P0001 : HT 38,00 · TVA 7,60 · TTC 45,60 EUR. Lignes A-100 (250) et B-220 (200). |
| `facture-surfacturee.pdf` | Facture F2026P0002 : B-220 facturée 250 au lieu de 200 livrées. HT 40,00 · TVA 8,00 · TTC 48,00 EUR. |
| `bon-commande.pdf` | BC-2026-0142 : A-100 × 250, B-220 × 250. |
| `bon-livraison.pdf` | BL-2026-0077 : A-100 × 250, B-220 × 200 (livraison partielle). |
| `facture-nominale-150dpi.png` | Rendu image de la facture nominale, pour l'OCR. |

## Déroulé

| Durée | Étape | Action dans D1 | Résultat attendu | Capture |
|---|---|---|---|---|
| 0:30 | Cadrage | Ouvrir **Tableau de bord**. Lire le bandeau jaune. | « Mode local de démonstration : aucune authentification… un rapprochement cohérent n'est pas une approbation. » Voyant « API disponible ». | [01](demo/captures/01-tableau-de-bord.png) |
| 1:00 | Import | **Importer** : libellé fournisseur `Synthetix Fournitures` ; type Facture : les 2 PDF de facture ; type Bon de commande : `bon-commande.pdf` ; type Bon de livraison : `bon-livraison.pdf`. | Quatre lignes « Importé ». | |
| 1:00 | Facture nominale | Ouvrir la facture nominale. **Analyser et enregistrer les champs**, puis **Enregistrer les lignes extraites**. | Extraction complète, HT + TVA = TTC « Oui », 2 lignes enregistrées, **Décision financière : en attente**. Chaque ligne a sa source. | [02](demo/captures/02-facture-nominale.png) |
| 1:00 | OCR incertain | Importer `facture-nominale-150dpi.png` en Facture, l'ouvrir, **Analyser et enregistrer**. | Bandeau « Lecture par OCR ». Numéro, fournisseur et client : **Non lu (abstention)**. Montants et date lus. « Lignes non extraites pour ce format ». **Revue humaine requise**. | [04](demo/captures/04-image-ocr-abstentions-revue.png) |
| 1:00 | Correction humaine | Sur cette facture image : **Corriger un champ**, champ *Fournisseur*, valeur `Synthetix Fournitures P2`, motif `relu sur le document original`. | « Correction enregistrée… ce n'est pas une approbation ». Le fournisseur apparaît. La revue reste requise tant que numéro et client manquent. | [05](demo/captures/05-correction-humaine.png) |
| 1:00 | Rapprochement nominal | **Rapprochement** : facture nominale + bon de commande + bon de livraison, **Lancer le rapprochement**. | « Cohérent — aucun écart détecté ». `financial_approval = false`, `automatic_decision = null`, « Aucune (prévisualisation) ». | [06](demo/captures/06-rapprochement-coherent.png) |
| 0:30 | Rapprochement surfacturé | Même dossier avec la facture surfacturée (importée comme la première). | « Écarts démontrés » : ligne B-220, « Quantité facturée supérieure à la quantité livrée » (250 facturées, 200 livrées, écart 50). Jamais « approuvé ». | [07](demo/captures/07-rapprochement-ecart-demontre.png) |

## Message de clôture (à dire, 30 secondes)

- Le système **s'abstient** plutôt que d'inventer : un champ OCR douteux reste vide et l'humain le corrige avec un motif.
- **Aucune décision financière automatique** : un rapprochement cohérent n'est pas une approbation, et D1 n'expose ni approbation ni rejet.
- Limites assumées : lignes d'articles sur PDF à texte natif seulement, OCR lent (20 à 40 s par image) et peu fiable sur les
  numéros, aucune authentification. Ce n'est **pas** une application prête pour la production.

## Rejouer automatiquement

```powershell
& "$env:LOCALAPPDATA\VeriFlowX\venv\Scripts\python.exe" -B frontend\e2e_parcours.py --url http://127.0.0.1:18080 --pdf demo\data --raster demo\data --sortie "$env:TEMP\e2e-demo"
```

Le script pilote Edge sans interface et doit afficher 13 étapes sans échec ni erreur navigateur. Il importe de nouveaux
documents synthétiques à chaque exécution.

## Origine des captures

Les huit captures de [docs/demo/captures/](demo/captures/) proviennent de ce script, exécuté le 2026-12-18 sur la pile Docker
(PostgreSQL isolé, OCR EasyOCR réel). Le rapport d'exécution est [rapport-e2e.json](demo/captures/rapport-e2e.json).
Aucune n'est retouchée ni simulée.
