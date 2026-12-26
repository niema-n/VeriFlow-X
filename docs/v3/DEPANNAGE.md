# Dépannage (Windows 11 et Docker)

| Symptôme | Cause probable | Solution |
|---|---|---|
| « L'exécution de scripts est désactivée sur ce système » | stratégie d'exécution PowerShell | `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\<script>.ps1 …` |
| `docker : … path /m not found` ou chemins `C:/Program Files/Git/…` dans Git Bash | conversion automatique des chemins par MSYS | `export MSYS_NO_PATHCONV=1` avant les commandes Docker, ou utiliser PowerShell |
| `error during connect` / Docker injoignable | Docker Desktop arrêté | le démarrer ; attendre « Engine running » |
| `port is already allocated` (18082, 18080…) | port pris (18080 = démonstration historique) | changer `UI_PORT` dans le fichier d'environnement ; ne pas arrêter la démonstration |
| `Pool overlaps with other one on this address space` | sous-réseau Docker en conflit | changer `V3_SUBNET` (ex. `10.213.80.0/24`) |
| `POSTGRES_PASSWORD … renseigner` à `docker compose up` | secrets absents | créer le fichier d'environnement (`INSTALLATION.md` §A2) |
| `Connexion refusée au port PostgreSQL protégé 5432` | protection volontaire | utiliser un autre port (V3 : 5441 interne ; développement : 55460) |
| `Le chemin doit être isolé du projet` / secrets refusés | dossier de secrets dans le dépôt ou OneDrive | choisir un dossier absolu hors OneDrive et hors dépôt |
| 401 en boucle sur l'interface | cookie de session absent (autre origine, `localhost` ≠ `127.0.0.1`) | utiliser exactement `http://127.0.0.1:<port>/` |
| 403 « Jeton CSRF ou origine invalide » | requête sans `X-CSRF-Token` ou depuis une autre origine | recharger la page ; pour un script, renvoyer le cookie `vfx_csrf` en en-tête |
| 403 « Changement de mot de passe obligatoire » | mot de passe provisoire | changer le mot de passe (écran dédié ou `POST /auth/password`) |
| 429 à la connexion | verrouillage (5 échecs) ou limite d'adresse | attendre `Retry-After` ; `cli_users unlock --username …` |
| Premier import d'image très long (≈ 4 min) | chargement des modèles EasyOCR sur CPU | patienter ; les suivants sont plus rapides ; vérifier le volume `models` |
| EasyOCR tente de télécharger des modèles hors connexion | volume `models` vide | copier les modèles d'un volume existant (lecture seule) |
| `tesseract introuvable` sur l'hôte | Tesseract n'est installé que dans l'image Docker | normal ; en local, la politique `easyocr` est utilisée (`OCR_ENGINE_POLICY`) |
| L'API ne démarre pas : `ConfigurationError` | variable invalide (ex. `AUTH_ENABLED=false` en production, `UPLOAD_DIR` relatif) | lire le message (il ne contient jamais l'URL de base) |
| Le lancement de la pile depuis un outil ne rend jamais la main | les processus enfants héritent des tubes | lancer `p4_stack.ps1 start` dans une fenêtre PowerShell normale |
| Export ONNX : `UnicodeEncodeError` | console cp1252 | `$env:PYTHONIOENCODING = "utf-8"` |
| Caméra non proposée | permission refusée ou page non servie en `127.0.0.1` | autoriser la caméra pour le site ; vérifier l'URL |
| Playwright : `msedge` introuvable | Edge absent | installer Edge (aucun téléchargement de navigateur n'est fait par le projet) |
| `pytest` : tests PostgreSQL ignorés | variables absentes | définir `VERIFLOW_P11_TEST_POSTGRES_URL`, `…_CLUSTER_ID`, `…_SERVER` |
| `npm ci` très lent | dossier `node_modules` synchronisé par OneDrive | garder `node_modules` hors OneDrive (jonction vers `%LOCALAPPDATA%`) |

Diagnostic rapide : `docker compose … ps`, `docker compose … logs --tail 50 api worker`, `GET /api/v1/health/ready`, puis (connecté) la page « État du système ». Le journal d'audit contient l'identifiant de corrélation de chaque requête (`X-Request-ID`).
