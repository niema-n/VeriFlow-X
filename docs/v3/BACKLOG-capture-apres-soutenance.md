# Backlog après soutenance — Capture et OCR

**Le module Capture n'est pas clôturé.** Sa qualification reprend après la soutenance.

## État figé

- **Moteur OCR figé temporairement** au commit `4553365` (chaîne P7.6) : étiquette locale `moteur-ocr-fige-4553365`, image `veriflowx-demo:p7-fige-4553365`.
- Le moteur P7 reste **expérimental** : son critère sur les valeurs fausses (P7.B1–B2) n'a pas été atteint.
- Aucun push.

## À faire par une personne, sans développement

- **Document #25 :** le numéro en base est faux (un « S » lu « 5 »). À corriger en revue humaine ou à rejeter ; ne pas l'approuver.

## Priorités nommées

| Sujet | Constat | Ce qu'il faut | Références |
|---|---|---|---|
| Chiffres arabo-indiens | **HORS PÉRIMÈTRE** (décision du 28/12 : ni GO, ni NO-GO ; aucun travail prévu) | — | CAP.OCR.07, CAM.FIX.11 |
| Fournisseur | non lu sur les captures réelles | développement, puis test sur documents nouveaux | CAP.OCR.11 |
| Client | bloc d'adresse sans libellé non reconnu | développement | CAP.OCR.12 |
| Latence | 132 s sur une photo haute définition, environ 5 Go | profilage et développement | CAP.OCR.20, CAM.FIX.19 |
| CAM.18, DOC.38 | non qualifiés | **6 documents physiques nouveaux**, jamais utilisés pour les corrections | CAP.OCR.26 |

## CAP.OCR (lot du 27-28/12) : 3 NO-GO et 8 réserves

| Id | Verdict | Manque |
|---|---|---|
| 07 | **HORS PÉRIMÈTRE** (décision du 28/12 : ni GO, ni NO-GO ; aucun travail prévu) | chiffres arabo-indiens |
| 12 | NO-GO | identification du client |
| 26 | NO-GO | qualification physique |
| 02 | Réserve | photo d'origine non conservée par le serveur : comparaison original/redressé impossible |
| 04 | Réserve | pas de correction adaptative d'ombre, d'éclairage ou de bruit |
| 09 | Réserve | pas de champ référence client, contrat, compteur |
| 11 | Réserve | raison sociale testée sur texte synthétique seulement |
| 15 | Réserve | une seule vraie facture de services, de développement |
| 18 | Réserve | « en cours / Réussi » corrigé, non exercé par un parcours dédié |
| 20 | Réserve | latence et mémoire |
| 21 | Réserve | ergonomie de Capture non réorganisée en profondeur, non validée par l'autrice |

## Réserves plus anciennes non résolues

| Lot | Ids | Objet |
|---|---|---|
| CAM.01–20 | 01, 02, 03, 07, 12, 17 | webcam, Wi-Fi, Android et iOS, tremblement réel, changement de réseau, recette physique |
| CAM.01–20 | 05, 08, 11, 15, 16 | seuils réglés sur images synthétiques, original non conservé, certificat et exposition réseau, provenance par nom de fichier, effet de la batterie |
| CAM.01–20 | **18 : NO-GO** | six photographies (DOC.38) |
| CAM.BUG | 02, 04, 07, 08 | vidéo sur iPhone, contours réels, certificat installé sur iPhone, capture sans interruption sur matériel |
| CAM.FIX | 03, 04, 05, 06, 08, 11, 15, 16, 19, 29, 30, 31 | original, contours (27 à 79 px), fonds, netteté et bruit, capture automatique, langues, extraction spatiale, factures de services, latence, organisation, flux iPhone, réserves matérielles |
| Demandes P7.5 (21) | 2, 4, 7, 8, 15, 16 | photo native sur iPhone (constatée depuis sur #25), chiffres arabo-indiens, fournisseur, services, refus de réextraction sans test dédié, ergonomie |
| Documents | DOC.38 | photos réelles |
| P7.B | voir la matrice de `P7-cloture-globale.md` | 27 exigences avec réserves |

## Limites connues à reprendre

- Un même écart de total peut produire deux alertes (« HT + TVA » et « ventilation de TVA »).
- La règle qui n'appelle pas EasyOCR sur les images de moins de 2000 px repose sur peu de cas (3 documents DEV, 2 captures).
- La relecture de zone n'a été éprouvée que sur une vraie photo et sur des documents synthétiques.

Détails : `P7-camera.md`, `P7-documents.md`, `VERIFLOW_X_ROADMAP_FINALE.md`.
