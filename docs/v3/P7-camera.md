# P7 — Capture caméra et vidéo (CAM.01 à 20, 2026-12-27)

**Bilan : 8 GO, 11 GO avec réserve, 1 NO-GO (CAM.18, photos non fournies).** Les réserves viennent presque toutes du même point : **aucun essai sur une webcam ou un téléphone réels**. Tout ce qui suit a été exécuté avec une caméra simulée par Edge (vidéo synthétique) et un « téléphone » simulé par une seconde page sur le même ordinateur.

## Architecture

- **Aperçu en direct :** une image réduite (640 px) est analysée par `/captures/analyze`, une à la fois, au plus deux par seconde. Contour, qualité et stabilité sont affichés ; aucun OCR.
- **Téléphone :** passerelle séparée (`backend/app/mobile/`), **démarrée à la demande**. Côté réseau local elle ne sert que la page du téléphone et sa signalisation WebSocket, en HTTPS. La vidéo va directement du téléphone au navigateur (WebRTC, sans serveur STUN ni service extérieur). L'API, qui a authentifié la personne, gère les sessions sur le réseau Docker.
- **Appairage :** jeton aléatoire dans le fragment de l'adresse (jamais journalisé), 5 minutes pour scanner, 30 minutes au plus, un seul appareil, repris seulement par lui, une session par personne, rôle opérateur.
- **Transmission :** fichier `capture-<webcam|phone|mp4|image>-<date>.png` par le circuit d'import existant ; résultat OCR, anomalies et lien vers le document dans la page.

## Verdicts

| Id | Verdict | Fait, et réserve |
|---|---|---|
| CAM.01 Webcam | **GO avec réserve** | Choix de caméra, démarrage, arrêt, aperçu. Webcam physique non essayée |
| CAM.02 Téléphone | **GO avec réserve** | QR, WebSocket, WebRTC vérifiés en simulation (1920×1080). Réseau Wi-Fi réel non essayé |
| CAM.03 Caméra mobile | **GO avec réserve** | Caméra arrière demandée, bouton de bascule. Android, iOS et orientation non essayés ; risque connu : Safari peut refuser le WebSocket avec un certificat auto-signé |
| CAM.04 Contours | **GO** | Quadrilatère OpenCV affiché sur le flux |
| CAM.05 Qualité | **GO avec réserve** | Flou, sombre, surexposé, ombre, coupé, trop loin, incliné, avec consigne. Seuils d'ombre et de cadrage réglés sur images synthétiques |
| CAM.06 Stabilité | **GO** | 3 analyses, déplacement < 1,5 % de la diagonale (testé) |
| CAM.07 Automatique | **GO avec réserve** | Déclenche sur qualité et stabilité ; manuel conservé. Tremblement réel non éprouvé |
| CAM.08 Perspective | **GO avec réserve** | Redressement et agrandissement ×1,5 existants. L'original n'est gardé que par téléchargement, pas sur le serveur |
| CAM.09 OCR dynamique | **GO** | Progression, champs, anomalies sans bloquer la vidéo |
| CAM.10 Anti-doublons | **GO** | Empreinte d'image, avertissement avant renvoi, une analyse à la fois, plateau limité à 12, 8 captures automatiques |
| CAM.11 Sécurité | **GO avec réserve** | Tests : jeton, origine, expiration, isolation, rôles, côté public réduit à la page. Exposition sur réseau réel non essayée ; certificat auto-signé à accepter |
| CAM.12 Résilience | **GO avec réserve** | Refus, débranchement, reprise après rechargement, fin de session. Changement de réseau non essayé |
| CAM.13 Interface | **GO** | Clair, sombre, 820 et 390 px sans débordement |
| CAM.14 Compatibilité | **GO** | Parcours P4 (webcam, MP4, image, coins) 28/28 avec P5 |
| CAM.15 Intégration | **GO avec réserve** | Circuit documentaire existant ; la provenance n'est portée que par le nom du fichier et le lot |
| CAM.16 Performance | **GO avec réserve** | Mesures ci-dessous. Effet de la batterie non mesuré de façon contrôlée |
| CAM.17 Qualification | **GO avec réserve** | Nominal, refus, intrus, reprise. Tests physiques préparés, non exécutés |
| CAM.18 DOC.38 | **NO-GO** | Les six photos n'ont pas été fournies : rien n'a été qualifié |
| CAM.19 Non-régression | **GO** | Voir preuves |
| CAM.20 Livraison | **GO** | 18091, captures, rapport, sauvegarde restaurée, commit local |

## Preuves

Suite backend 1198 réussis, 0 échec (`test_mobile_pairing.py`, `test_capture_quality.py`) ; frontend 45/45 ; parcours capture 9/9 (dont 5 caméra) ; P4 et P5 28/28 ; P7 23/23 ; tableau de bord 10/10. Captures : `captures-camera/`.

## Mesures (PC sur secteur, simulation)

| Mesure | Valeur |
|---|---|
| Latence d'analyse de l'aperçu | médiane 45 ms, maximum 80 ms |
| Images par seconde | 4 à 5, qui est la cadence de la vidéo simulée, pas une limite mesurée |
| Vidéo du téléphone affichée | 1,7 à 2,6 s après le démarrage ; 2 ms de latence réseau sur la boucle locale |
| Lecture OCR d'une capture redressée | 35 à 37 s ; date et total lus, numéro et fournisseur non retenus |
| CPU de l'API | 0,2 % au repos, environ 10 % pendant l'analyse en direct |
| Mémoire | API 200 Mio, passerelle 53 Mio, worker 636 Mio |

Sur batterie, une analyse OCR d'une photo avait pris 278 s (lot précédent) : **brancher le PC**.

Défaut trouvé et corrigé pendant la qualification : WebRTC réduisait la vidéo du téléphone à 480×270 (24 DPI, illisible). La résolution est maintenant maintenue.

## Test physique à faire (15 minutes)

1. PC sur secteur, téléphone et PC sur le même Wi-Fi privé.
2. **Webcam :** Capture → Webcam → Activer ; présenter une facture ; vérifier contour, consignes (ombre, flou), capture automatique.
3. **Téléphone :** `.\scripts\p7_demo.ps1 phone` ; si Windows demande d'autoriser Docker sur le réseau **privé**, l'accepter ; Capture → Téléphone → Associer ; scanner ; accepter l'avertissement de certificat ; Démarrer.
4. Noter : modèle du téléphone, navigateur, connexion réussie ou non, résolution affichée, champs lus.
5. **Refermer :** `.\scripts\p7_demo.ps1 phone-stop`.

Ne pas utiliser ce mode sur un réseau public (université, salle de soutenance) sans essai préalable.
