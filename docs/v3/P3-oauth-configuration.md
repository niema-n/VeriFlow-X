# P3 — Configurer les accès OAuth réels (étapes qui exigent votre intervention)

Rien ci-dessous n'a été fait à votre place : aucun identifiant n'existe encore, aucune connexion réelle n'a été tentée. Les secrets ne vont **jamais** dans le dépôt, dans OneDrive ni dans la base.

## 0. Ce qui est déjà prêt côté machine
- Dossier de secrets (hors projet et hors OneDrive) : `%LOCALAPPDATA%\VeriFlowX-Secrets\connectors\` avec `clients\` (modèles `google.json.example`, `microsoft.json.example`) et `tokens\` (écrit par l'application, un fichier par connecteur).
- Base PostgreSQL **isolée** : conteneur `veriflowx-p3-test-pg`, port `127.0.0.1:55460`, volume `veriflowx-p3-test-pgdata`, bases `veriflow_p11_test` (tests) et `veriflow_p3_local` (API locale). Les bases existantes ne sont pas utilisées.
- Lancement de l'API de pilotage : `powershell -File scripts\p3_local_api.ps1` (migre la base isolée, sert sur `http://127.0.0.1:18090`). La redirection OAuth doit pointer sur ce port : `http://127.0.0.1:18090/api/v1/connectors/oauth/callback`. (Le proxy de démonstration `18080` n'expose pas encore ces routes : c'est du périmètre frontend.)

## 1. Google Drive (Google Cloud Console)
1. https://console.cloud.google.com → créez (ou choisissez) un projet dédié, p. ex. « VeriFlowX-dev ».
2. **API et services → Bibliothèque** → activez **Google Drive API**.
3. **API et services → Écran de consentement OAuth** → type **Externe** (compte personnel) ou **Interne** (Workspace) ; nom de l'application ; e-mail d'assistance. Ajoutez la portée `https://www.googleapis.com/auth/drive.readonly` (lecture seule). En mode « Test », ajoutez votre adresse comme **utilisateur de test** (sinon Google refuse la connexion).
4. **Identifiants → Créer des identifiants → ID client OAuth → Application Web**. URI de redirection autorisé : `http://127.0.0.1:18090/api/v1/connectors/oauth/callback`.
5. Copiez l'ID client et le secret dans `%LOCALAPPDATA%\VeriFlowX-Secrets\connectors\clients\google.json` (copie de `google.json.example`, sans l'extension `.example`).
6. Notez l'identifiant du dossier Drive à surveiller (la fin de l'URL du dossier) : c'est `folder_id` ; `drive_id` ne sert que pour un Drive partagé.
Limite connue : en mode « Test », les jetons de rafraîchissement Google expirent après 7 jours ; il faut alors se reconnecter (l'état passe à `reauthorization_required`, jamais à « connecté » par erreur).

## 2. OneDrive et Outlook (Microsoft Entra)
1. https://entra.microsoft.com → **Applications → Inscriptions d'applications → Nouvelle inscription**.
2. Types de comptes pris en charge : « comptes dans un annuaire et comptes Microsoft personnels » (tenant `common`) ou votre annuaire seul (indiquez alors son identifiant dans `tenant`).
3. URI de redirection : plateforme **Web**, `http://127.0.0.1:18090/api/v1/connectors/oauth/callback`.
4. **Autorisations d'API → Microsoft Graph → Déléguées** : `Files.Read` (OneDrive), `Mail.Read` (Outlook), `offline_access`. (Un compte professionnel peut exiger un consentement administrateur.)
5. **Certificats et secrets** : un secret client est facultatif (client public avec PKCE) ; sinon notez la valeur immédiatement (elle n'est affichée qu'une fois).
6. Copiez l'**ID d'application (client)** dans `clients\microsoft.json` (modèle fourni ; ajoutez `client_secret` seulement si vous en avez créé un).
7. Identifiants de portée : `drive_id` et `folder_id` (OneDrive, via Graph Explorer `GET /me/drive` puis le dossier) ; `mailbox_id` (adresse ou identifiant de la boîte) et `folder_id` du dossier Outlook (via `GET /me/mailFolders`).
Limite connue : Microsoft n'offre pas de révocation de jeton v2 : « Déconnecter » supprime le jeton local et l'API le signale (`remote_revoked: null`). Retirez aussi le consentement sur https://account.live.com/consent/Manage ou https://myapps.microsoft.com.

## 3. Connexion et première synchronisation (sur une API locale)
```powershell
powershell -File scripts\p3_local_api.ps1        # terminal 1
# terminal 2 (PowerShell) :
$b = "http://127.0.0.1:18090/api/v1/connectors"
$c = Invoke-RestMethod -Method Post $b -ContentType application/json -Body '{"provider":"google_drive","name":"Factures Drive","scope":{"folder_id":"<ID_DOSSIER>"},"supplier":"<FOURNISSEUR>","document_type":"invoice"}'
(Invoke-RestMethod -Method Post "$b/$($c.id)/connect").authorization_url   # ouvrez cette URL dans le navigateur, acceptez ; retour automatique sur /oauth/callback
Invoke-RestMethod "$b/$($c.id)"                                             # connection doit valoir "connected"
Invoke-RestMethod -Method Post "$b/$($c.id)/sync" -ContentType application/json -Body '{"max_pages":5}'
Invoke-RestMethod "$b/$($c.id)/runs"
```
**La première synchronisation ne fait que poser la ligne de base** (aucun document existant n'est importé) ; déposez ensuite un PDF/une image dans le dossier surveillé puis relancez `sync`. Un document n'est jamais approuvé automatiquement : toute facture arrive en `pending`.

## 4. Ce que je ne peux pas faire à votre place
Créer le projet Google ou l'inscription Entra, accepter l'écran de consentement, fournir les identifiants. Tant que ce n'est pas fait, l'état de chaque connecteur est **`oauth_client_not_configured`** ou **`disconnected`** — c'est l'état réel, pas une simulation.

---

## Parcours guidé (assistant interactif)

Tout se lance depuis PowerShell, à la racine du dépôt. L'assistant démarre l'API locale isolée (port 18090, base de test 55460) puis l'arrête (il n'arrête que le processus qu'il a lancé).

| Étape | Commande | Votre intervention |
|---|---|---|
| 0. État réel | `.\scripts\p3_oauth_guided.ps1 status` | aucune |
| 1. Créer le client Google | `.\scripts\p3_oauth_guided.ps1 setup google` | suivre les 4 étapes affichées dans Google Cloud, puis coller l'ID client (le secret éventuel est saisi masqué) |
| 2. Créer le client Microsoft | `.\scripts\p3_oauth_guided.ps1 setup microsoft` | 4 étapes dans Entra, coller l'ID d'application (client public, pas de secret) |
| 3. Connecter Drive | `.\scripts\p3_oauth_guided.ps1 connect google_drive` | donner l'ID d'un **dossier de test**, vous connecter avec le compte de test dans le navigateur qui s'ouvre, accepter la lecture seule |
| 4. Connecter OneDrive | `... connect graph_drive` | `drive_id` et `folder_id` du dossier de test (Graph Explorer) |
| 5. Connecter Outlook | `... connect graph_mail` | adresse de la boîte et `folder_id` d'un dossier de test |

Après la connexion, l'assistant lance une **première synchronisation (ligne de base, aucun document importé)**, vous demande de déposer **un** PDF ou une image de test dans le dossier, puis lance la 2e synchronisation : `created = 1` prouve l'import réel. Aucun jeton n'est affiché ; ils sont écrits dans `%LOCALAPPDATA%\VeriFlowX-Secrets\connectors\tokens\`. Révocation : `.\scripts\p3_oauth_guided.ps1 disconnect <id>` (Google : révocation distante + suppression locale ; Microsoft : suppression locale, révocation à faire dans « Mes applications »).

Utilisez un compte et des dossiers de **test** uniquement : l'accès est en lecture seule, mais l'assistant n'ouvre aucun compte réel de production.

Sans client enregistré, `connect` s'arrête sur l'état réel `oauth_client_not_configured` (vérifié sur l'API réelle le 2026-12-23, ligne de test supprimée ensuite). Statut réel à ce jour : **aucune connexion réelle, aucune synchronisation réelle**.


> **Poste Windows :** la stratégie d'exécution bloque les scripts `.ps1` non signés. Préfixez chaque commande ci-dessus par `powershell -ExecutionPolicy Bypass -File` (par exemple `powershell -ExecutionPolicy Bypass -File .\scripts\p3_oauth_guided.ps1 status`). Le hub d'intégrations de l'interface (http://127.0.0.1:18081/integrations) affiche l'état réel de chaque connecteur et le même parcours.

## P5 — ce qui change pour la configuration OAuth

- **Jetons chiffrés au repos** (Fernet, `cryptography`) : le fichier `tokens/<connecteur>.json` ne contient plus qu'une enveloppe chiffrée. La clé vient de `CONNECTOR_TOKEN_KEY` (variable d'environnement, obligatoire en production) ou de `CONNECTOR_TOKEN_KEY_FILE` ; en développement local, une clé `keys/tokens.key` est créée dans le dossier de secrets. Les anciens jetons en clair sont rechiffrés à leur première lecture.
- **Retour OAuth lié à la session** : l'état (`state`) est lié à la session qui a lancé « Connecter ». Le navigateur doit donc être connecté à VeriFlow X, avec la même session, quand le fournisseur le renvoie vers `http://127.0.0.1:18090/api/v1/connectors/oauth/callback` ; sinon la réponse est 401 (aucune connexion enregistrée) et l'état est brûlé.
- **Rôles** : seul l'administrateur configure, connecte, déconnecte et planifie ; l'opérateur et l'administrateur peuvent déclencher une synchronisation ; les autres rôles consultent l'état.
- Les paramètres `code`, `state` et jetons sont masqués dans les journaux d'accès.
