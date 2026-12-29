# FINAL.GLOBAL — validation technique de soutenance

Date : 29/12/2026. Branche `integration/documents-capture-gen`. Base moteur figé `da962b6`, clôture documentaire FINAL.SM `0d78a22`.

**Cette validation est technique et ciblée. SM.36 reste NO-GO pour absence confirmée de corpus indépendant ; SM.CLOT.08 reste partiel. Aucun GO scientifique, physique ou production n'est émis.** Le moteur documentaire et Matching n'ont pas été modifiés. Le seul ajout de test vérifie l'ouverture des huit modules et leurs lectures API, sans changer le produit.

## Exécutions actuelles

- Les deux fichiers PostgreSQL explicitement demandés ont été exécutés : **4 tests dans `test_matching_pg.py`, 3 dans `test_anomaly_pg.py`, 7 réussites sans skip en 83,85 s**. Ils couvrent concurrence, idempotence, décisions, compteurs et migrations/refus de pertes. Les désigner comme deux tests masque leur contenu réel : ce sont deux suites contenant sept cas.
- Frontend : **49/49 Vitest**, ESLint, TypeScript et build Vite réussis avec les versions verrouillées existantes. Aucun remplacement des dépendances.
- Playwright : **15/15**, soit quatre sessions de préparation et onze scénarios. Les huit pages et huit lectures API sont accessibles ; six parcours Documents, exports CSV/JSON/XLSX relus, erreur HTTP simulée avec reprise, watcher local réel et navigation/import Drive explicitement simulés sont couverts.
- Une campagne backend exhaustive a été lancée puis interrompue au budget devant sa durée. Son journal est conservé **comme exécution incomplète**, pas comme réussite. Une sélection prioritaire couvrant les huit modules a ensuite été exécutée ; son résultat final est consigné dans `FINAL-GLOBAL-tests.json` et le bilan de livraison. Les quatre volumes d'exports sont hors de cette sélection : leurs mesures antérieures restent des réserves, pas des mesures actuelles de FINAL.GLOBAL.

Les journaux bruts actuels sont hors Git dans `%LOCALAPPDATA%/VeriFlowX-FinalGlobal/` : `backend.log` (exhaustif interrompu), `backend-priority.log`/`.xml` (sélection terminée), et les résultats Playwright dans `frontend/app/test-results/e2e.json` avant archivage. Le bilan machine référence les sorties réelles ; aucun nombre de la passe précédente n'est présenté comme une exécution actuelle.

## Modules et limites

| Module | Vérification technique | Réserve conservée |
|---|---|---|
| Tableau de bord | Page et API summary HTTP 200 ; tests de compteurs/filtres dans la sélection | Le test exhaustif PostgreSQL de nombreuses combinaisons n'est pas revendiqué comme une campagne achevée. |
| Documents / extraction | Six parcours Documents dans le même lancement, moteur gelé, tests de structure et persistance | Plusieurs inconnus, ambiguïtés HT/TTC, OCR et qualification indépendante restent réservés. |
| Capture | Page fonctionnelle et contrats backend ciblés | Aucune caméra physique ou capture réelle requalifiée ; aucun GO matériel. |
| Smart Matching | Page/API, tests fonctionnels ciblés et quatre cas PostgreSQL exécutés | SM.36 NO-GO ; les pièces synthétiques de développement ne sont pas un corpus indépendant. |
| Centre des anomalies | Page/API, cycle de vie ciblé et trois cas PostgreSQL exécutés | Les réserves de qualification terrain restent applicables. |
| Intégrations | Page/API, watcher start/stop réel, cas fournisseur clairement simulés | Google Drive réel demeure non configuré/non qualifié ; aucune connexion simulée présentée comme réelle. |
| Exports et suivi | Trois téléchargements réels, relus, états et historique | Latence 10 000 PostgreSQL antérieure, concurrence, mémoire, Excel bureau et interruption brutale non levés. |
| Administration / sécurité | État système, audit, rôles, refus 403, séparation des tâches et tests backend de sécurité | Le verrou Unix `fcntl` doit être évalué sous Linux, pas déduit de Windows. |

## PostgreSQL, données et restauration

La pile de test utilise la copie **`veriflow_final_global_local`** et un stockage dédié `%LOCALAPPDATA%/VeriFlowX-FinalGlobal/uploads`. Les fixtures natives sont renouvelées, avec comptes locaux de test conservés hors Git. Les tests PostgreSQL utilisent des schémas isolés sur `veriflow_p11_test` avec l'identité du cluster validée. La base vide FINAL.SM demeure séparée et n'a reçu aucun document ni prédiction.

Tête Alembic intégrée unique : **`e5c9f3b7a012`**. Les migrations sont exercées sur les bases/schémas de test, pas sur les bases de démonstration. Les bases derrière 18084/18091 conservent leurs schémas historiques, y compris les tables encore absentes de l'ancienne vitrine ; elles n'ont pas été mises à niveau par cette passe.

Deux dumps en lecture seule des bases de démonstration ont été créés puis **réellement restaurés** dans `veriflow_global_restore_p7` et `veriflow_global_restore_vitrine`. `pg_restore --no-owner --no-acl` adapte uniquement les propriétaires/droits de la copie au compte de test ; les sauvegardes originales conservent leurs métadonnées. Les noms de tables et les empreintes SHA-256 de chaque ligne des tables métier présentes sont identiques : documents, factures, articles, corrections, décisions, extractions, résultats Matching et acceptations. Les tables absentes d'une ancienne base restent absentes dans sa copie, sans inventer de données. Preuve : [FINAL-GLOBAL-data-integrity.json](FINAL-GLOBAL-data-integrity.json).

Les fichiers de pièces ont aussi été sauvegardés puis recopiés pour contrôle de restauration : **46 fichiers / 25 documents** pour P7, **16 fichiers / 16 documents** pour la vitrine. Aucune référence de document ne manque, empreintes de fichiers identiques. Preuve : [FINAL-GLOBAL-files-integrity.json](FINAL-GLOBAL-files-integrity.json).

Une troisième sauvegarde capture la **base candidate de test au schéma intégré** et a été restaurée dans `veriflow_global_restore_candidate` : révision `e5c9f3b7a012`, 57 documents, 25 corrections et 32 traces d'export au moment du contrôle. Ce sont les données de test de la candidate, pas un remplacement des bases des ports protégés.

## Version préparée

Dossier privé de livraison : `%LOCALAPPDATA%/VeriFlowX-FinalGlobal/release/`. Il contient le bundle Git final, le frontend compilé, les dumps des deux vitrines, leurs pièces, et la base candidate avec son stockage. Les empreintes de ce dossier et une archive de livraison sont produites à la clôture. Le bundle est vérifié et cloné ; les empreintes normalisées du moteur sont contrôlées dans le clone. Les secrets OAuth et identifiants restent hors Git ; les comptes de test locaux sont dans `%LOCALAPPDATA%/VeriFlowX-P5/e2e-users.json`, jamais copiés dans le dépôt.

Pour restaurer sur l'instance isolée : créer une **nouvelle** base, restaurer le dump choisi avec le compte approprié, recopier le stockage correspondant, puis configurer le runtime validé et les secrets privés nécessaires. Ne pas restaurer par-dessus une base métier sans procédure et autorisation spécifiques. Le paquet fournit une candidate de code/données ; les services existants 18084/18091 ne sont pas redéployés.

## Réserves et verdict final

La réussite des vérifications ciblées ne vaut pas achèvement de la campagne exhaustive interrompue. Cette réserve globale de non-régression complète s'ajoute aux réserves métier déjà ouvertes, sans remplacer un résultat officiel. Le gel documentaire est inchangé et vérifié avant/après ; les résultats historiques SM ne sont pas modifiés. SM.36 NO-GO, SM.CLOT.08 partiel, Google réel, Capture physique, GEN et Exports restent explicitement réservés. Aucun push ni déploiement.

## Résultat final de la sélection

**350 tests backend réussis, 1 ignoré (`tests/test_p7_documents.py:119`, `fcntl` absent sous Windows), 4 volumes désélectionnés, en 257,75 s.** Les sept cas PostgreSQL demandés ont passé séparément sans skip. Les résultats courants, leur répartition par fichier et le statut explicitement interrompu de la campagne exhaustive sont dans [FINAL-GLOBAL-tests.json](FINAL-GLOBAL-tests.json). Aucun échec n'est masqué ni remplacé par un diagnostic.

Verdict de livraison : **candidate technique ciblée validée avec réserves**, campagne exhaustive incomplète. Pas de GO production ni de requalification indépendante. Le rapport FINAL.SM (`0d78a22`) et sa sauvegarde ont été restaurés sans changement de résultat historique. Les copies de bases, pièces et le bundle final sont restaurables sur l'environnement isolé ; les ports de soutenance restent inchangés.
