# 03 — Capture caméra et vidéo : clôture avec réserves (28/12)

**Développement arrêté pour la soutenance. Le module n'est pas qualifié à 100 %.** Moteur OCR figé au commit `4553365`.

## Ce que le module fait

| Fonction | Vérifié sur |
|---|---|
| Webcam : choix de caméra, contour en direct, consignes de qualité, stabilité, capture automatique et manuelle | caméra **simulée** seulement |
| Téléphone associé par QR Code, vidéo directe (WebRTC), passerelle ouverte à la demande | simulation, et **iPhone réel** (appairage, vidéo, photo haute définition) |
| Import d'une vidéo MP4 ou d'une image, correction des quatre coins, redressement | tests navigateur |
| Transmission, lecture en arrière-plan, champs et anomalies dans la page, anti-doublon | tests navigateur et captures réelles |

## Résultats mesurés

- Tests : capture 10/10, P4 et P5 28/28, backend 1250 réussis, 0 échec.
- Photo haute définition d'une vraie facture (cas de développement) : numéro, date, total et devise justes ; fournisseur et client non lus ; 132 s.
- Images extraites de la vidéo (environ 97 DPI) : trop floues pour la plupart des champs.

## Ce qui reste ouvert

- Six documents physiques nouveaux à qualifier (CAM.18, DOC.38).
- Chiffres arabo-indiens : sortis du périmètre le 28/12 (ni GO, ni NO-GO).
- Identification du fournisseur et du client, latence.
- Webcam physique, réseaux et téléphones Android non essayés.

Liste complète : `BACKLOG-capture-apres-soutenance.md`.
