# P7 — Clôture des réserves Documents et Capture (travail après la version de soutenance)

Branche `dev/cloture-documents-capture`, à partir de la version figée `4553365`. Rien n'est déployé sur 18084 ni sur 18091,
rien n'est poussé.

**Les modules Documents et Capture ne sont pas clôturés à 100 %.** Plusieurs points exigent des essais physiques et des
documents réels nouveaux ; les chiffres arabo-indiens restent en NO-GO.

## 1. Ce qui a changé

| Sujet | Changement |
|---|---|
| Client sans libellé | bloc « nom puis adresse », avec sa zone ; abstention si plusieurs candidats ou si l'émetteur n'est pas identifiable |
| Fournisseur sans libellé | raison sociale corroborée (domaine, siège ou capital, en-tête et pied) ; site web affiché comme indice, jamais enregistré |
| Erreur corrigée | un client société pouvait être affiché comme fournisseur (règle antérieure, présente dans `4553365`) |
| Photos à éclairage inégal | le retrait des filets n'efface plus le fond sombre ; une page illisible est relue avec un fond aplani |
| « Fournisseur à confirmer » | ni saisissable, ni retenable, ni approuvable |
| Image d'origine d'une capture | conservée une seule fois, avec source, dimensions et coins ; affichée et téléchargeable sur la fiche |
| Références | référence client, contrat et compteur lus à titre d'information, distincts du numéro de facture |
| Page Capture | plateau au-dessus de la confirmation, résultats en pleine largeur et affichés après l'envoi |
| Modèle de repli | préchargé au démarrage du worker |

## 2. Mesures

Tous les corpus ci-dessous sont **fictifs ou simulés**, sauf mention. Ils servent au développement : aucun n'est une
qualification indépendante.

| Mesure | Avant (`4553365`) | Après |
|---|---|---|
| Photos simulées à éclairage inégal, 24 documents, 168 champs | 7 exacts, 0 faux | 146 exacts, 0 faux |
| Fournisseur et client avec pièges, 80 documents, tirage de développement | 12 fournisseurs faux au moins (client société) | 0 faux |
| Même générateur, tirage non consulté pendant les réglages | — | fournisseur 60/60, client 35 exacts et 5 abstentions, 0 faux |
| Photo réelle #25 (développement), machine peu chargée | 48 s, 4 champs | 49 s, 5 champs |
| Chargement du modèle EasyOCR, évité au premier document | 18 à 19 s | hors du traitement du document |

**Latence : aucun gain de calcul.** Les 132 s notées auparavant venaient de la charge de la machine : la même version
lit la même photo en 48 s. Un réglage à 4 fils d'exécution a été essayé puis retiré (6 fils égaux ou meilleurs sur les
quatre documents, deux passages).

### Arabe : comparaison de modèles locaux et gratuits (12 documents fictifs, 60 valeurs)

Sources officielles, empreintes vérifiées. Une valeur compte si sa chaîne exacte figure dans le texte lu.

| Modèle | Chiffres arabo-indiens (40) | Chiffres occidentaux (20) | Médiane par page | Mémoire de pointe |
|---|---|---|---|---|
| Tesseract `ara` rapide (actuel) | 0 | 20 | 0,3 s | 221 Mo |
| Tesseract `ara` précis | 0 | 20 | 0,8 s | 221 Mo |
| Tesseract écriture arabe, rapide | 4 | 20 | 0,7 s | 222 Mo |
| Tesseract écriture arabe, précis | 7 | 20 | 1,3 s | 223 Mo |
| **EasyOCR arabe** | **27** | 20 | 20 s | 2,8 Go |

**Choix : EasyOCR arabe, non intégré.** 13 valeurs sur 40 restent manquantes ou mal lues : sans recoupement, des
montants faux pourraient être affichés. L'intégration demande ce recoupement, puis une qualification.

## 3. Inventaire et verdicts

| Point | Verdict | Manque |
|---|---|---|
| Client sans libellé (CAP.OCR.12) | Réserve (était NO-GO) | prouvé sur fictif et sur la facture de développement, pas sur des documents réels nouveaux |
| Fournisseur (CAP.OCR.11, P7.B.2, 36) | Réserve | non lu sur la facture réelle : texte trop peu net (confiance 0,13 à 0,79) |
| Chiffres arabo-indiens et arabe (CAP.OCR.07, CAM.FIX.11) | **HORS PÉRIMÈTRE** (décision du 28/12 : ni GO, ni NO-GO ; aucun travail prévu) | comparaisons conservées au §2 et au §6.3 |
| Latence et mémoire (CAP.OCR.20, CAM.FIX.19) | Réserve | 48 s sur la photo #25, environ 5 Go ; la lecture par zones n'est pas développée |
| Prétraitements (CAP.OCR.04, CAM.FIX.05, 06) | Réserve | éclairage inégal corrigé sur simulations ; aucune photo réelle ombrée |
| Original conservé et provenance (CAP.OCR.02, CAM.FIX.03, CAM.08, CAM.15) | **GO** | voir §4 |
| Références client, contrat, compteur (CAP.OCR.09) | Réserve | testées sur texte synthétique seulement |
| Réextraction en cours (CAP.OCR.18) | **GO** | voir §4 |
| Ergonomie de Capture (CAP.OCR.21, CAM.FIX.29) | Réserve | validation visuelle par l'autrice |
| Fournisseur inconnu | **GO** | voir §4 |
| Réussite technique et métier (CAM.FIX.26) | **GO** | voir §4 |
| Factures de services, extraction spatiale (CAP.OCR.15, CAM.FIX.15, 16) | Réserve | une seule vraie facture, de développement |
| Contours sur fonds complexes (CAM.FIX.04, CAM.BUG.04) | Réserve | 27 à 79 px d'erreur, non retravaillé |
| Webcam, téléphone, réseau, certificat, coupures (CAM.01, 02, 03, 07, 11, 12, 17 ; CAM.BUG.02, 07, 08 ; CAM.FIX.08, 30, 31) | Réserve | **essais sur matériel réel** |
| Effet de la batterie (CAM.16) | Réserve | non mesuré de façon contrôlée |
| Seuils de qualité d'image (CAM.05) | Réserve | réglés sur images synthétiques |
| Deux alertes pour un même écart | Conservé | la seconde peut signaler une erreur de TVA ; fichiers suivis par le lot GEN |
| Critères d'appel d'EasyOCR et de relecture de zone | Réserve | peu de cas réels |
| P7.B, 27 exigences avec réserves (`P7-cloture-globale.md`) | Réserve | non retraitées dans ce lot, hors points ci-dessus |
| Qualification sur documents nouveaux (CAP.OCR.26, CAM.18, DOC.38) | **NO-GO** | photographies à fournir (§5) |

## 4. Tests exécutés

Passages du 28/12 sur l'image de développement, piles jetables distinctes de 18084 et 18091.

| Passage | Résultat |
|---|---|
| Backend complet, PostgreSQL jetable | 1290 réussis, 1 échec dans un test nouveau mal construit ; test corrigé, ses 5 cas passent (code inchangé) |
| Frontend : types, tests unitaires, construction | sans erreur, 48/48 |
| Parcours Capture (caméra et téléphone simulés) | 10/10 (le parcours de stabilité longue n'a pas été lancé) |
| Parcours P4 et P5 | 28/28 |
| Parcours P7 | 23/23 |
| Parcours tableau de bord | 10/10 ; le parcours d'export demandait une facture en MAD, absente de la base de test, ajoutée |
| Corpus de contrôle (30 documents fictifs) | 190 exacts, 47 abstentions, 0 faux ; aucun champ différent de `4553365` |
| Images de développement (96, Tesseract seul) | 434 → 454 champs exacts, 0 faux, aucun champ dégradé |

Points désormais vérifiés par ces parcours : image d'origine conservée, affichée et téléchargée ; provenance de la
capture ; réextraction annoncée en cours et non relançable ; verdict technique distinct du nombre de champs extraits.
« Fournisseur à confirmer » est refusé à la saisie, à la décision et à l'approbation (tests backend).

**Verdicts de ces points : GO** pour l'original conservé (CAP.OCR.02, CAM.FIX.03, CAM.08), la provenance (CAM.15), la
réextraction en cours (CAP.OCR.18), le fournisseur inconnu et la distinction réussite technique et métier
(CAM.FIX.26) — sur caméra simulée pour ce qui touche à la capture.

Le parcours long de stabilité vidéo (CAM.BUG.09) n'a pas été relancé : la partie vidéo n'a pas changé.

## 5. Ce qu'il faut pour aller plus loin

Six documents réels, jamais utilisés dans ce projet, photographiés avec l'appareil photo du téléphone (à plat, sans
rogner, lumière normale) :

1. une facture de services (eau, électricité ou téléphone) ;
2. une autre facture de services d'un autre émetteur ;
3. une facture commerciale avec tableau d'articles ;
4. un ticket ou une facture de petit format ;
5. une facture bilingue français-arabe ;
6. une facture dont le client est une société.

À déposer dans `%LOCALAPPDATA%\VeriFlowX-P7\photos\recues\`. Le moteur est figé avant leur lecture ; ces documents ne
servent ensuite plus à le régler.

## 6. Lot CAP.FIN (28/12, après la version `67f83c4`)

### 6.1 Changements et mesures

| Sujet | Avant | Après |
|---|---|---|
| Photos ombrées simulées (168 champs, repli compris) | 146 exacts (`67f83c4`), 7 (`4553365`) | 166 exacts, 0 faux |
| Inclinaison 8° simulée (42 champs, Tesseract seul) | 23 exacts, 2 faux | 41 exacts, 0 faux |
| Perspective simulée | 31 exacts, 2 faux | 33 exacts, 0 faux |
| Flou simulé | 30 exacts, 1 faux | 28 exacts, 0 faux |
| Reflet simulé | 21 exacts | 21 exacts : **non traité** |
| Faible contraste, fond texturé | 42/42 | 42/42 |
| Noms tronqués, références ou libellés pris pour un fournisseur | affirmés (aussi dans `4553365`) | refusés |
| Tableaux de lignes allemands et espagnols (PDF natifs fictifs) | non reconnus | lignes, totaux et taux lus |
| En-têtes de colonnes arabes | non reconnus | reconnus ; tableaux arabes en image **non mesurés** |
| Corpus de contrôle (30 documents) | 190 exacts, 0 faux | 191 exacts, 0 faux |
| Fournisseur et client avec pièges (2 × 80 documents) | 0 faux | 0 faux |

Essayé puis retiré faute de gain : lecture arabe en parallèle de la seconde lecture (179 s contre 180 s sur 30
documents, processeur 739 contre 780 s).

### 6.2 Profil de latence (30 documents de contrôle, poste sur secteur, charge des autres conteneurs 117 %)

Médiane 1,6 s ; P95 16 s ; maximum 18 s ; mémoire de pointe 2,5 Go. Sur 179 s : OCR 153 s, relecture de zone 7,5 s,
prétraitement 4 s, chargement 1,4 s, validation 0,3 s, extraction 0,1 s. La persistance n'est pas mesurée. La photo
réelle #25 reste à 48 s. **Aucune optimisation de calcul n'est démontrée.**

### 6.3 Chiffres arabo-indiens : troisième moteur

PaddleOCR (`arabic_PP-OCRv5_mobile_rec`, local et gratuit), relecture des seules lignes repérées par Tesseract,
100 valeurs fictives :

| Lecture | Exactes | Fausses | Vides |
|---|---|---|---|
| EasyOCR arabe | 56 | 25 | 19 |
| PaddleOCR | 6 à 8 | 11 à 12 | 81 à 82 |
| Accord EasyOCR + PaddleOCR | 4 à 6 | 0 | 94 à 96 |

**Stratégie retenue : abstention.** Aucune lecture testée n'atteint à la fois une couverture utile et l'absence de
valeur fausse. NO-GO maintenu. Pistes non essayées : modèle PaddleOCR serveur, modèle spécialisé aux chiffres
(demande un entraînement, hors périmètre).

### 6.4 Verdicts CAP.FIN

| Id | Verdict | Preuve ou manque |
|---|---|---|
| 01 audit et correspondance | GO | §3 (par point, avec les anciens identifiants) et le présent tableau |
| 02 suite après correction | §6.5 | — |
| 03 coordination | GO | répartition des fichiers convenue ; aucun fichier de Généralisation modifié hors blocs de libellés convenus |
| 04 comparaison de modèles | GO | Tesseract (4 variantes), EasyOCR, PaddleOCR |
| 05 stratégie multilingue | GO pour fr, en ; de, es : §8 | arabe hors périmètre |
| 06 chiffres arabes et persans | **HORS PÉRIMÈTRE** (décision du 28/12 : ni GO, ni NO-GO ; aucun travail prévu) | la normalisation du texte natif reste en place |
| 07 tableaux fr, en, de, es | Réserve | de et es sur PDF natifs seulement ; arabe hors périmètre |
| 08 fournisseur et client | Réserve | 0 faux sur 160 documents piégés ; logo seul : aucune identité déduite ; pas de document réel neuf |
| 09 fournisseur absent ou logo | GO | abstention et indice de site, client jamais retenu comme fournisseur (corpus piégé) |
| 10 prétraitement | Réserve | ombre, inclinaison, perspective, contraste, texture mesurés ; reflets non traités, flou fort partiel |
| 11 sélection adaptative et original | GO | seconde préparation seulement si la page est illisible ; original conservé, jamais modifié |
| 12 natifs, scans, photos, multipages, vidéo | §6.5 | tests et parcours existants |
| 13 contours | Réserve | non retravaillé : 27 à 79 px sur fond chargé |
| 14 profil | Réserve | §6.2, persistance non mesurée |
| 15 charge contrôlée | Réserve | charge des autres projets non maîtrisable ; ancien et nouveau alternés sur les mêmes documents |
| 16 optimisation | Réserve | pistes essayées sans gain ; préchargement du modèle seul (18 s au premier document) |
| 17 médiane, P95, CPU, mémoire | GO | §6.2 |
| 18 capture automatique webcam et iPhone | Réserve | **essai matériel** |
| 19 flux, reconnexions, doublons | §6.5 | simulé ; réseau réel : essai matériel |
| 20 haute définition, redressement, transmission | Réserve | **essai matériel** |
| 21 ergonomie | Réserve | **validation visuelle par l'autrice** |
| 22 sécurité de la passerelle | §6.5 | tests automatiques ; exposition sur réseau réel non essayée |
| 23 matrice | GO | [P7-qualification](P7-qualification.md) |
| 24 séparation et gel | Réserve | critères fixés ; **à approuver**, puis gel avant la première lecture |
| 25 six documents | GO (préparation) | liste dans P7-qualification ; photos **à fournir** |
| 26 tests | §6.5 | — |
| 27 compatibilité Généralisation | §6.5 | fusion d'essai |
| 28 réserves autonomes | Réserve | reflets, contours, lecture régionale restent réalisables |
| 29 rapports | GO | ce document, roadmap |
| 30 commit et sauvegarde | §6.5 | — |

### 6.5 Tests de ce lot

| Passage | Résultat | Verdicts |
|---|---|---|
| Backend complet, PostgreSQL jetable | **1300 réussis**, 0 échec, 0 ignoré | 02 GO, 26 GO |
| Fusion d'essai avec le lot Généralisation (non commité), suite complète | **2032 réussis** ; 2 conflits, uniquement des lignes d'import | 27 GO pour l'état lu à 12 h 24, à refaire après leur commit |
| Parcours Capture (caméra et téléphone simulés) | 10/10 | 12 GO, sur documents fictifs |
| Parcours P4 et P5, P7, tableau de bord | 28/28, 23/23, 10/10 | 26 GO |
| Passerelle téléphone : tests de jeton, origine, expiration, isolation, rôles ; port 18443 fermé | réussis | 22 Réserve : réseau réel non essayé |
| Flux vidéo long (11 minutes) | exécuté sur la version précédente, partie vidéo inchangée ; non relancé | 19 Réserve : réseau réel |
| Commit local et sauvegarde restaurée | voir la sauvegarde `cap-fin-*` | 30 GO |

**Documents : 42/43 (DOC.38 ouvert). Capture : non clôturé** tant que la qualification sur documents réels et les essais
physiques ne sont pas faits.

## 7. Actions attendues

1. **Approuver ou corriger les critères** de [P7-qualification](P7-qualification.md), avant toute lecture.
2. **Fournir les six photos** listées dans ce même document.
3. **Essais en direct** webcam et iPhone, à la même occasion (environ 30 minutes).
4. **Autoriser ou non** le déploiement de ce travail sur 18091.

## 8. Changement de périmètre (28/12) : écriture latine seulement

L'arabe et les chiffres arabo-indiens sont **hors périmètre** : ni GO, ni NO-GO. Langues à qualifier : français,
anglais, allemand, espagnol. Les devises des pays arabes restent prises en charge quand elles sont écrites dans un
format latin (codes ISO, « DH », « MAD »…).

- La lecture arabe n'est plus lancée ; le réglage `OCR_ARABIC=1` la réactive. Les données existantes sont inchangées.
- Une écriture non latine détectée (texte natif, ou page dont la lecture est incomplète) ajoute un avertissement et
  laisse la facture à revoir. Sur les documents arabes fictifs : 0 valeur inventée, avertissement affiché ; documents
  français, anglais et bilingues : 4/4, sans avertissement.

## 9. Bilan final du 28/12, branche `integration/documents-capture-gen`

L'intégration réunit ce lot et le lot Généralisation (état de 09 h 17). Elle n'est ni déployée ni poussée.

### 9.1 Dernière vérification

| Passage | Résultat |
|---|---|
| Suite backend complète, PostgreSQL | **2037 réussis**, 0 échec |
| Scans simulés fr, en, de, es (192 champs, Tesseract seul) | 171 exacts, **0 faux**, 21 vides ; français 45/48 |
| Photos simulées fortement dégradées (192 champs) | 104 exacts, **0 faux**, 88 vides ; français 29/48 |
| Corpus de contrôle (30 documents) | 192 exacts, 45 abstentions, 0 faux |
| Parcours navigateur : Capture, P4/P5, P7, tableau de bord | 10/10, 28/28, 23/23, 10/10 |

Les parcours navigateur et le corpus des pièges fournisseur et client (0 faux) ont été exécutés **avant** les derniers
correctifs du moteur (noms coupés, montant à la place d'un nom, page presque vide). Ces correctifs sont couverts par la
suite complète, pas par une nouvelle passe de ces deux bancs.

Ces mesures portent sur des documents fictifs et des dégradations simulées : elles ne qualifient pas le moteur.

### 9.2 Blocages indispensables à la clôture

| # | Blocage | Qui | Ferme |
|---|---|---|---|
| 1 | Approuver les critères de [P7-qualification](P7-qualification.md) | autrice | préalable |
| 2 | Six photos réelles neuves et `verite.csv` | autrice | DOC.38, CAM.18 |
| 3 | Essai en direct webcam et iPhone sur une pile de test séparée | autrice et assistant | réserves matérielles de Capture |

Risque connu : sur photos dégradées simulées, la couverture reste inférieure au seuil proposé de 70 %. La
qualification peut donc échouer ; elle ne sera pas déclarée réussie dans ce cas.

### 9.3 Réserves non bloquantes conservées

Contours sur fond chargé, latence des documents difficiles, raison sociale sur photo réelle peu nette, anglais,
allemand et espagnol non mesurés sur documents réels, ergonomie à valider visuellement.
