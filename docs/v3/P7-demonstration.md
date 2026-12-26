# VeriFlow X — Scénario de démonstration P7 (12 minutes)

Tout est local et fictif. Pile P7 : http://127.0.0.1:18091/ (moteur **expérimental**, badge affiché). Démonstration stable de repli : http://127.0.0.1:18084/.

## Avant la soutenance

1. Brancher le PC, désactiver la mise en veille, démarrer Docker Desktop. Fermer les autres piles Docker lourdes.
2. Démarrer : `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\p7_demo.ps1 start`
3. Comptes : `.\scripts\p6_demo.ps1 accounts` (mêmes comptes que la démo stable : `demo.operateur`, `demo.validateur`).
4. Factures à importer : `%LOCALAPPDATA%\VeriFlowX-P7\demo\factures-soutenance\`.
5. Ouvrir deux fenêtres : une normale (opérateur), une privée (validateur).

N'importez pas ces trois factures dans la pile P7 avant la soutenance : un second import créerait des doublons, signalés dans les anomalies.

## Déroulé

| Temps | Compte | Geste | Ce que l'on montre |
|---|---|---|---|
| 0–1 | opérateur | Tableau de bord | Badge « Moteur P7 expérimental », indicateurs réels |
| 1–3 | opérateur | Documents → choisir les factures 1 et 2 ensemble, attendre les propositions, ne rien saisir, Importer | Type et fournisseur proposés (`Rivage Distribution`, `Ateliers Fassi`), import multifournisseur, progression |
| 3–5 | opérateur | Ouvrir la facture 2 (scannée) → Champs extraits → « Voir sur le document » sur le total TTC | État de chaque champ, preuve surlignée, score natif |
| 5–6 | opérateur | Onglet Texte et provenance | Texte relu sans nouvel OCR, moteur, durées, export TXT |
| 6–8 | opérateur | Onglet Lignes → « Ouvrir la revue des lignes » → motif, corriger une désignation, Enregistrer | Valeur lue conservée, historique |
| 8–9 | validateur | Même facture, onglet Lignes → « Valider les lignes » | Séparation des tâches : l'auteur d'une correction ne valide pas |
| 9–11 | opérateur | Importer la facture 3 en saisissant le fournisseur `Qualitex Industrie` (aucune proposition pour celle-ci) et l'ouvrir | « HT + TVA différent du TTC » ; fournisseur non affirmé : le moteur s'abstient au lieu d'inventer |
| 11–12 | opérateur | Smart Matching : facture #13, commande #7, livraison #8 (données existantes), puis Anomalies | Rapprochement sans approbation automatique |

Ne pas lancer une réextraction **EasyOCR** en direct : environ une minute ou plus. Tesseract répond en quelques secondes.

## En cas de problème

- La page ne répond pas : `.\scripts\p7_demo.ps1 status`, puis `start`.
- Retour à la démonstration stable : `.\scripts\p7_demo.ps1 rollback` puis http://127.0.0.1:18084/.
- Arrêt : `.\scripts\p7_demo.ps1 stop`. Ne jamais utiliser `down -v`.

Les trois factures ont été choisies parmi celles de la recette et répétées sur la même image : elles illustrent le fonctionnement, elles ne mesurent pas la qualité du moteur (voir le rapport P7).
