# P7 — Matrice et critères de la qualification indépendante (Documents et Capture)

Fixés le 2026-12-28, avant toute lecture des documents de qualification. Toute modification après la première lecture
annule la qualification.

## Règles

- Moteur figé : commit et empreintes de `gel-qualification.json`.
- Documents jamais importés, jamais utilisés pour le développement, fournisseurs et clients différents entre eux.
- Aucun corpus historique scellé. Aucun document envoyé hors du poste.
- Après lecture, un document rejoint le développement : il ne peut plus qualifier une version ultérieure.
- La vérité attendue est relevée sur l'original par une personne, avant d'ouvrir le résultat.

## Critères (proposés, à approuver par l'autrice avant la première lecture)

| Critère | Seuil |
|---|---|
| Valeur fausse affirmée : numéro, date, HT, TVA, TTC, devise, fournisseur, client | **0** |
| Champs déterminables lus (couverture) | au moins 70 % |
| Champ absent du document affirmé quand même | 0 |
| Durée par document, machine sur secteur et sans autre charge lourde | médiane ≤ 30 s, P95 ≤ 90 s |
| Mémoire de pointe | ≤ 6 Go |

Une abstention n'est pas une réussite : elle compte contre la couverture.

## Les six documents (priorité au français)

Six factures réelles, jamais importées dans VeriFlow X, d'émetteurs différents, en français.

| Nom | Document | Comment le photographier |
|---|---|---|
| q1 | facture d'eau ou d'électricité | à plat, de face, lumière normale |
| q2 | facture de téléphone ou d'internet | légèrement de biais (inclinaison) |
| q3 | facture commerciale avec tableau d'articles | à plat, de face |
| q4 | ticket ou facture de petit format | de près, la feuille remplit l'image |
| q5 | facture avec remise ou plusieurs taux de TVA | avec votre ombre portée sur la moitié de la page |
| q6 | facture dont le client est une société | sur un fond chargé (nappe, bois veiné) |

Anglais, allemand et espagnol restent dans le périmètre mais **non mesurés** par cette recette. L'arabe est hors périmètre.

## Protocole

1. **Approuver les critères** ci-dessus, ou les modifier, avant toute photo lue.
2. **Photographier** avec l'appareil photo du téléphone : feuille entière avec un peu de fond autour, sans rognage,
   sans filtre, sans zoom, sans flash. Masquer au besoin les données personnelles sur le papier.
3. **Copier** les six fichiers dans `%LOCALAPPDATA%\VeriFlowX-P7\photos\recues\` (noms `q1` à `q6`).
4. **Remplir `verite.csv`** dans ce même dossier, à partir du papier et avant de voir un résultat. Écrire `absent`
   quand la valeur n'est pas imprimée.
5. **Lecture** : moteur figé, hors démonstration, sans import. Une seule passe ; aucune retouche du moteur ensuite.
6. **Verdict** par critère. Un échec reste un échec ; les documents rejoignent alors le développement.

## Essai en direct (environ 30 minutes, à faire ensemble)

Sur une pile de test séparée (port 18092), sans toucher à 18091. Le téléphone et le PC sur le même Wi-Fi privé.

| Essai | Réussi si |
|---|---|
| Webcam : une facture présentée à la main puis posée | une seule capture, contour sur la feuille |
| iPhone : appairage par QR code | vidéo affichée en moins de 20 s |
| iPhone : 10 minutes de flux | aucune image figée présentée comme active, aucun refus « trop de requêtes » |
| iPhone : écran verrouillé puis rouvert ; Wi-Fi coupé 30 s | reprise ou message clair, sans recharger le PC |
| Photo haute définition puis transmission | mention « pleine résolution », original téléchargeable |
| Même facture transmise deux fois | la seconde est signalée |
| Terminer l'appairage | le téléphone est déconnecté et le port fermé |
