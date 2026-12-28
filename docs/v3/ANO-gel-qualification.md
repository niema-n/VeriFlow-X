# Centre des anomalies — gel et critères (ANO.FIN.06)

Rédigé avant d'écrire et d'exécuter le corpus de qualification. Gel : le commit qui ajoute ce document
(`anomaly_detection.py`, `anomaly_center_service.py`, `anomaly_rules.json` version 2026-12-28.2). Aucune modification
jusqu'à la fin de la qualification ; une seule exécution de `scripts/anomalies/qualification.py`, résultat conservé.

| n° | Critère | Seuil |
| --- | --- | --- |
| Q1 | Documents sains signalés (fausses alertes) | **0** |
| Q2 | Anomalies injectées détectées | ≥ 95 % |
| Q3 | Anomalies critiques injectées détectées | 100 % |
| Q4 | Seconde synchronisation sans doublon ni changement | oui |

Corpus : écrit après le gel, avec d'autres formats de numéros, fournisseurs, pièges et types de documents (dont des
PDF de commandes et de livraisons) que le corpus ayant servi aux corrections. Même auteur : ce n'est pas une
qualification par un tiers ni sur des documents réels.
