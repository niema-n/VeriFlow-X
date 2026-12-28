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

## Matrice

| # | Document | Ce qu'il éprouve | Capture |
|---|---|---|---|
| 1 | facture d'eau ou d'électricité | logo, bloc client sans libellé, taxes multiples, net à payer | iPhone, à plat |
| 2 | facture de téléphone ou internet, autre émetteur | références client, mentions légales, pied de page | iPhone, légère inclinaison |
| 3 | facture commerciale avec tableau d'articles | lignes, totaux, contours avec tableau interne | webcam |
| 4 | ticket ou petit format | résolution faible, structure sans colonnes | iPhone |
| 5 | facture en allemand ou en espagnol (à défaut : en anglais) | libellés et formats de nombres d'une autre langue | iPhone, ombre portée |
| 6 | facture dont le client est une société | ne pas confondre fournisseur et client | iPhone, fond chargé |

Périmètre : écriture latine (français, anglais, allemand, espagnol). L'arabe est HORS PÉRIMÈTRE : ne pas en photographier.
Couvert seulement si les documents le permettent : devises autres que MAD, PDF natif,
document de plusieurs pages. Ce qui n'est pas couvert reste **non mesuré** et le rapport le dit.

## Ce qu'il faut fournir

Six photos (une par ligne ci-dessus), prises avec l'appareil photo du téléphone, sans rognage ni filtre, déposées dans
`%LOCALAPPDATA%\VeriFlowX-P7\photos\recues\`, nommées `q1` à `q6`. Masquer au besoin les données personnelles sur le
papier avant la photo (pas sur l'image). Pour les lignes 3 et 6, l'essai webcam et l'essai iPhone en direct
(flux, coupure du Wi-Fi, verrouillage de l'écran, reprise) se font à la même occasion.
