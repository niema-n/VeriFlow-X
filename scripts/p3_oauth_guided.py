"""P3 — configuration OAuth guidée (Google Drive, OneDrive, Outlook) et premier test réel de connexion/synchronisation.

Commandes : status | setup {google,microsoft} | connect {google_drive,graph_drive,graph_mail} | sync ID | disconnect ID
Les secrets sont écrits uniquement dans CONNECTOR_SECRETS_DIR (hors dépôt et hors OneDrive), saisis sans écho, jamais affichés ni
journalisés. Aucun identifiant n'est inventé : sans client OAuth fourni par vous, `connect` s'arrête sur l'état réel
« oauth_client_not_configured ». L'API locale (port 18090) est lancée par scripts/p3_oauth_guided.ps1."""
import getpass
import json
import os
from pathlib import Path
import sys
import time
import webbrowser

import httpx

REDIRECT = "http://127.0.0.1:18090/api/v1/connectors/oauth/callback"
API = "http://127.0.0.1:18090/api/v1/connectors"
DEFAULT_SECRETS = Path(os.environ.get("LOCALAPPDATA", ".")) / "VeriFlowX-Secrets" / "connectors"
FAMILY = {"google": ("google_drive",), "microsoft": ("graph_drive", "graph_mail")}
SCOPES = {
    "google_drive": [("folder_id", "ID du dossier Drive de test (dans l'URL du dossier : …/folders/<ID>)", True), ("drive_id", "ID du drive partagé (vide si Mon Drive)", False)],
    "graph_drive": [("drive_id", "drive_id OneDrive (Graph Explorer : GET /me/drive → id)", True), ("folder_id", "folder_id du dossier de test (GET /me/drive/root/children → id)", True)],
    "graph_mail": [("mailbox_id", "adresse de la boîte ou identifiant (GET /me → mail)", True), ("folder_id", "ID du dossier Outlook de test (GET /me/mailFolders → id)", True)],
}
STEPS = {
    "google": ["console.cloud.google.com → créez un projet « VeriFlowX-test » → API et services → Bibliothèque → activez « Google Drive API »",
               "Écran de consentement OAuth : type Externe, mode Test, ajoutez VOTRE compte Google comme utilisateur de test, portée drive.readonly",
               "Identifiants → Créer → ID client OAuth → type « Application de bureau » (ou Web avec cette URI de redirection exacte : " + REDIRECT + ")",
               "Copiez l'ID client (et le code secret s'il y en a un) : le script vous les demande, sans les afficher"],
    "microsoft": ["entra.microsoft.com → Applications → Inscriptions d'applications → Nouvelle : comptes personnels et professionnels (ou votre tenant)",
                  "Authentification → Ajouter une plateforme → Mobile et applications de bureau ; URI de redirection : " + REDIRECT + " ; autorisez les flux de client public",
                  "Autorisations d'API → Microsoft Graph → Déléguées : offline_access, Files.Read, Mail.Read (consentement administrateur si compte pro)",
                  "Copiez l'« ID d'application (client) » ; aucun secret client n'est nécessaire (PKCE, client public)"],
}


def client_path(root, family):
    return Path(root) / "clients" / f"{family}.json"


def status(root=DEFAULT_SECRETS):
    out = {}
    for family in FAMILY:
        path = client_path(root, family)
        if not path.exists():
            out[family] = "oauth_client_not_configured"
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            ok = isinstance(data.get("client_id"), str) and data["client_id"] and "REMPLACER" not in data["client_id"] and data.get("redirect_uri", "").startswith("http://127.0.0.1")
        except (OSError, ValueError):
            ok = False
        out[family] = "client_present" if ok else "oauth_client_invalid"
    tokens = Path(root) / "tokens"
    out["token_files"] = len(list(tokens.glob("*.json"))) if tokens.exists() else 0
    return out


def setup(family, root=DEFAULT_SECRETS, ask=input, secret=getpass.getpass, say=print):
    if family not in FAMILY:
        raise ValueError("famille inconnue")
    path = client_path(root, family)
    say(f"\n=== Configuration OAuth {family} (étapes dans votre navigateur) ===")
    for i, s in enumerate(STEPS[family], 1):
        say(f" {i}. {s}")
    if path.exists() and ask(f"\n{path.name} existe déjà. L'écraser ? [o/N] ").strip().lower() != "o":
        return {"written": False, "reason": "exists"}
    client_id = ask("\nID client : ").strip()
    if not client_id or "REMPLACER" in client_id or any(c.isspace() for c in client_id):
        return {"written": False, "reason": "invalid_client_id"}
    data = {"client_id": client_id, "redirect_uri": REDIRECT}
    if family == "google":
        client_secret = secret("Code secret du client (Entrée si aucun ; saisie masquée) : ").strip()
        if client_secret:
            data["client_secret"] = client_secret
    else:
        data["tenant"] = ask("Tenant [common] : ").strip() or "common"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)
    say(f"Client enregistré : {path} (rien n'a été affiché ni copié ailleurs).")
    return {"written": True, "path": str(path)}


def connect(provider, *, client=None, ask=input, say=print, opener=webbrowser.open, timeout=300, poll=2.0, sleep=time.sleep):
    client = client or httpx.Client(timeout=20, trust_env=False)
    try:
        listing = client.get(API)
    except httpx.HTTPError:
        return {"connected": False, "reason": "api_unreachable (lancez scripts\\p3_oauth_guided.ps1)"}
    scope = {}
    for key, label, required in SCOPES[provider]:
        value = ask(f"{label} : ").strip()
        if value:
            scope[key] = value
        elif required:
            return {"connected": False, "reason": f"{key}_required"}
    name = ask("Nom du connecteur [test-réel] : ").strip() or "test-réel"
    supplier = ask("Fournisseur associé aux documents [Test] : ").strip() or "Test"
    created = client.post(API, json={"provider": provider, "name": name, "scope": scope, "supplier": supplier, "document_type": "invoice"})
    if created.status_code != 201:
        return {"connected": False, "reason": f"create_{created.status_code}"}
    cid = created.json()["id"]
    start = client.post(f"{API}/{cid}/connect")
    if start.status_code != 200:
        state = client.get(f"{API}/{cid}").json().get("connection")
        say(f"Connexion impossible : {state or start.status_code}. Configurez d'abord le client (commande setup).")
        return {"connected": False, "connector_id": cid, "reason": state or f"connect_{start.status_code}"}
    url = start.json()["authorization_url"]
    say("\nUn onglet de navigateur va s'ouvrir : connectez-vous avec le compte de TEST et acceptez la lecture seule.")
    say("S'il ne s'ouvre pas, copiez cette adresse dans le navigateur (elle ne contient aucun secret) :\n" + url)
    opener(url)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = client.get(f"{API}/{cid}").json().get("connection")
        if state == "connected":
            say("Connecté. (Aucun jeton affiché ; il est stocké hors dépôt.)")
            return {"connected": True, "connector_id": cid}
        sleep(poll)
    return {"connected": False, "connector_id": cid, "reason": "timeout"}


def sync(cid, *, client=None, say=print, timeout=300, poll=2.0, sleep=time.sleep):
    client = client or httpx.Client(timeout=20, trust_env=False)
    started = client.post(f"{API}/{cid}/sync", json={"max_pages": 5})
    if started.status_code != 202:
        return {"ok": False, "reason": f"sync_{started.status_code}"}
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        runs = client.get(f"{API}/{cid}/runs").json()
        last = runs[0] if isinstance(runs, list) and runs else (runs.get("runs", [None])[0] if isinstance(runs, dict) else None)
        if last and last.get("status") in ("succeeded", "failed"):
            keep = {k: last.get(k) for k in ("status", "pages", "created", "replayed", "rejected", "ignored", "error_code")}
            say(f"Synchronisation : {keep}")
            return {"ok": last["status"] == "succeeded", "run": keep}
        sleep(poll)
    return {"ok": False, "reason": "timeout"}


def disconnect(cid, *, client=None):
    client = client or httpx.Client(timeout=20, trust_env=False)
    return client.post(f"{API}/{cid}/disconnect").json()


def main(argv):
    root = Path(os.environ.get("CONNECTOR_SECRETS_DIR", DEFAULT_SECRETS))
    cmd = argv[0] if argv else "status"
    if cmd == "status":
        print(json.dumps(status(root), indent=1))
    elif cmd == "setup":
        print(json.dumps(setup(argv[1], root), indent=1))
    elif cmd == "connect":
        result = connect(argv[1])
        print(json.dumps(result, indent=1))
        if result.get("connected"):
            print("\nPremière synchronisation = ligne de base (les documents déjà présents ne sont pas importés).")
            input("Entrée pour la lancer ")
            print(json.dumps(sync(result["connector_id"]), indent=1))
            input("\nAjoutez maintenant UN PDF ou UNE image de test dans le dossier surveillé, puis Entrée pour la 2e synchronisation ")
            print(json.dumps(sync(result["connector_id"]), indent=1))
            print(f"\nIdentifiant du connecteur : {result['connector_id']} (déconnexion : disconnect {result['connector_id']})")
    elif cmd == "sync":
        print(json.dumps(sync(argv[1]), indent=1))
    elif cmd == "disconnect":
        print(json.dumps(disconnect(argv[1]), indent=1))
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
