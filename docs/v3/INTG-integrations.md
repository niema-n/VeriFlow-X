# INTG — Audit et clôture du module Intégrations

Date : 2026-12-28  
Branche : `dev/integrations`, créée au commit `88361eea0d660ffbf2fe28932d5329662db29688`  
Périmètre : connecteurs documentaires Google Drive, Microsoft Graph déjà présents, et dépôt local surveillé. Aucun nouveau fournisseur.

## Décision

**Audit terminé ; mise en production et connexion réelle non qualifiées.** Le socle existant est largement opérationnel en tests simulés : OAuth PKCE, stockage protégé, synchronisation incrémentale, reprise, idempotence, historique, planification désactivée par défaut et états honnêtes. Aucun secret client Google n'est installé dans le répertoire local de configuration examiné ; aucune connexion réelle ni synchronisation réelle n'a donc été tentée ou déclarée.

Ce document ne transforme aucun résultat simulé en preuve fournisseur. Les réserves P3/P4/P5/P6, les NO-GO et les résultats partiels antérieurs restent inchangés.

## Classement observé avant INTG.COR

Le tableau qui suit conserve l'audit initial au point de départ `a42da4f`. Les fonctionnalités manquantes qu'il décrit ont été reprises dans « Correction INTG.COR » ci-dessous; le tableau final de verdicts et les résultats de test font foi pour l'état après correction.

| Domaine | Classe | Éléments vérifiables et limite |
| --- | --- | --- |
| Google OAuth | Opérationnel côté application, fournisseur non configuré | OAuth code + PKCE S256, état à usage unique lié à la session, échange/renouvellement/révocation, état explicite. Le client réel manque ; aucune authentification Google vérifiée. |
| Identifiants et jetons | Opérationnel côté application | Clients hors dépôt et base, jetons chiffrés Fernet au repos, permissions restrictives tentées sur fichiers, clé explicite obligatoire en production, aucun jeton dans les réponses. Une compromission du poste ou de la clé reste hors de cette preuve. |
| Portée Google Drive | Opérationnelle par identifiant configuré | Le formulaire exige `folder_id`, accepte facultativement `drive_id`; le connecteur vérifie le dossier et borne les événements à ses enfants directs. Il n'existe pas de navigateur de dossiers ni de dialogue de sélection après OAuth. |
| Import unitaire / multiple Drive | Incomplet dans l'interface | La synchronisation du dossier importe les nouveaux événements via le pipeline commun. Il n'y a pas d'action « choisir un fichier » ou « importer la sélection », et la première synchronisation pose seulement une ligne de base. |
| Dossier local surveillé | Opérationnel en CLI, non piloté par le hub | `ingestion_stream` scrute un inbox privé non récursif de publications atomiques `.ready`, reprend les fichiers instables, rejette liens et chemins risqués, et s'appuie sur l'idempotence PostgreSQL. L'interface ne fait qu'afficher les réceptions récentes; pas de configuration ni de commande de démarrage depuis le hub. |
| Synchronisation manuelle / périodique | Opérationnelle côté application, non activée par défaut | Action manuelle et intervalle par connecteur existent. Le planificateur global (`CONNECTOR_SCHEDULER_ENABLED`) constitue le second verrou. Exécution réelle non établie. |
| Pipeline documentaire et déduplication | Opérationnels dans les tests du code | `external_ingestion.sync_page` réutilise l'ingestion en lots, les empreintes, l'identité externe et le curseur. Modification de contenu, rejeu, refus, suppression fournisseur et reprises sont tracés. Les événements de suppression ne suppriment pas les documents métier. |
| Erreurs et historique | Opérationnels dans les tests du code | Erreurs fournisseur classées, reprise bornée, expiration/réautorisation OAuth explicite, historique par exécution. Une indisponibilité réelle n'a pas été provoquée contre Google. |
| Compteurs Documents / Dashboard / Anomalies | Partiel | Le pipeline crée des documents/événements utilisables par les lectures partagées. Aucune campagne navigateur ciblée de bout en bout n'a pu être exécutée ici; ne pas conclure à la cohérence réelle des trois vues sur un import Google. |
| Hugging Face | Hors connecteur documentaire | Ingestion de jeux publics par ligne de commande, sans API de pilotage, OAuth ni source documentaire utilisateur. L'interface actuelle l'étiquette correctement comme CLI uniquement. |

## Traçabilité INTG

| Exigences | État de cette passe |
| --- | --- |
| INTG.01 | Fait : worktree isolé `C:/Users/nassi/AppData/Local/VeriFlowX-Dev/integrations`, branche `dev/integrations`, HEAD initial demandé. |
| INTG.02, .14 | Fait : audit ci-dessus; Hugging Face reste hors connecteur documentaire. |
| INTG.03, .04, .05, .13 | Partiel : OAuth, configuration de portée par ID, actions de connexion/synchronisation/déconnexion et watcher CLI existent. Sélection unitaire/multiple, navigation Drive et pilotage du watcher par l'interface manquent. |
| INTG.06–.11, .16–.18 | Implémentés dans le socle et couverts par des tests automatisés préexistants; les tests n'ont pas été exécutables dans cet environnement (voir vérification). Aucune preuve fournisseur réelle. |
| INTG.12, .15, .17 | États réels et RBAC existent; interface française et thèmes du design system existent. Configuration actuelle de cette page reste par identifiants de dossier. |
| INTG.19–.20 | Non vérifiés pendant cette passe. Les suites ciblées n'ont pas démarré car le venv existant pointe vers un Python d'un autre poste et Python 3.11 système n'a pas `pytest`. Node dépendances locales absentes. |
| INTG.21 | Partiel : guide P3 décrit OAuth Google et les dossiers; il documente une ligne de base initiale, donc l'import de l'existant n'est pas promis. Le présent rapport clarifie l'écart watcher/UI. |
| INTG.22 | Rapport et roadmap actualisée; la capture historique [P4, Hub Intégrations](captures-p4/12-integrations.png) est référencée. Commit/sauvegarde locale à produire après la revue finale de cette passe. |

## Vérification de l'environnement

- `clients/` ne contient que `google.json.example` et `microsoft.json.example`; aucun fichier client réel n'a été lu ou ajouté.
- Ports 18084, 18090 et 18091 : aucun listener observé au moment du contrôle. Aucun processus de démonstration n'a été arrêté ni remplacé.
- Tentative de suites ciblées : l'environnement `.venv` embarqué référence `C:\Users\hp\...\Python311`, absent ici. `py -3.11 -m pytest ...` échoue parce que `pytest` n'est pas installé. `frontend/app/node_modules` est absent. Résultats : **aucun test exécuté**, pas de succès inféré.
- Tests existants qui couvrent déjà ces contrats : `tests/test_connector_control.py`, `tests/test_external_ingestion.py`, `tests/test_p3_scheduler_and_hygiene.py`, `tests/test_ingestion_stream.py` et `frontend/app/e2e/p4.spec.ts`. Les scénarios réels Google restent à faire avec un compte et dossier de test.

## Procédure reproductible Google Drive

1. Suivre `P3-oauth-configuration.md` avec Google Cloud Console, activer Drive API et déclarer exactement `http://127.0.0.1:18090/api/v1/connectors/oauth/callback`.
2. Utiliser un compte et un dossier de test; placer `google.json` dans `%LOCALAPPDATA%\VeriFlowX-Secrets\connectors\clients\`. Ne jamais copier ce fichier dans le dépôt ou un dossier OneDrive.
3. Démarrer l'API locale isolée comme décrit dans le guide; créer un connecteur `google_drive` avec `scope.folder_id` (et `drive_id` seulement pour un Drive partagé), puis lancer l'autorisation depuis la même session VeriFlow X.
4. Confirmer l'état `connected`, effectuer la première synchronisation de base, déposer un PDF/JPG/JPEG/PNG de test, synchroniser à nouveau, puis consulter documents, compteurs et historique. Répéter avec modification, suppression côté fournisseur, fichier invalide et indisponibilité contrôlée.
5. Ne marquer l'intégration réelle comme qualifiée qu'après collecte des réponses d'API, historique, document résultant et vérification qu'aucun document métier n'a été supprimé.

## Réserves à conserver

Connexion réelle Google non prouvée; première synchronisation incrémentale reste une ligne de base et ne parcourt pas l'historique antérieur; cohérence Dashboard/Centre des anomalies après un import réel non qualifiée. Aucun GO de production n'est émis.

## Correction INTG.COR — implémentation et verdicts détaillés

Les corrections ci-dessous ajoutent navigation Drive bornée au périmètre, sélection et import (1 à 20 fichiers) par le pipeline `sync_page`, plus pilotage du watcher local par l'API et le Hub. Le watcher accepte uniquement un dossier absolu existant, séparé du stockage, hors projet/OneDrive et sans liens; ses routes exigent RBAC administrateur et ne s'activent qu'en local/test. Le relais frontend autorise uniquement les nouvelles routes exactes.

| ID | Verdict | Preuve / réserve |
| --- | --- | --- |
| INTG.01 | Fait | Worktree `dev/integrations`, base `88361ee`, reprise depuis `a42da4f`; changements isolés. |
| INTG.02 | Fait | Audit initial conservé ci-dessus, complété par les comportements effectivement ajoutés et testés. |
| INTG.03 | Partiel, réserve réelle | OAuth PKCE, chiffrement, renouvellement et états existent; aucune configuration client Google n'est installée, donc aucun OAuth réel. |
| INTG.04 | Implémenté, fournisseur simulé | UI permet navigation, import individuel et sélection multiple (max 20); routes réutilisent le pipeline et les reçus. API/Playwright Google sont simulés. |
| INTG.05 | Implémenté et vérifié localement | Watcher API/UI start/stop; un `.ready` PDF réel de test passe au stockage/pipeline; E2E vérifie l'état actif puis arrêté. |
| INTG.06 | Implémenté, tests simulés | Synchronisation manuelle et planification à double verrou testées; le planificateur reste désactivé par défaut. |
| INTG.07 | Vérifié | Import sélectionné passe par `external_ingestion.sync_page`, puis `ingestion_batch_service`; aucun moteur documentaire n'a été modifié. |
| INTG.08 | Vérifié | Identité externe + version/empreinte et reçu durable; reimport simulé donne 0 créé / 2 rejoués. |
| INTG.09 | Vérifié sur tests existants | Événements nouveaux/modifiés/supprimés et refus sont tracés; les suppressions fournisseur ne suppriment pas les documents métier. |
| INTG.10 | Vérifié par simulation | Suites couvrent réseau, timeout, 401, 410, 429, 5xx, renouvellement et reprise; pas de panne fournisseur réelle provoquée. |
| INTG.11 | Vérifié | Historique de run conserve déclencheur `import`, compteurs, erreurs et rejoués; aucun secret renvoyé. |
| INTG.12 | Vérifié | États connexion issus du stockage OAuth; watcher expose stopped/running/error. « Connecté » non affiché sans jeton. |
| INTG.13 | Partiel, réserve réelle | UI configure, lance autorisation, déconnecte, synchronise, choisit dossier, importe et pilote watcher; le test OAuth fournisseur reste impossible sans client Google. |
| INTG.14 | Vérifié | Hugging Face reste « ligne de commande uniquement », hors des connecteurs documentaires. |
| INTG.15 | Vérifié visuellement | Formulaires et états utilisent le design system français existant et ses thèmes; captures navigateur ajoutées. |
| INTG.16 | Partiel | Import invalide les requêtes Documents et utilise le pipeline partagé; qualification de cohérence Dashboard/Centre des anomalies après import réel reste à faire. |
| INTG.17 | Vérifié côté application | RBAC explicite pour navigation/read, import/sync et gestion admin; chemins locaux validés; aucun secret ajouté au dépôt. |
| INTG.18 | Vérifié par tests | Garde d'une exécution par connecteur, reprises PostgreSQL et reçu externe idempotent couverts; sélection testée en relecture. |
| INTG.19 | Partiel, fournisseur simulé | Tests hérités couvrent PDF/JPG/JPEG/PNG, invalides et réseau; tests Google ajoutés passent par MockTransport; pas de compte Drive réel. |
| INTG.20 | Exécuté | Backend complet : 2 280 passés, 2 ignorés; 5 tests ciblés post-collecte passés; Vitest 49/49, lint, typecheck, build et Playwright ciblé passés. |
| INTG.21 | Fait | Guide OAuth P3 conservé; procédure, identifiants hors dépôt, port callback, dossier de test, baseline et limite de validation réelle décrits. |
| INTG.22 | Fait | Rapport, roadmap, captures, commit local et bundle final restaurable vérifiés; le clone restauré est propre et contient le rapport et les captures. |

### Captures nouvelles

- [Watcher local actif](captures-intg/01-watcher-actif.png) : API et service locaux réels, inbox temporaire vide.
- [Sélection Drive](captures-intg/02-drive-selection-simulee.png) : réponse Google simulée; la simulation est indiquée dans le nom et le test Playwright.
- Index et limites : [captures-intg/INDEX.md](captures-intg/INDEX.md).

### Environnement réparé et exécutions

- Python 3.11 validé via `%LOCALAPPDATA%\VeriFlowX\venv` (runtime déjà utilisé par `scripts/p4_stack.ps1`); le `.venv` déplacé du dépôt reste invalide et n'a pas été copié. Dépendances pinned présentes et importables.
- Node `v26.15.1` local; `npm ci --no-audit --no-fund` a restauré 321 paquets strictement depuis `package-lock.json`.
- PostgreSQL existant de test `veriflowx-p3-test-pg`, port `127.0.0.1:55460`, base p3 de développement isolée; tests PostgreSQL utilisent `veriflow_p11_test` avec un schéma aléatoire et identité de cluster vérifiée. Ports de démonstration 18084/18091 restés actifs.
- Services P4 démarrés et `/api/v1/health/ready` a renvoyé `ready`; UI servie sur 18081, API sur 18090.
- Suites backend ciblées (connecteurs, ingestion externe, scheduler, watcher, relais frontend, sécurité P5 et concurrence) : **173 réussis**; 5 tests sur les derniers ajouts ont ensuite réussi.
- Suite backend complète : **2 280 passés, 2 ignorés en 757,30 s**. Aucun échec.
- Vitest : 49/49; ESLint : propre; `tsc --noEmit` et build Vite : réussis.
- Playwright ciblé : watcher réel 5/5 avec setup des quatre rôles; navigation/import Drive simulés 5/5; captures enregistrées. Un premier essai a trouvé le relais frontend manquant (404), corrigé et recouvert par les tests du relais.
- La configuration réelle Google reste explicitement non testée; aucune campagne ancienne de qualification n'a été relancée.
- Commit local de clôture : `dev/integrations` (référence consignée dans le résultat de livraison). Bundle autonome : `%LOCALAPPDATA%\VeriFlowX-Dev\sauvegardes\dev-integrations-final.bundle`; `git bundle verify` a confirmé l'historique complet et un clone frais de la branche a été restauré avec le rapport et les captures présents.
