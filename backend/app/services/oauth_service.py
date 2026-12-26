"""OAuth 2.0 (code d'autorisation + PKCE S256) pour les connecteurs Google Drive, OneDrive et Outlook.

Aucun identifiant n'est écrit dans le code ni dans la base. Le dossier de secrets (CONNECTOR_SECRETS_DIR, hors projet et hors
OneDrive) contient : ``clients/google.json`` et ``clients/microsoft.json`` fournis par vous (client_id, client_secret éventuel,
redirect_uri en boucle locale, tenant) et ``tokens/<id connecteur>.json`` écrits ici (accès, rafraîchissement, expiration).
Les routes de l'API ne renvoient jamais un jeton. Les hôtes OAuth sont figés (HTTPS, liste blanche).
"""

import base64
import hashlib
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import httpx

from backend.app.core.config import settings
from backend.app.services.external_ingestion import ProviderError

STATE_TTL_SECONDS = 600
REFRESH_MARGIN_SECONDS = 60
TOKEN_RESPONSE_LIMIT = 64 * 1024

FAMILIES = {
    "google": {
        "auth": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "revoke": "https://oauth2.googleapis.com/revoke",
        "hosts": {"accounts.google.com", "oauth2.googleapis.com"},
        "extra_auth": {"access_type": "offline", "prompt": "consent"},
    },
    "microsoft": {
        "auth": "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize",
        "token": "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
        "revoke": None,  # pas de point de révocation de jeton v2 : suppression locale + retrait du consentement côté compte
        "hosts": {"login.microsoftonline.com"},
        "extra_auth": {"response_mode": "query"},
    },
}
PROVIDERS = {
    "google_drive": {"family": "google", "scopes": ["https://www.googleapis.com/auth/drive.readonly"]},
    "graph_drive": {"family": "microsoft", "scopes": ["offline_access", "Files.Read"]},
    "graph_mail": {"family": "microsoft", "scopes": ["offline_access", "Mail.Read"]},
}


class OAuthError(Exception):
    """Erreur OAuth à code court et stable ; le corps de la réponse du fournisseur n'est jamais propagé."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _tenant(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", value):
        raise OAuthError("oauth_client_invalid")
    return value


class SecretStore:
    """Accès au dossier de secrets : écriture atomique, jamais de lecture renvoyée par l'API."""

    def __init__(self, root: Path):
        from backend.app.services.ingestion_stream import isolated_path

        try:
            self.root = isolated_path(Path(root))
        except (ValueError, OSError):
            raise OAuthError("secrets_dir_invalid") from None

    def client(self, provider):
        family = PROVIDERS[provider]["family"]
        path = self.root / "clients" / f"{family}.json"
        try:
            with path.open("rb") as stream:
                data = json.loads(stream.read(16385))
        except (OSError, ValueError):
            raise OAuthError("oauth_client_not_configured") from None
        redirect = urlsplit(str(data.get("redirect_uri", "")))
        if (not isinstance(data.get("client_id"), str) or not data["client_id"] or redirect.scheme != "http"
                or redirect.hostname not in {"127.0.0.1", "localhost"} or redirect.username or redirect.fragment):
            raise OAuthError("oauth_client_invalid")
        if family == "microsoft":
            data["tenant"] = _tenant(data.get("tenant", "common"))
        return data

    def _token_path(self, connector_id):
        if not re.fullmatch(r"[0-9a-f]{32}", connector_id):
            raise OAuthError("oauth_connector_invalid")
        return self.root / "tokens" / f"{connector_id}.json"

    def _fernet(self, create=False):
        """Clé de chiffrement des jetons : variable d'environnement, sinon fichier de clé (CONNECTOR_TOKEN_KEY_FILE), sinon, en local
        uniquement, un fichier ``keys/tokens.key`` créé dans le dossier de secrets. En production une clé explicite est exigée."""
        from cryptography.fernet import Fernet

        try:
            if settings.CONNECTOR_TOKEN_KEY is not None:
                return Fernet(settings.CONNECTOR_TOKEN_KEY.get_secret_value().encode("ascii"))
            path = settings.CONNECTOR_TOKEN_KEY_FILE
            if path is None:
                if settings.APP_ENV == "production":
                    raise OAuthError("token_key_missing")
                path = self.root / "keys" / "tokens.key"
            if not path.exists():
                if not create:
                    return None
                path.parent.mkdir(parents=True, exist_ok=True)
                with open(path, "xb") as stream:
                    stream.write(Fernet.generate_key())
                try:
                    os.chmod(path, 0o600)
                except OSError:
                    pass
            return Fernet(path.read_bytes().strip())
        except (OSError, ValueError):
            raise OAuthError("token_key_invalid") from None

    def read(self, connector_id):
        from cryptography.fernet import InvalidToken

        try:
            with self._token_path(connector_id).open("rb") as stream:
                data = json.loads(stream.read(TOKEN_RESPONSE_LIMIT + 1))
        except OSError:
            return None
        except ValueError:
            raise OAuthError("oauth_token_unavailable") from None
        if not isinstance(data, dict):
            return None
        if data.get("alg") == "fernet":  # jeton chiffré au repos
            fernet = self._fernet()
            if fernet is None:
                raise OAuthError("oauth_token_unavailable")
            try:
                return json.loads(fernet.decrypt(str(data.get("data", "")).encode("ascii")))
            except (InvalidToken, ValueError):
                raise OAuthError("oauth_token_unavailable") from None
        self.write(connector_id, data)  # ancien format en clair : rechiffré dès la première lecture
        return data

    def write(self, connector_id, data):
        path = self._token_path(connector_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        fernet = self._fernet(create=True)
        envelope = {"v": 1, "alg": "fernet", "data": fernet.encrypt(json.dumps(data).encode("utf-8")).decode("ascii")}
        temporary = path.with_suffix(f".{secrets.token_hex(4)}.tmp")
        try:
            with open(temporary, "xb") as stream:
                stream.write(json.dumps(envelope).encode("utf-8"))
            try:
                os.chmod(temporary, 0o600)
            except OSError:
                pass
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    def delete(self, connector_id):
        try:
            self._token_path(connector_id).unlink()
            return True
        except FileNotFoundError:
            return False


class PendingAuthorizations:
    """États anti-CSRF à usage unique, en mémoire (une seule instance API locale)."""

    def __init__(self):
        self._items, self._lock = {}, threading.Lock()

    def add(self, connector_id, verifier, bind=None):
        """``bind`` : identifiant de la session qui a lancé l'autorisation ; le retour OAuth doit venir de la même session."""
        state = secrets.token_urlsafe(32)
        with self._lock:
            now = time.monotonic()
            self._items = {k: v for k, v in self._items.items() if now - v[2] < STATE_TTL_SECONDS}
            self._items[state] = (connector_id, verifier, now, bind)
        return state

    def pop(self, state, bind=None):
        with self._lock:
            item = self._items.pop(state, None)
        if item is None or time.monotonic() - item[2] >= STATE_TTL_SECONDS:
            raise OAuthError("oauth_state_invalid")
        if item[3] != bind:
            raise OAuthError("oauth_state_session_mismatch")  # l'état est consommé : une tentative croisée ne peut pas être rejouée
        return item[0], item[1]


PENDING = PendingAuthorizations()


def _endpoint(provider, key, client):
    family = FAMILIES[PROVIDERS[provider]["family"]]
    url = family[key]
    if url is None:
        return None
    url = url.format(tenant=client.get("tenant", "common"))
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in family["hosts"]:
        raise OAuthError("oauth_endpoint_refused")
    return url


def start_authorization(store, provider, connector_id, pending=PENDING, bind=None):
    client = store.client(provider)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    state = pending.add(connector_id, verifier, bind)
    family = FAMILIES[PROVIDERS[provider]["family"]]
    query = {"response_type": "code", "client_id": client["client_id"], "redirect_uri": client["redirect_uri"],
             "scope": " ".join(PROVIDERS[provider]["scopes"]), "state": state,
             "code_challenge": challenge, "code_challenge_method": "S256", **family["extra_auth"]}
    return {"authorization_url": f"{_endpoint(provider, 'auth', client)}?{urlencode(query)}", "state_expires_in": STATE_TTL_SECONDS}


def _post(http, url, data):
    try:
        response = http.post(url, data=data, headers={"Accept": "application/json"})
    except httpx.HTTPError:
        raise OAuthError("oauth_provider_unreachable") from None
    try:
        body = response.json() if len(response.content) <= TOKEN_RESPONSE_LIMIT else None
    except ValueError:
        body = None
    if response.status_code != 200 or not isinstance(body, dict):
        error = body.get("error") if isinstance(body, dict) and isinstance(body.get("error"), str) else ""
        raise OAuthError("oauth_invalid_grant" if error == "invalid_grant" else "oauth_token_refused")
    return body


def _record(body, previous=None):
    access = body.get("access_token")
    if (not isinstance(access, str) or not re.fullmatch(r"[A-Za-z0-9._~+/=-]{1,16384}", access)
            or str(body.get("token_type", "Bearer")).lower() != "bearer"):
        raise OAuthError("oauth_token_refused")
    refresh = body.get("refresh_token") or (previous or {}).get("refresh_token")
    expires = body.get("expires_in")
    expires = int(expires) if isinstance(expires, (int, float)) and 0 < expires < 86400 * 2 else 3600
    return {"access_token": access, "refresh_token": refresh, "expires_at": time.time() + expires,
            "scope": body.get("scope") if isinstance(body.get("scope"), str) else None, "reauthorization_required": False}


def complete_authorization(store, provider_of, state, code, http, pending=PENDING, bind=None):
    """``provider_of(connector_id)`` renvoie le fournisseur ; échange le code, écrit le jeton, renvoie l'identifiant du connecteur."""
    if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9._~/+=%-]{1,4096}", code):
        raise OAuthError("oauth_code_invalid")
    connector_id, verifier = pending.pop(state, bind)
    provider = provider_of(connector_id)
    client = store.client(provider)
    data = {"grant_type": "authorization_code", "code": code, "redirect_uri": client["redirect_uri"],
            "client_id": client["client_id"], "code_verifier": verifier}
    if client.get("client_secret"):
        data["client_secret"] = client["client_secret"]
    store.write(connector_id, _record(_post(http, _endpoint(provider, "token", client), data)))
    return connector_id


class TokenSupplier:
    """Fournisseur de jeton d'accès compatible avec ProviderHTTP : renouvelle avant expiration et après un refus 401."""

    def __init__(self, store, provider, connector_id, http_factory, clock=time.time):
        self.store, self.provider, self.connector_id = store, provider, connector_id
        self.http_factory, self.clock = http_factory, clock
        self._lock = threading.Lock()

    def __call__(self, *, force=False):
        with self._lock:
            try:
                token = self.store.read(self.connector_id)
            except OAuthError:
                raise ProviderError("oauth_token_unavailable") from None
            if not token or not token.get("access_token"):
                raise ProviderError("oauth_token_unavailable")
            if token.get("reauthorization_required"):
                raise ProviderError("oauth_reauthorization_required")
            if force or token["expires_at"] - self.clock() < REFRESH_MARGIN_SECONDS:
                token = self._refresh(token)
            return token["access_token"]

    def after_refusal(self):
        """Appelé par ProviderHTTP après un 401 : le jeton courant est refusé, on le renouvelle une fois."""
        return self(force=True)

    def _refresh(self, token):
        if not token.get("refresh_token"):
            raise ProviderError("oauth_reauthorization_required")
        client = self.store.client(self.provider)
        data = {"grant_type": "refresh_token", "refresh_token": token["refresh_token"], "client_id": client["client_id"]}
        if client.get("client_secret"):
            data["client_secret"] = client["client_secret"]
        try:
            with self.http_factory() as http:
                body = _post(http, _endpoint(self.provider, "token", client), data)
            fresh = _record(body, token)
        except OAuthError as error:
            if error.code == "oauth_invalid_grant":
                self.store.write(self.connector_id, {**token, "reauthorization_required": True})
                raise ProviderError("oauth_reauthorization_required") from None
            raise ProviderError("oauth_token_unavailable") from None
        self.store.write(self.connector_id, fresh)
        return fresh


def revoke(store, provider, connector_id, http):
    """Révoque chez le fournisseur quand il offre un point de révocation, puis supprime toujours le jeton local."""
    token = store.read(connector_id)
    remote = None
    if token:
        try:
            client = store.client(provider)
            url = _endpoint(provider, "revoke", client)
            if url is not None and (token.get("refresh_token") or token.get("access_token")):
                try:
                    response = http.post(url, data={"token": token.get("refresh_token") or token["access_token"]})
                    remote = response.status_code == 200
                except httpx.HTTPError:
                    remote = False
        except OAuthError:
            remote = False
    deleted = store.delete(connector_id)
    return {"local_token_deleted": deleted, "remote_revoked": remote,
            "remote_revocation_supported": FAMILIES[PROVIDERS[provider]["family"]]["revoke"] is not None}
