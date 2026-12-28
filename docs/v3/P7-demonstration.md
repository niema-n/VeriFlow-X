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
| 9–11 | opérateur | Importer la facture 3 en saisissant le fournisseur `Qualitex Industrie` (aucune proposition pour celle-ci) et l'ouvrir | Encadré « Les montants lus ne concordent pas » : TTC imprimé, TTC attendu, écart ; aucune correction automatique ; deux alertes liées au même écart (« HT + TVA » et « ventilation de TVA ») et le fournisseur non lu |
| 11–12 | opérateur | Smart Matching : facture #13, commande #7, livraison #8 (données existantes), « Enregistrer ce résultat » ; Tableau de bord → panneau Smart Matching ; puis clic sur le graphique des anomalies | Rapprochement sans approbation automatique, statistiques réelles, liste filtrée |

Ne pas lancer une réextraction **EasyOCR** en direct : environ une minute ou plus. Tesseract répond en quelques secondes.

## En cas de problème

- Si la lecture d'un document se comporte mal le jour même, revenir à la version précédente du moteur (même base) : `docker tag veriflowx-demo:p7-repli-soutenance veriflowx-demo:p7-20261226` puis `.\scripts\p7_demo.ps1 start`.
- Ne pas transmettre de photo de téléphone en direct : la lecture d'une photo pleine résolution prend environ deux minutes. L'importer avant, ou ne pas la montrer.
- La page ne répond pas : `.\scripts\p7_demo.ps1 status`, puis `start`.
- Retour à la démonstration stable : `.\scripts\p7_demo.ps1 rollback` puis http://127.0.0.1:18084/.
- Arrêt : `.\scripts\p7_demo.ps1 stop`. Ne jamais utiliser `down -v`.

La facture 1 a été régénérée le 27/12 (même gabarit et fournisseur, numéro `FA-2026/82180`), l'ancienne ayant déjà été importée ; les factures 2 et 3 viennent de la recette. Elles ont été vérifiées sur la même image : elles illustrent le fonctionnement, elles ne mesurent pas la qualité du moteur (voir le rapport P7).
