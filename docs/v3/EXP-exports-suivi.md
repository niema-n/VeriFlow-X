# EXP — Exports et suivi : finalisation EXP.FIN

Date : 28/12/2026. Worktree `C:/Users/nassi/AppData/Local/VeriFlowX-Dev/exports`, branche `dev/exports`, reprise `6745417`.

**GO technique avec réserves pour les exports de factures structurées et le suivi existant. Aucun GO production.** Les développements précédents sont conservés. La connexion Google réelle, SM.36 NO-GO, SM.CLOT.08 partiel, les réserves Documents, Capture, OCR, Anomalies et GEN restent inchangés.

## Fonctionnement livré

La page Exports propose recherche (fichier, fournisseur, client, référence), statut, devise ISO, tri, pagination de 20 factures et sélection conservée entre pages. Les boutons individuels, sélection (maximum explicite 1 000), et tous les résultats filtrés proposent CSV, JSON et XLSX. Une sélection ne contourne pas les filtres. Les documents sans facture structurée ne sont pas transformés en factures fictives ; commandes/livraisons sont référencées dans les rapprochements enregistrés.

Les téléchargements n'envoient plus `limit=5000`. La lecture utilise des pages de 100 identifiants, puis un fichier temporaire disque, servi par blocs de 64 Kio. JSON/CSV n'ont pas de plafond implicite. Un paramètre `limit` volontaire reste possible et figure dans l'historique. XLSX refuse explicitement les limites OOXML (1 048 576 lignes, cellule de plus de 32 767 caractères) et invite à choisir CSV/JSON, plutôt que tronquer. Les lectures SQL associées par facture subsistent : la mémoire des enregistrements est bornée par page, la latence dépend du volume.

Le JSON est la structure canonique ; les colonnes CSV et la feuille XLSX Factures ajoutent `items_json`, `validation_json`, `provenance_json`, `anomalies_json`, `matching_runs_json`. Ces champs contiennent les mêmes lignes, corrections, champs extraits, source, décisions et résultats persistants. XLSX possède aussi une feuille Lignes pour quantités, prix, remises, taxes et totaux. Les décimaux sont textuels pour préserver leur précision ; les cellules XLSX sont `inlineStr`, sans formule. Les montants de lignes gardent leurs décimales stockées. La provenance brute n'est jamais promue en valeur validée.

La synchronisation du registre se fait une fois avant export, puis ses annotations sont lues par page. Les résultats Smart Matching proviennent de `matching_runs`, sans recalcul ni changement de moteur. PostgreSQL utilise une transaction REPEATABLE READ par fichier après cette synchronisation. Deux exports lancés à des dates différentes peuvent naturellement refléter des corrections différentes.

L'historique SQL `export_runs` conserve auteur, heure, format, filtres/sélection/limite explicite, nombre et résultat. Les erreurs de génération sont enregistrées par classe, sans chemins ou contenu technique sensible. L'utilisateur consulte son historique ; l'administrateur peut consulter l'ensemble. Les documents restent accessibles selon le modèle RBAC partagé existant ; aucun cloisonnement locataire inexistant n'est promis. « Généré » prouve la création serveur, pas la sauvegarde locale ni la fin du transport réseau. Après arrêt brutal du processus pendant la génération, une ligne peut rester « en cours » ; une nouvelle demande crée une nouvelle trace.

Le suivi des lots réutilise les statuts et reprises existants. Pagination des lots serveur et de leurs éléments, affichage des erreurs de relance et export du bilan de la page affichée sont explicites. Le compteur de refus provient des refus du manifeste : les doublons ne sont plus assimilés aux refus. Les erreurs de réception restent distinctes des échecs techniques relançables. Aucun moteur documentaire modifié.

## Verdicts EXP.01 à EXP.22

| ID | Verdict | Preuve / limite actuelle |
|---|---|---|
| EXP.01 | Fait | Worktree isolé repris au commit demandé ; autres branches préservées. |
| EXP.02 | Fait | Python 3.11 du runtime P4 ; Node local et dépendances verrouillées existantes ; PostgreSQL de test 55460. |
| EXP.03 | Fait | Audit initial conservé dans l'historique Git, suivi de développement et tests actuels. |
| EXP.04 | Vérifié | CSV/JSON téléchargés, HTTP 200 et fichiers relus depuis Chromium ; corps Blob conservé. |
| EXP.05 | Vérifié | XLSX OOXML à deux feuilles, relu en ZIP/XML dans tests backend et navigateur. Pas de validation visuelle dans Excel bureau. |
| EXP.06 | Implémenté/testé | Individuel, sélection, sélection multiple entre pages et tous résultats filtrés. Sélection limitée explicitement à 1 000. |
| EXP.07 | Vérifié | Champs facture, lignes persistantes, quantités, prix, remises et taxes ; valeurs absentes restent nulles/vides. |
| EXP.08 | Vérifié | KWD à trois décimales, EUR, UTF-8, accents, décimaux textuels exacts ; pas de conversion de devise. |
| EXP.09 | Vérifié | Champs retenus, données extraites brutes, corrections et raisons conservés dans blocs distincts. |
| EXP.10 | Vérifié | Registre et décisions persistants, résultats et décisions Matching enregistrés. |
| EXP.11 | Vérifié par contrat | Test Centre des anomalies/Documents/Dashboard/export réexécuté ; copie des données existantes inchangée. Pas de requalification globale des autres modules. |
| EXP.12 | Implémenté/testé | Table persistante et historique paginé ; compteurs de génération et erreurs. Réserve interruption brutale exposée ci-dessus. |
| EXP.13 | Vérifié ciblé | Suivi, progression et reprise existante conservés, éléments paginés et erreurs de relance visibles. |
| EXP.14 | Corrigé | Refus distincts des doublons ; nombre affiché par page explicite. |
| EXP.15 | Implémenté/testé | Recherche, statut, devise, tri, pages, sélection, historique et éléments de lots. |
| EXP.16 | Vérifié | Français/design system, vues clair/sombre capturées ; contrôle Axe sans violation grave. |
| EXP.17 | Vérifié | Matrice RBAC, anonyme/opérateur refusés, historique par auteur, neutralisation CSV et cellules XLSX textuelles sans formule. |
| EXP.18 | Qualifié sur données synthétiques | 100/1 000/5 000/10 000, trois formats, compte exact ; mesures SQLite et PostgreSQL isolé. Réserve de latence, pas de SLA ni d'essai de charge concurrente. |
| EXP.19 | Vérifié | Trois téléchargements réels avec HTTP 200, lecture JSON/CSV et feuilles XML XLSX. |
| EXP.20 | Vérifié ciblé | Export vide, filtre sans résultat, données incomplètes, KWD, corrections, anomalies, lignes et décision Matching, erreur de génération. |
| EXP.21 | Exécuté | 127 tests backend ciblés, 4 tests de volumes séparés, 49 Vitest, lint/typecheck/build et 6 Playwright (4 préparations + 2 scénarios). |
| EXP.22 | Livraison locale | Rapport, captures, roadmap, backlog, registre, commit local et bundle autonome avec clone de restauration vérifié. Référence finale dans le message de livraison. |

## Vérifications exécutées et répartition

Les **69 tests** annoncés au commit `6745417` étaient **17 dans `test_exports.py` et 52 dans `test_p5_security.py`**. Ce n'était ni une campagne complète, ni 69 tests de navigateur.

Cette passe exécute 127 tests ciblés sur `test_exports.py`, `test_p5_security.py` (un test d'isolation d'historique ajouté), `test_ingestion_batches.py`, `test_frontend_server_p4.py`, `test_anomaly_center.py` et `test_export_final.py` hors volumes. Les quatre volumes ont été exécutés séparément : aucune déduction de succès à partir des tests préexistants. Les vérifications des feuilles contrôlent les cellules et l'absence de balises formule, les quantités à six décimales, les blocs de corrections/provenance et les résultats Matching. Un premier échec détectait une ancienne assertion d'ordre final des colonnes CSV, adaptée à l'ajout des détails ; un premier navigateur détectait une zone défilante non focusable, corrigée avant succès.

Répartition des 127 : exports 17, sécurité P5 53, lots 9, relais frontend P4 10, Centre des anomalies 35, nouveaux tests fonctionnels d'export 3. Les 4 volumes sont désélectionnés dans cette commande parce qu'ils ont déjà été exécutés séparément, ils ne sont pas ignorés faute d'environnement. Après les derniers ajustements, les 20 tests d'export puis les 12 tests lots/export concernés repassent. Le test de lot mixte contrôle explicitement deux refus et un doublon après redémarrage.

Vitest : 49/49 ; ESLint propre ; TypeScript et build Vite réussis. Playwright ciblé : HTTP 200, trois formats, sélection d'une puis deux factures, filtre vide, fichier vide, relecture XLSX et contrôle d'accessibilité. Les captures fraîches sont [clair](captures-exp/01-exports-clair.png) et [sombre](captures-exp/02-exports-sombre.png). Les connecteurs visibles sont des fixtures historiques de la pile de test, pas des connexions réelles qualifiées.

Second scénario navigateur : une réponse 503 est explicitement simulée, le message est visible, le bouton redevient actif, puis une nouvelle tentative télécharge un JSON réel. Cette simulation ne constitue pas une preuve de panne fournisseur.

## Volumes et reproductibilité

Mesures SQLite isolé (secondes, génération et relecture, avant ajout final de la provenance brute) :

| Factures | JSON | CSV | XLSX |
|---:|---:|---:|---:|
| 100 | 0,183 | 0,279 | 0,331 |
| 1 000 | 2,076 | 1,461 | 1,274 |
| 5 000 | 7,566 | 6,165 | 7,237 |
| 10 000 | 20,321 | 14,413 | 15,625 |

Les mesures PostgreSQL finales, avec nombre et taille des fichiers, sont dans [EXP-performances.json](EXP-performances.json). `scripts/qualify_exports.py` crée un schéma aléatoire dans la **copie dédiée** `veriflow_exp_fin_copy`, charge les données synthétiques, génère les trois formats et supprime uniquement ce schéma. Le script exige la base de copie dédiée et ne manipule pas les factures métier. Les durées excluent l'envoi réseau et ne constituent pas un SLA.

| Factures PostgreSQL | JSON (s) | CSV (s) | XLSX (s) |
|---:|---:|---:|---:|
| 100 | 1,202 | 1,204 | 1,469 |
| 1 000 | 12,198 | 11,690 | 11,686 |
| 5 000 | 71,372 | 64,710 | 68,529 |
| 10 000 | 169,597 | 134,531 | 131,269 |

Les douze mesures PostgreSQL ont abouti avec un nombre de factures égal au volume demandé, notamment **10 000 dans chaque format**.

Les métriques capturent la version chargée au démarrage du script ; le rétablissement du champ de métadonnée JSON `generated_at`, contrôlé séparément, ajoute quelques octets au fichier final sans modifier le nombre de factures. La synchronisation préalable globale du registre n'est pas comprise dans ces temps de génération.

Pour reproduire : utiliser le runtime Python `%LOCALAPPDATA%/VeriFlowX/venv`, Node `%LOCALAPPDATA%/VeriFlowX-Node/node-v26.15.1-win-x64`, `npm ci` puis build dans `frontend/app`. `scripts/p4_stack.ps1 start` lance la pile isolée API 18090/UI 18081 sur PostgreSQL 55460. Tests ciblés via pytest et `npm run e2e -- --project=p4 --grep "exports JSON/CSV/XLSX téléchargés"`. La copie PostgreSQL de qualification doit être créée par pg_dump/pg_restore avant le script de volumes.

Pour le script de volumes, définir `PYTHONPATH` sur le worktree et `DATABASE_URL=postgresql+psycopg://runner@127.0.0.1:55460/veriflow_exp_fin_copy`, puis exécuter le Python du runtime sur `scripts/qualify_exports.py`. Le test de refus de downgrade laisse une ligne d'historique synthétique dans cette copie uniquement. La sauvegarde du rapport présent avant EXP.FIN est conservée hors Git dans `%LOCALAPPDATA%/VeriFlowX-Dev/sauvegardes/EXP-avant-FIN-6745417.md`.

## Migration et conservation

Migration additive `e5c9f3b7a012`, parent `d4b8e2a6f9c1`, uniquement table `export_runs`. Montée/descente/remontée exécutées sur copie PostgreSQL ; retour arrière avec historique présent refusé et table/version conservées. Empreintes SHA-256 ligne à ligne et effectifs identiques entre copie et source pour Documents (51), factures (49), lignes (0), corrections (24), résultats Matching (0) et extractions (51). Les tests synthétiques couvrent les tables vides de cette copie. Aucune migration sur les bases des ports protégés. Le dépôt principal et son état non commité sont préservés.

## Réserves conservées

Qualification locale et synthétique, pas de GO production. Latence à 10 000 sous PostgreSQL mesurée mais non optimisée par jointures complètes ; lectures associées par facture subsistent. Pas de test de charge concurrente ni de mesure maximale de mémoire. Le navigateur conserve le Blob final en mémoire ; le serveur utilise le disque temporaire et des pages bornées. Les limites XLSX sont rejetées explicitement. Le statut de génération n'est pas un accusé de réception du téléchargement. Les documents sans facture structurée restent hors export de factures. Connexion Google réelle, SM.36 NO-GO et SM.CLOT.08 partiel inchangés. Aucun push, fusion ou déploiement.

Sauvegarde de livraison : `%LOCALAPPDATA%/VeriFlowX-Dev/sauvegardes/dev-exports-EXP-FIN.bundle`, historique complet de `dev/exports`. Vérification du bundle et clone de restauration au même commit final ; le rapport, les métriques et les captures font partie du clone. Les sauvegardes précédentes sont conservées. La connectivité Git est vérifiée sans supprimer les objets non référencés existants.
