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

## Correctifs après le premier essai iPhone (CAM.BUG.01 à 10, 2026-12-27)

Essai réel par l'utilisatrice sur iPhone et Safari : « Trop de requêtes coûteuses », écran noir et interruptions, contour parfois posé sur un tableau, consignes contradictoires.

**Causes racines.** L'aperçu (environ 120 requêtes par minute) et la signalisation (60 par minute) étaient comptés avec les opérations coûteuses, limitées à 60 par minute et par compte : 333 refus dans les journaux. Quand la réponse WebRTC était refusée, la page détruisait la liaison et recommençait : écran noir. Les parcours simulés étaient trop courts pour atteindre la limite.

| Id | Correction | Verdict |
|---|---|---|
| BUG.01 | `/captures/preview` distinct ; limites propres par session (aperçu 180/min, signalisation 90/min, double par compte), deux aperçus simultanés au plus, recul côté client. La limite des opérations lourdes est inchangée | **GO** |
| BUG.02 | La vidéo ne dépend plus des analyses ; une réponse refusée est retentée sans détruire la liaison ; reprise après veille ou écran verrouillé | **GO avec réserve** (à confirmer sur iPhone) |
| BUG.03 | « Connecté » exige signalisation, liaison et images ; après 2 s sans image : « Image figée », contour retiré, capture refusée | **GO** (simulé) |
| BUG.04 | Nouveau détecteur de feuille : zone claire et arêtes, contraste exigé de part et d'autre des bords, sinon abstention. 9 situations synthétiques et tableau interne testés | **GO avec réserve** (images synthétiques) |
| BUG.05 | Une seule consigne, par priorité ; « document coupé » supprime « rapprochez-vous » | **GO** |
| BUG.06 | Images/s mesurées sur les trames reçues, analyses/s, latence, paire réseau désignée | **GO** |
| BUG.07 | Autorité locale conservée, limitée aux adresses privées, certificat serveur de 397 jours, empreinte affichée | **GO avec réserve** (non installée sur iPhone) |
| BUG.08 | Capture automatique, manuelle, redressement et OCR avec vidéo continue | **GO avec réserve** (simulé) |
| BUG.09 | Voir ci-dessous | **GO** (simulé) |
| BUG.10 | 18091 déployé, documentation, sauvegarde, commit local | **GO** |

**Flux continu (11 minutes, « téléphone » simulé).** Second passage : 946 analyses, 0 refus 429 (navigateur et API), 0 échantillon figé ou déconnecté sur 66, mémoire stable (navigateur 9 à 10 Mo, API 228 à 231 Mio, passerelle 53 Mio). Premier passage : 956 analyses, 0 refus, mais 1 échantillon signalé sans détail enregistré ; il ne s'est pas reproduit, sa nature n'est pas établie.

**Non-régression :** backend 1214 réussis, 0 échec ; frontend 48/48 ; capture 10/10 ; P4 et P5 28/28 ; P7 23/23 ; tableau de bord 10/10.

CAM.18 et DOC.38 restent ouverts. Les verdicts CAM.01 à 03 et 07 restent « avec réserve » jusqu'à la nouvelle recette iPhone.

## Recette iPhone (à faire par l'utilisatrice)

1. PC sur secteur ; iPhone et PC sur le même Wi-Fi privé ; page Capture rechargée (Ctrl+F5).
2. `.\scripts\p7_demo.ps1 phone`, puis Capture → Téléphone → Associer un téléphone.
3. **Certificat (recommandé, une fois) :** ouvrir dans Safari l'adresse « …/ca.cer » affichée ; Réglages → « Profil téléchargé » → Installer ; puis Réglages → Général → Informations → Réglages des certificats → activer « VeriFlow X ». Comparer l'empreinte avec celle de l'ordinateur (Réglages → Général → VPN et gestion de l'appareil → profil → Plus de détails → certificat).
4. Scanner le QR Code, Démarrer la caméra, poser une facture sur un fond sombre.
5. Vérifier : vidéo continue pendant 10 minutes, aucun message « trop de requêtes », contour sur la feuille, consignes, résolution reçue, capture automatique, résultat OCR. Verrouiller puis rouvrir le téléphone.
6. `.\scripts\p7_demo.ps1 phone-stop`.
7. **Après la soutenance :** supprimer le profil sur l'iPhone. La clé de l'autorité reste sur ce PC (volume `veriflowx-p7_mobile_certs`) ; `docker volume rm veriflowx-p7_mobile_certs` la détruit.

## Corrections après les essais physiques (CAM.FIX.01 à 36, 2026-12-27)

**Bilan : 20 GO, 15 GO avec réserve, 1 NO-GO (CAM.FIX.11, arabe).** Aucun essai physique n'a été refait depuis ces corrections.

### Diagnostic des deux échecs (images de développement, hors dépôt car elles contiennent des données personnelles)

| Cause | Mesure |
|---|---|
| Vidéo limitée à 1080×1920 : environ 100 DPI sur la feuille | principale limite restante |
| Inversion des zones sombres sur un fond à motifs : page détruite | 0 caractère lu sur l'image non redressée |
| « Facture Eau N° » non reconnu, « Sous total TTC » pris pour un hors taxes | factures fictives de services |
| 70,7 s : 5 s de Tesseract, le reste par le repli EasyOCR, sans résultat | chronométrage enregistré |
| « Cher(e)s Client(e)s » : « (e)s » affirmé comme client | valeur fausse, corrigée |

| Sur les deux images | Chaîne avant | Seconde lecture « épars » | EasyOCR |
|---|---|---|---|
| Repères imprimés retrouvés, image redressée n° 1 (sur 10) | 5 | 6 | 6 (55 s) |
| Image n° 2, redressée | 5 | 5 à 9 selon la préparation | 6 (24 s) |
| Champs extraits, image n° 1 / n° 2 | 0 / 0 | **0 / 0** | 0 / 0 |

**Ces deux captures restent illisibles pour l'extraction.** Sur la seconde, un numéro et une date mal lus sont retenus, pas affirmés. La correction attendue est la photo pleine résolution, non essayée sur iPhone.

### Verdicts

| Id | Verdict | Fait, et réserve |
|---|---|---|
| 01 | GO | Résolution de l'image native affichée, distincte du flux et des DPI estimés |
| 02 | Réserve | Photo pleine résolution depuis le téléphone. Non essayée sur iPhone |
| 03 | Réserve | Octets d'origine transmis à l'ordinateur ; l'original n'est conservé que par téléchargement |
| 04 | Réserve | Feuille préférée au tableau ; sur une photo réelle à fond chargé, coins à 27 à 79 px près |
| 05 | Réserve | Fonds synthétiques variés seulement |
| 06 | Réserve | Netteté et agrandissement ; aucun gain démontré pour le bruit ou le contraste |
| 07 | GO | Natif, estimé (hypothèse A4) et interpolé distingués |
| 08 | Réserve | Parcours simulés |
| 09 | GO | Diagnostic ci-dessus |
| 10 | GO | Original, redressé et préparations comparés |
| 11 | **NO-GO** | Français et anglais installés ; **arabe absent** des deux moteurs (téléchargement non fait sans votre accord) |
| 12 | GO | Segmentations 3, 4, 6, 11, échelles, éclairage, canal couleur mesurés |
| 13 | GO | EasyOCR évalué : pas meilleur et 4 à 10 fois plus lent ; moteur principal inchangé |
| 14 | GO | Seconde lecture Tesseract seulement si elle peut être utile ; contradiction = abstention |
| 15 | Réserve | Aucun champ gagné sur les deux images réelles |
| 16 | Réserve | Eau, électricité, télécom sur PDF fictifs ; photos réelles et arabe non couverts |
| 17 | GO | MAD, DH, Dhs, dirhams, درهم ; dirhams des Émirats exclus |
| 18 | Réserve | Référence, échéance, sous total TTC distingués ; les « autres taxes » n'ont pas de champ propre |
| 19 | Réserve | Corpus de 30 documents : 214 s au lieu de 175 s ; EasyOCR tourne encore si la lecture reste insuffisante |
| 20 | GO | Chaque tentative enregistrée : moteur, motif, score, caractères |
| 21 | GO | Fournisseur facultatif **dans Capture** (l'import Documents est inchangé) |
| 22 | Réserve | Nom lu proposé par le panneau fournisseur du document ; enchaînement non rejoué de bout en bout |
| 23–27 | GO | Confirmation, progression, lien, trois indicateurs distincts, invitation à reprendre |
| 28 | GO | Bouton désactivé après envoi, avertissement d'image ressemblante |
| 29 | Réserve | Ajouts intégrés ; la page n'a pas été réorganisée en profondeur |
| 30 | Réserve | Flux, limites et certificat vérifiés en simulation |
| 31 | Réserve | Les réserves matérielles restent ; CAM.18 reste NO-GO |
| 32 | GO | Recette ci-dessous |
| 33 | Réserve | Les deux images sont du développement et exclues ; le moteur sera figé au début de la recette |
| 34–36 | GO | Voir preuves |

**Preuves :** backend 1219 réussis, 0 échec ; corpus de non-régression de 30 documents : 190 champs exacts, 47 abstentions, 0 faux, **aucun champ différent** d'avant ; capture 10/10 (moteur P7 ; capture simulée lue 8/8 en 4 s) ; P4 et P5 28/28 ; P7 23/23 ; tableau de bord 10/10. Un test P4 a été adapté : il exigeait un fournisseur obligatoire. Le corpus EVAL scellé n'a pas été lu.

### Recette physique unique (DOC.38 et CAM.18)

1. Réunir **6 documents réels différents, jamais photographiés** pour ce projet (pas les deux déjà utilisés) : eau, électricité, télécom, commerciale.
2. Me prévenir avant : je fige le moteur et ses critères.
3. Pour chacun, feuille à plat, fond uni sombre, sans ombre : **« Photo haute définition »** sur le téléphone, puis redresser et transmettre.
4. Ne rien corriger ; me donner les valeurs imprimées de chaque document (numéro, date, fournisseur, TTC).
5. Je mesure champs exacts, erreurs, abstentions et durée. Aucun GO sans cette mesure.

## Arabe et résolution native (2026-12-27, après accord de l'autrice)

`ara.traineddata` officiel, empreinte vérifiée (`docker/tessdata/README.md`), copié dans l'image. La lecture arabe ne se lance **que** si la lecture française et anglaise reste insuffisante, et n'est gardée que si la page contient réellement de l'arabe.

Factures **fictives** rendues en image (4 champs : numéro, date, TTC, devise) :

| Cas | Sans arabe | Avec arabe |
|---|---|---|
| Français | 4/4, 1,2 s | 4/4, 1,0 s |
| Anglais | 4/4, 0,8 s | 4/4, 0,9 s |
| Arabe, chiffres occidentaux | 0/4, 40 s | **4/4, 3,1 s** |
| Arabe, chiffres arabes (٠١٢…) | 0/4, 21 s | **1/4, 19 s** |
| Bilingue français-arabe | 4/4, 1,0 s | 4/4, 0,6 s |
| Pic de mémoire | 4 939 Mo | 4 993 Mo |

Aucune valeur fausse. Les chiffres arabes-indiens restent mal reconnus par ce modèle : non fiables, les champs sont laissés vides. Aucune photo réelle en arabe n'a été testée.

**Résolution.** La photo haute définition est enregistrée à sa taille native. La première lecture la réduit à 2 400 px de grand côté (réglage validé) ; la seconde lecture, lancée si la première est insuffisante, la prend sans réduction jusqu'à 4 200 px (testé sur 3024×4032). La taille donnée au moteur est enregistrée avec chaque exécution (`input_size`). Non vérifié avec une photo d'iPhone.

### Mise à jour des verdicts : 22 GO, 14 GO avec réserve, 0 NO-GO

| Id | Nouveau verdict | Preuve ou motif |
|---|---|---|
| 11 | **Réserve** (était NO-GO) | Arabe à chiffres occidentaux et bilingue lus ; chiffres arabes-indiens et photos réelles non |
| 17 | GO | « درهم » et « د.م » reconnus par l'extraction et le contrôle de devise |
| 22 | **GO** | Bout en bout dans le navigateur : fournisseur non saisi, nom lu proposé, confirmé avec motif |
| 33 | **GO** | Moteur et modèle figés : `gel-recette-physique.json` |
| 02, 03, 04, 05, 06, 08, 15, 16, 18, 19, 29, 30, 31 | Réserve maintenue | La plupart exigent un essai physique ; 18 (champ « autres taxes ») et 29 (réorganisation de la page) n'ont pas été développés |

**Preuves :** backend 1224 réussis, 0 échec ; 30 documents de non-régression : **aucun champ différent**, 214 s avant l'arabe, 234 s après (175 s avant la seconde lecture) ; capture 10/10 ; P4 et P5 28/28 ; P7 23/23 ; tableau de bord 10/10. CAM.18 et DOC.38 restent ouverts.

## Échecs sur les captures réelles (2026-12-27, chaîne P7.5)

Cas de diagnostic et de non-régression seulement, jamais une preuve de généralisation. Les images, personnelles, restent hors du dépôt.

### Cause racine, étape par étape

| Étape | Constat (#22, #23, #24) |
|---|---|
| Acquisition | Images extraites de la **vidéo**. Aucune photo haute définition n'a été envoyée (aucun appel dans les journaux) |
| Résolution | Vidéo 1080×1920 → feuille d'environ 805×1110 (**≈ 97 DPI**) → ×1,5 par interpolation = 1208×1665 → 1741×2400 pour l'OCR. Les deux agrandissements n'ajoutent aucun détail (déduit du facteur 1,5 ; la taille de l'image vidéo n'est pas enregistrée) |
| Redressement | #23 transmis sans redressement ; #24 coupé à droite |
| Prétraitement | Inversion des aplats destructrice sur fond à motifs (#23) ; case verte « Net à payer » mal lue en page entière |
| Lignes | « Net à » et « payer » rangés sur deux lignes à cause d'un petit signe isolé |
| OCR | Numéro et date en gris pâle : illisibles ou faux à cette résolution |
| Validation | Total seul sans HT ni TVA : retenu, faute de recoupement |
| Langues | La lecture arabe **a** tourné ; l'écran montrait les langues de la lecture retenue |

### Préparations comparées (repères imprimés retrouvés sur 11)

Image originale en gris : 2 à 6. Agrandie à 3200 px (psm 4, 6, 11) : 4 à 9. Seuil d'Otsu ou adaptatif : 4 à 7. Canal le plus clair : 6 à 7. Découpage en bandes : 3 à 8. Aucune variante n'est la meilleure partout. La **case colorée lue seule** donne « 116,30 » exactement sur les trois images : c'est la seule technique ajoutée pour cela.

### Corrections, génériques

Aplats colorés relus seuls ; fragments de ligne recollés ; texte sans chiffre écarté des montants ; champ **autres taxes** avec sa preuve ; montant des impayés distingué ; total sans HT ni TVA retenu seulement s'il est imprimé **à deux endroits** et égal à **un montant imprimé + les autres taxes** ; EasyOCR non lancé quand le score Tesseract est entre 0,50 et 0,80 (il n'y a rien gagné sur 3 documents DEV et 3 captures : **preuve limitée**) ; « Fournisseur à confirmer » traité comme un état (listes de choix, classements, fiche) sans modifier les documents ; pas de réextraction pendant un traitement.

### Résultat

| Capture | Avant | Après |
|---|---|---|
| #24 (copie, hors base) | 0/8, 99 s | **total 116,30**, 20 s |
| #22 | 0/8, 71 s | 0/8, 24 s (autres taxes lues) |
| #23 redressée | 0/8 | devise, 18 s ; numéro et date mal lus, retenus |
| #23 brute | 0/8 | 0/8, 67 s |

**Non atteint :** numéro, date et fournisseur ne sont lus sur aucune de ces images. **Chiffres arabo-indiens : NO-GO** (0 valeur exacte sur 5 quelles que soient l'échelle et la segmentation ; il faudrait un autre modèle).

### Verdicts des 21 demandes : 15 GO, 6 avec réserve

GO : 1, 3, 5, 6, 9, 10, 11, 12, 13, 14, 17, 18, 19, 20, 21. Réserve : **2** (photo haute définition jamais essayée sur iPhone), **4** (chiffres arabo-indiens), **7** (numéro, date, fournisseur non extraits des captures), **8** (factures de services validées sur PDF fictifs seulement), **15** (refus de réextraction sans test dédié), **16** (étapes et avertissements ajoutés ; ergonomie à valider par vous).

### Les 14 réserves, une par une (CAM.FIX)

| Id | Verdict | Preuve ou manque |
|---|---|---|
| 02 photo native | Réserve | Aucune photo haute définition reçue à ce jour |
| 03 original préservé | Réserve | Conservé par téléchargement seulement |
| 04 contours | Réserve | 27 à 79 px d'erreur sur une photo à fond chargé |
| 05 fonds complexes | Réserve | Scènes synthétiques |
| 06 netteté, contraste, bruit | Réserve | Matrice mesurée ; aucun prétraitement dominant |
| 08 capture automatique | Réserve | Simulation |
| 11 langues | Réserve | Chiffres arabo-indiens |
| 15 extraction spatiale | Réserve | Total désormais extrait sur #24 ; numéro et date non |
| 16 factures de services | Réserve | PDF fictifs |
| 18 distinctions financières | **GO** | Autres taxes, impayés, sous total TTC, échéance |
| 19 latence | Réserve | 99 → 20 s sur #24 ; une image brute reste à 67 s |
| 29 organisation | Réserve | Validation visuelle en attente |
| 30 flux iPhone | Réserve | Essai réel à refaire |
| 31 réserves CAM | Réserve | CAM.18 et DOC.38 ouverts |

**Preuves :** backend 1227 réussis, 0 échec ; 30 documents de non-régression, **aucun champ différent** (190 exacts, 0 faux ; 223 s contre 175 s à l'origine) ; capture 10/10 ; P4 et P5 28/28 ; P7 23/23 ; tableau de bord 10/10 après adaptation d'un test qui choisissait « Fournisseur à confirmer » dans le filtre. Moteur figé à nouveau : `gel-recette-physique.json` (P7.5).

## Correction OCR sur documents physiques (CAP.OCR.01 à 27, 2026-12-27/28, chaîne P7.6)

**Bilan : 16 GO, 8 GO avec réserve, 3 NO-GO** (07 chiffres arabo-indiens, 12 identification du client, 26 qualification physique). #22 à #25 sont des cas de **développement**, pas une preuve de généralisation.

### Audit (#22 à #25 et exécution EasyOCR #36)

- #22 à #24 : images extraites de la vidéo (feuille à environ 97 DPI). **#25 : première photo haute définition**, arrivée à 2663×3644 jusqu'au moteur.
- **#25 a enregistré un numéro faux** : `16358568245Y` au lieu de `1635856824SY` (« S » lu « 5 »), accepté parce que seuls O, I et l étaient contrôlés. La valeur reste en base : à corriger par une personne.
- La règle qui sautait EasyOCR (ajoutée en P7.5) aurait été nuisible sur photo : elle ne vaut plus que pour les images de moins de 2000 px.
- #36 : EasyOCR à **1800 px** (et non 1600), 55 s ; il lisait le numéro, la date et « Net à payer ».

### Résolution, netteté, moteurs

| Image | Taille | Netteté (laplacien, à 1600 px) |
|---|---|---|
| #25 photo HD | 2663×3644 | 524 |
| #24, #22 (vidéo) | 1208×1665, 1287×1824 | 124, 155 |

| #25, 14 lignes imprimées retranscrites | Lignes exactes | CER | WER |
|---|---|---|---|
| Tesseract, 1754×2400 | 9 | 0,110 | 0,155 |
| Tesseract épars, pleine taille | 9 | 0,082 | 0,141 |
| Tesseract avec arabe | 10 | 0,058 | 0,127 |
| EasyOCR, 1315×1800 | 12 | 0,023 | 0,056 |

Sur les 30 documents synthétiques, l'ordre s'inverse : Tesseract 190 champs exacts (CER 0,041, médiane 0,85 s, 482 Mo), EasyOCR 114 (CER 0,089, médiane 13,6 s, 2,7 Go).

EasyOCR selon la résolution (repères sur 11, #25, PC branché) : 1200 px : 9, 49 s, 1,5 Go ; 1800 px : 8, 59 s, 2,5 Go ; 2400 px : 8, 80 s, 3,9 Go. Monter la résolution n'apporte rien : 1800 px est conservé.

La netteté et l'exposition ont été mesurées sur les images transmises ; la photo d'origine non redressée n'est pas conservée par le serveur.

### Corrections, génériques

Relecture de la seule zone à pleine résolution pour un numéro mêlant lettres et chiffres confondables ou une date douteuse, avec abstention en cas de désaccord ; dates expliquées par leur libellé (période, échéance) ; montant suivi d'un débris ; « Dhs » en toute casse ; symbole de devise isolé ignoré ; raison sociale de mention légale (lue avec confiance ≥ 0,85) ; total à payer corroboré ; libellés d'état « Illisible ou non fiable » et « Non applicable » ; mention correcte pendant une réextraction ; téléchargement de l'original facultatif et décoché.

### Avant et après

| #25 | Avant (P7.5, en base) | Après (P7.6, lecture sans écriture, version déployée) |
|---|---|---|
| Numéro | `16358568245Y` **faux** | `1635856824SY` juste |
| Date | retenue | 08/11/2026 juste |
| Total à payer | absent | 116,30 juste |
| Devise | absente | MAD juste |
| Durée | 21 s | **132 s** (chargement du modèle compris) |

#24 : total et devise en 25 s. Fournisseur et client : non lus sur aucune capture. HT et TVA : non imprimés, donc vides.

### Verdicts individuels

| Id | Verdict | Preuve ou manque |
|---|---|---|
| 01 audit | GO | ci-dessus |
| 02 comparaison d'images | Réserve | photo d'origine non conservée par le serveur |
| 03 résolution EasyOCR | GO | 3 résolutions (une seule photo), lecture de zone à pleine résolution |
| 04 prétraitements | Réserve | variantes mesurées ; pas de correction adaptative d'ombre ou de bruit ajoutée |
| 05 comparaison des moteurs | GO | tableaux ci-dessus |
| 06 sélection par champ | GO | numéro récupéré, aucune régression |
| 07 langues, chiffres arabo-indiens | **NO-GO** | 0 valeur sur 5 ; aucun gain, autre modèle nécessaire |
| 08 libellé-valeur, lignes | GO | débris et lignes coupées |
| 09 identifiants | Réserve | jamais confondus avec le numéro ; pas de champ « référence client », « contrat », « compteur » |
| 10 dates | GO | période, échéance, date de facture |
| 11 fournisseur | Réserve | mention légale testée sur texte synthétique ; non lu sur les captures |
| 12 client | **NO-GO** | un bloc d'adresse sans libellé n'est pas reconnu |
| 13 devises | GO | |
| 14 montants et taxes | GO | |
| 15 types de factures | Réserve | une vraie facture d'eau (développement) et des fictives |
| 16 états des champs | GO | |
| 17 preuves | GO | zones de #25 découpées : elles désignent les bonnes valeurs |
| 18 « en cours / Réussi » | Réserve | corrigé, non exercé par un parcours dédié |
| 19 métadonnées | GO | EasyOCR enregistre aussi tailles et langues |
| 20 latence, mémoire | Réserve | 132 s et environ 5 Go sur photo HD |
| 21 ergonomie | Réserve | étapes et avertissements ; pas de réorganisation profonde |
| 22 transmission et téléchargement | GO | parcours P4 et capture |
| 23 réserves | GO | ci-dessous |
| 24 non-régression | GO | ci-dessous |
| 25 gel | GO | `gel-recette-physique.json` (P7.6) |
| 26 CAM.18 et DOC.38 | **NO-GO** | 6 documents physiques nouveaux nécessaires |
| 27 livraison | GO | |

**13 réserves précédentes :** 02 (photo native) passe en **GO** : #25 est arrivée à 2663×3644 jusqu'au moteur. Restent en réserve : 03 original conservé par téléchargement seul ; 04 contours ; 05 fonds ; 06 netteté et bruit ; 08 capture automatique ; 11 chiffres arabo-indiens ; 15 fournisseur et client non extraits ; 16 un seul cas réel ; 19 latence ; 29 ergonomie ; 30 flux iPhone sur la durée ; 31 CAM.18 et DOC.38.

**Preuves :** backend 1250 réussis, 0 échec (puis 24 tests ciblés après ajout d'un test) ; 30 documents : 190 exacts, 47 abstentions, 0 faux, **aucun champ différent** ; 96 images DEV (Tesseract) : identiques avant et après, 0 faux ; capture 10/10 ; P4 et P5 28/28 ; P7 23/23 ; tableau de bord 10/10 ; données de 18091 identiques avant et après déploiement.
