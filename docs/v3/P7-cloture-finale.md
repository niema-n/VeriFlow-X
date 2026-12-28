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
| Chiffres arabo-indiens (CAP.OCR.07, CAM.FIX.11) | **NO-GO** | modèle choisi, non intégré |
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
