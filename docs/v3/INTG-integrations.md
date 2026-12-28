# INTG — Audit et clôture du module Intégrations

Date : 2026-12-28  
Branche : `dev/integrations`, créée au commit `88361eea0d660ffbf2fe28932d5329662db29688`  
Périmètre : connecteurs documentaires Google Drive, Microsoft Graph déjà présents, et dépôt local surveillé. Aucun nouveau fournisseur.

## Décision

**Audit terminé ; mise en production et connexion réelle non qualifiées.** Le socle existant est largement opérationnel en tests simulés : OAuth PKCE, stockage protégé, synchronisation incrémentale, reprise, idempotence, historique, planification désactivée par défaut et états honnêtes. Aucun secret client Google n'est installé dans le répertoire local de configuration examiné ; aucune connexion réelle ni synchronisation réelle n'a donc été tentée ou déclarée.

Ce document ne transforme aucun résultat simulé en preuve fournisseur. Les réserves P3/P4/P5/P6, les NO-GO et les résultats partiels antérieurs restent inchangés.

## Classement observé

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

Connexion réelle Google non prouvée; import des fichiers déjà présents omis par la synchronisation de base; import unitaire/multiple piloté par sélection absent; watcher local sans pilotage UI; validations navigateur et jeux PDF/JPG/JPEG/PNG non exécutés ici. Aucun GO de production n'est émis.
