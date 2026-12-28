# Centre des anomalies — rapport (28/12/2026)

## Lot de finalisation ANO.FIN.01 à 10 (à lire en premier)

**Verdict : GO avec réserves.** Branche `dev/anomalies`, non fusionnée, non poussée, non déployée. SM.36 reste **NO-GO**,
SM.CLOT.08 **partiel**, chantier d'extraction des tableaux ouvert.

| n° | Sujet | Verdict | Résultat |
| --- | --- | --- | --- |
| 01-02 | Source de vérité, fiche document | GO | liste et fiche des documents, centre, tableau de bord et exports lisent le registre ; statut, responsable, décision et justification visibles |
| 03 | Exports CSV et JSON | GO | colonnes `register_open` / `register_closed` et bloc `register` ; droits d'export inchangés |
| 04 | Doublons de commandes et livraisons | GO* | même type, fournisseur et numéro ; livraisons partielles à numéros distincts jamais signalées ; PDF à texte natif seulement |
| 05 | Cycle complet | GO | test d'API et parcours navigateur |
| 06 | Qualification (gel `92588dc`, une exécution) | GO* | 0 fausse alerte sur 432 documents sains, 85/85 détectées, 10/10 critiques ; corpus synthétique du même auteur |
| 07 | Tableau de bord, P7, Capture | GO* | tableau de bord 10/10 ; Capture 10/10 (endurance non demandée) ; P7 20/23 |
| 08 | Échecs préexistants | GO* | voir ci-dessous |
| 09 | Trois migrations sur copie | GO | effectifs, montants, empreintes des corrections et des preuves identiques, retour arrière compris |
| 10 | Tests, rapport, sauvegarde | GO | suite serveur **2 278 réussis, 0 échec** |

### Parcours navigateur non validés (hors périmètre du centre, transférés au lot Documents)

| Parcours | Constat | Comparé à `12d9c91` |
| --- | --- | --- |
| P4 recherche de documents | attend les données du laboratoire d'origine | échoue à l'identique |
| P5 approbation | l'approbation réussit, la correction suivante du validateur est refusée ; cause non diagnostiquée | échoue à l'identique |
| P5 journal d'audit | dépend du parcours précédent | échoue à l'identique |
| P7 extraction historique | suppose un document lu par l'ancien moteur | non comparé |
| P7 import : type proposé, panneau d'import (2) | aide à l'import du module Documents | non comparé |

La préparation P7 a été adaptée dans une copie (identifiant en chiffres) : l'OCR confondait les lettres du numéro
aléatoire sur les scans. Aucun test ni moteur modifié pour cela.

### Défaut d'extraction à ajouter au chantier des tableaux (TAB-03)

Un pied de page d'un bon de livraison (« Copie du transporteur ») est lu comme une ligne d'article. La détection de
doublons ignore les lignes sans quantité ; l'extraction n'a pas été modifiée.

### Changements de comportement de ce lot

- Liste des documents : compteur et filtre « avec anomalie » fondés sur le registre (champs obligatoires, doublons et
  rapprochement compris) ; `test_document_search.py` adapté.
- Export : un avertissement dont l'anomalie est fermée dans le centre passe dans les anomalies résolues.
- Fiche document : bloc « Anomalies suivies », replié tant que rien n'a été traité. Les contrôles d'approbation
  restent appliqués même si une anomalie est fermée.
- Tests adaptés : `dashboard.spec.ts` (phrase de pagination), `anomalies.spec.ts`.

### Réserves levées et restantes

Levées : fiche document et exports alignés sur le centre ; doublons de commandes et livraisons généralisés ; suite
tableau de bord exécutée. Restantes : qualification non indépendante ; champs des commandes et livraisons non
contrôlés ; écart de rapprochement conservé jusqu'au nouveau rapprochement ; synchronisation à la consultation ; pas de
séparation auteur/valideur à la fermeture.

---

## Rapport du lot initial (ANO.01 à 35)

Branche `dev/anomalies`, partie de `integration/documents-capture-gen` (`12d9c91`). **Non fusionnée, non poussée, non
déployée.** Moteurs Documents, Capture et Smart Matching non modifiés.

## Verdict

**GO avec réserves** pour ANO.01 à ANO.35. Aucune qualification indépendante n'a été demandée ni faite : les mesures de
détection portent sur des données synthétiques écrites par l'auteur, et elles ont servi à corriger les règles.

Les statuts antérieurs restent inchangés : **SM.36 NO-GO**, **SM.CLOT.08 partiel**, chantier d'extraction des tableaux
ouvert, NO-GO OCR et capture conservés.

## Ce qui a changé

Avant : anomalies recalculées à chaque affichage, dans le navigateur et séparément par le tableau de bord ; aucun
statut, responsable ni historique. Maintenant : un **registre persistant** (`anomalies`, `anomaly_events`), synchronisé
quand les données sources changent, avec une empreinte unique par anomalie.

- **Sources** : avertissements d'extraction (Documents, OCR), contrôles financiers, doublons, dernier rapprochement
  Smart Matching non tranché, traitements en échec.
- **Cycle** : ouverte → en cours → résolue ou rejetée ; résolution automatique après correction, réanalyse ou décision ;
  réouverture si la cause revient. Une action ne modifie aucune valeur et ne lève aucun contrôle d'approbation.
- **Règles** : `backend/app/core/anomaly_rules.json` (ou `ANOMALY_RULES_FILE`) : gravités, champs obligatoires, seuils.
- **Droits** : lecture pour tous les rôles ; traitement pour opérateur et validateur ; résoudre ou rejeter une anomalie
  élevée, critique ou confirmée est réservé au validateur ; les critiques ne se ferment pas en lot.

## Preuves

| Contrôle | Résultat |
| --- | --- |
| Suite serveur complète avec PostgreSQL jetable | voir `VERIFICATION` en fin de rapport |
| Frontend | 49 tests, typage, lint, compilation réussis |
| Navigateur, anomalies (`e2e/anomalies.spec.ts`) | 6/6 : trois rôles, clair et sombre, 1440 / 820 / 390 px, accessibilité axe |
| Navigateur, Smart Matching | 7/7 |
| Navigateur, P4 | 11/12 |
| Navigateur, P5 | 10/12 |
| Concurrence PostgreSQL | 6 synchronisations simultanées : chaque anomalie une fois ; 5 décisions simultanées : une seule appliquée |
| Migration `d4b8e2a6f9c1` sur une copie de la base de démonstration | données identiques, retour arrière et remontée réussis |

**P4/P5 non validés** : recherche de documents (P4), approbation de facture et journal d'audit (P5). Ces trois parcours
**échouent à l'identique sur la référence `12d9c91`** (données du laboratoire d'origine non recréées).

**Non exécutés** : suites navigateur P7, **tableau de bord** (`dashboard.spec.ts`, qui exige les comptes et données de
la démonstration), capture et conteneurs.

## Détection (`scripts/anomalies/validation.py`)

| Factures | Saines avec pièges | Anomalies injectées | Fausses alertes | Manquées | 1re synchronisation | Page de liste |
| --- | --- | --- | --- | --- | --- | --- |
| 550 | 500 | 40 | 0 | 0 | 0,2 s | < 0,01 s |
| 11 000 | 10 000 | 800 | 0 | 0 | 2,0 à 2,7 s | 0,03 s |
| 22 000 | 20 000 | 1 600 | 0 | 0 | 4,3 s | 0,04 s |

Les premières mesures donnaient **136 fausses alertes** (formes juridiques « AB » et « AS » confondues). Corrigé, comme
quatre autres sources de fausses alertes : numéros qui se suivent, numérotation annuelle, « 12-3 » assimilé à « 1-23 »,
même numéro à des dates différentes déclaré « confirmé ». Une autre graine après corrections : 0 et 0.

## Sur la copie de la base de démonstration

23 factures : **14 anomalies**, contre 19 à l'ancien calcul. Écart expliqué : un groupe de doublons compte une fois
(et non une par document), les champs manquants d'une facture font une seule anomalie, et la facture #2, **rejetée**,
n'est plus comptée comme doublon. Aucun autre document signalé auparavant ne disparaît.

## ANO.01 à ANO.35

| n° | Sujet | Verdict | Réserve |
| --- | --- | --- | --- |
| 01-02 | Audit, centralisation | GO | — |
| 03-04 | Doublons et regroupement | GO* | factures enregistrées seulement ; commandes et livraisons : fichiers identiques issus de l'ingestion |
| 05 | Incohérences financières | GO | — |
| 06 | Champs | GO* | factures seulement (pas de contrôle de champs sur commandes et livraisons) |
| 07 | Smart Matching | GO* | après une correction, l'écart de rapprochement reste jusqu'au nouveau rapprochement |
| 08-09 | Nature et gravité configurables | GO | — |
| 10 | Fausses alertes, répétitions, concurrence | GO* | mesuré sur données synthétiques |
| 11-14 | Cycle, affectation, justification, historique | GO* | pas de séparation auteur/valideur à la fermeture |
| 15 | Synchronisation | GO* | au chargement du centre ou du tableau de bord, pas en arrière-plan |
| 16 | Preuves et corrections | GO | — |
| 17-18 | Lot, droits, concurrence, persistance | GO | 100 anomalies par lot |
| 19-27 | Interface | GO* | aspect visuel à confirmer par vous |
| 28 | Tableau de bord | GO* | suite navigateur du tableau de bord non rejouée |
| 29 | Redirections filtrées | GO | — |
| 30 | Cohérence pour les exports | GO* | les exports CSV/JSON existants ignorent encore statuts et décisions du centre |
| 31-32 | Scénarios | GO* | corpus du même auteur |
| 33 | Performances | GO* | voir ci-dessous |
| 34-35 | Tests, rapport, sauvegarde | GO* | suites navigateur listées ci-dessus non exécutées |

## Réserves à connaître

- La **fiche d'un document** garde sa propre liste d'anomalies : une résolution dans le centre n'y apparaît pas.
  L'acceptation faite depuis la fiche, elle, résout bien l'anomalie du centre.
- La première consultation après un changement paie la synchronisation. Les factures **corrigées** coûtent environ
  1,4 ms de plus chacune (3 s pour 2 200 toutes corrigées).
- « Dupont SA » et « Dupont SARL » sont traitées comme deux sociétés (choix prudent).
- La consultation par un auditeur peut déclencher la mise à jour du registre (calcul système, sans décision).

## Comportements modifiés

- Compteurs d'anomalies du tableau de bord : lus dans le registre (groupes, niveau « Critique », catégories
  « Rapprochement » et « Erreur technique »).
- Filtre de gravité : « Élevée » n'inclut plus les critiques ; l'option « Critiques et élevées » les réunit.
- Tests adaptés : `test_dashboard.py` (comptage par groupe), `p4.spec.ts` (gravité et libellé), `matching.spec.ts`
  (anomalies de rapprochement dans le tableau principal).

## Avant déploiement

Sauvegarder la base, puis appliquer `b8f4c2d9e1a7`, `c3a7f1d9e5b2` et `d4b8e2a6f9c1`.

## VERIFICATION

- Suite serveur complète avec PostgreSQL jetable, code du commit `b5c962f` : **2 274 réussis, 0 échec**.
- Frontend sur le même code : 49 tests, typage, lint et compilation réussis.
- Sauvegarde et restauration : `VERIFICATION.txt` à côté de la sauvegarde `anomalies-20261228`.
