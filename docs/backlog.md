# Backlog VeriFlow X

## OCR-01 — Extraction OCR des numéros et parties (reporté après 3E-D4-D)

**Constat (3E-D4-D, factures synthétiques PNG, JPG et PDF scanné).** `recognize_image` appelle EasyOCR avec
`detail=0, paragraph=True`. Le regroupement en paragraphes fusionne les libellés « Fournisseur », « Client »
et « Total HT » : les montants, la date et la devise sont exacts, mais le numéro, le fournisseur et le client
sont absents et la facture part en revue.

**Alternatives évaluées puis écartées :**

| Mode | Montants, date, devise | Numéro | Fournisseur / client | Revue requise |
|---|---|---|---|---|
| Paragraphes (actuel) | exacts | absent | absents | oui |
| Boîtes (`paragraph=False`) | exacts | exact sur le PDF, **faux sur PNG/JPG** (« 4 » lu « A ») | exacts | **non** |
| Lignes reconstruites | exacts | même erreur que les boîtes | absents | oui |

Le mode boîtes ferait accepter un numéro de facture faux sans revue. Sur les documents historiques,
il fait aussi perdre le numéro du JPG. Décision : comportement actuel conservé, sans modification du
code OCR.

**Exigences de l'amélioration :**
- Reconstruction géométrique des lignes et des couples libellé/valeur.
- Conservation des coordonnées et des scores de confiance de chaque valeur extraite.
- Vérification des identifiants et des valeurs ambiguës (confusions 4/A, 0/O, 1/l…).
- Revue humaine obligatoire tant que la fiabilité d'un champ n'est pas démontrée.
- Évaluation sur un corpus annoté, avec des tests de non-régression par format (PDF, JPG, PNG).

**Contraintes :** EasyOCR est conservé et YOLO n'est pas introduit.

**Référence :** comparaison reproductible `comparer-ocr-3ed4d.py` du laboratoire 3E-D4-D
(résultats `ocr-comparaison-3ed4d.json`).

## GEN — Généralisation (audit du 28/12, lot GEN.01–13)

Intégré dans `integration/documents-capture-gen` (`622582e`). Détail, périmètre et preuves : `v3/GEN-generalisation.md`.
Les tâches sont rattachées aux éléments existants pour ne pas développer deux fois.

| Tâches | Regroupées avec | Reste à faire |
|---|---|---|
| GEN.01–06 (devises, précision, formats, contrats, tolérances) | — | revue, fusion, migration `b8f4c2d9e1a7` ; faire valider les tolérances hors EUR |
| GEN.07, GEN.11 (langues, non supporté) | OCR-01 (lecture des champs) | tableaux de lignes DE, ES, AR ; motifs d'abstention sur le moteur historique |
| GEN.08 (chiffres arabo-indiens) | CAP.OCR.07, CAM.FIX.11 | **HORS PÉRIMÈTRE** (décision du 28/12 : ni GO, ni NO-GO ; aucun travail prévu) |
| GEN.09 (fournisseur, client) | OCR-01, CAP.OCR.11–12 | branche `dev/cloture-documents-capture` |
| GEN.10 (latence) | CAP.OCR.20, CAM.FIX.19 | branche `dev/cloture-documents-capture` |
| GEN.12 (matrice, qualification) | CAP.OCR.26, CAM.18, DOC.38 | **NO-GO** : documents nouveaux réunis par une autre personne, protocole §5 |
| Nouveau : photos à éclairage inégal | CAM.FIX (netteté, bruit) | **NO-GO** : 0 champ lu sur 24 photos simulées (Tesseract seul), avant comme après ce lot |

## Extraction des tableaux et Smart Matching (2026-12-28)

| Tâches | Regroupées avec | Reste à faire |
|---|---|---|
| TAB-01, TAB-02 (en-têtes et totaux non reconnus) | DOC.SM, lot Documents | voir `v3/CHANTIER-extraction-tableaux.md` |
| SM.36 (qualification) | TAB-01, TAB-02 | **NO-GO** : corpus neuf après le chantier |
| SM.CLOT.08 (suite complète) | — | **partiel** : 4 parcours P4/P5 ; P7, tableau de bord, capture, conteneurs |

## Centre des anomalies, intégration du 2026-12-28

Verdict : **GO avec réserves** (`v3/ANO-centre-anomalies.md`). SM.36 reste **NO-GO**, SM.CLOT.08 **partiel**.

| Tâches | Regroupées avec | Reste à faire |
|---|---|---|
| DOC-NAV-01 à 06 (parcours P4, P5, P7 non validés) | SM.CLOT.08, chantier Documents | `v3/CHANTIER-documents-parcours.md` |
| TAB-03 (pied de page lu comme ligne) | TAB-01, TAB-02, extraction avancée des tableaux | `v3/CHANTIER-extraction-tableaux.md` |
| Champs des commandes et livraisons non contrôlés | Centre des anomalies | non planifié |
| Qualification des anomalies par un tiers, sur documents réels | GEN.12 | non planifié |
| Migrations `b8f4c2d9e1a7`, `c3a7f1d9e5b2`, `d4b8e2a6f9c1` | déploiement | `v3/MIGRATIONS.md` ; autorisation requise |

## INTG — clôture intégrée (28/12/2026)

Parcours Drive individuels/multiples et watcher local intégrés; qualification réelle Google OAuth/Drive demeure à faire avec identifiants et compte de test. Tests Drive simulés explicitement. Verdict technique GO avec réserves, aucun GO production. Maintenir l'historique de synchronisation et la validation fournisseur réelle comme réserves. Hors de ce lot : SM.36 reste NO-GO; SM.CLOT.08 reste partiel.

## EXP.FIN — Exports et suivi (28/12/2026)

Fonctions finalisées sur `dev/exports` : individuel/multiple/sélection/filtres, historique SQL, lignes/provenance/corrections/anomalies/Matching dans les trois formats et pagination des lots. Tests ciblés et génération synthétique jusqu'à 10 000 ; détails : `v3/EXP-exports-suivi.md`.

Reste après cette livraison locale : revue puis autorisation de migration/déploiement ; optimisation des lectures associées pour les grandes bases, charge concurrente, capacité disque temporaire, mémoire Blob navigateur et qualification dans Excel bureau. Le statut « généré » n'atteste pas la sauvegarde locale ; une génération interrompue brutalement peut rester en cours dans l'historique. Les pièces sans facture structurée ne sont pas exportées comme factures. Aucune de ces réserves ne rouvre les moteurs Documents/OCR/Capture/Matching. SM.36 reste NO-GO, SM.CLOT.08 partiel et Google réel réservé.

## Intégration EXP — branche intégrée (28/12/2026)
EXP.FIN 3beb483 intégré en fast-forward. GO technique avec réserves. Migration e5c9f3b7a012 est tête unique, non appliquée aux bases de démonstration. Réserves volume/concurrence/mémoire/Excel bureau/reprise brutale dans v3/EXP-exports-suivi.md. SM.36 NO-GO, SM.CLOT.08 partiel, Google réel réservé, Capture physique reste non qualifiée.

## FINAL.DOC — extraction et parcours Documents (29/12/2026)

TAB-01 : inférence prudente d'un rôle unique, preuves et confiance faible ; plusieurs inconnus restent réservés. TAB-02 : « Montant total HT » traité ; « Total amount » ambigu n'est pas promu en HT. TAB-03 : correction générique du faux article textuel dans les livraisons. DOC-NAV-01 à 06 : fixtures natives versionnées sur copie et relais inspection/réessai restauré ; résultats dans `v3/FINAL-DOC-documents.md`.

Maintenir : qualification indépendante après gel selon `v3/PROTOCOLE-SM-apres-FINAL-DOC.md`, SM.36 NO-GO, SM.CLOT.08 partiel, tableaux entièrement sans ancrage, plusieurs rôles inconnus, changement géométrique, remises globales/frais ambigus et OCR non qualifié. Conserver toutes les réserves Capture physique, Google réel et Exports. Aucun développement secondaire ajouté pour la soutenance.

Les six DOC-NAV passent ensemble dans la vérification finale ; clôture ciblée de ce chantier navigateur. Cela ne requalifie pas la totalité P7/tableau de bord/conteneurs de SM.CLOT.08. Le moteur d'extraction est figé pour collecte indépendante ; les réserves listées ci-dessus restent ouvertes.

## FINAL.SM — blocage de qualification indépendante (29/12/2026)

Gel A1.2-final/B1.2-final vérifié, environnement PostgreSQL isolé prêt. Blocage : pièces et annotations indépendantes recevables non disponibles/vérifiées ; collecte et annotation par une personne extérieure aux corrections requises. Ne pas régénérer un quatrième corpus de développement sous le nom de qualification indépendante. Aucune exécution officielle ni prédiction : métriques N/D, tentative officielle non consommée. Voir `v3/FINAL-SM-qualification.md` et `v3/FINAL-SM-preflight.json`.

SM.36 reste NO-GO, SM.CLOT.08 partiel. Capture physique, Google réel, Généralisation, Documents et réserves Exports demeurent inchangés. Prochaine action : recevoir/vérifier le manifeste indépendant, sceller les références et empreintes, puis une seule exécution officielle avec les seuils gelés.

## FINAL.GLOBAL — réserves finales de soutenance (29/12/2026)

Candidate technique contrôlée : 350 backend ciblés + 7 PostgreSQL demandés, 49 frontend et 15 Playwright passés. Restaurations Git, données et fichiers vérifiées ; détails `v3/FINAL-GLOBAL-soutenance.md` et `v3/FINAL-GLOBAL-tests.json`.

Reste : campagne exhaustive de non-régression backend interrompue au budget, test Unix fcntl sous Linux, corpus/annotations indépendants SM.36 (NO-GO), SM.CLOT.08 partiel, Capture physique et Google réel, réserves GEN/Exports inchangées. Aucune mise en production ou migration des bases de démonstration n'est autorisée par ce bilan.
