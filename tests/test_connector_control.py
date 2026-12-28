"""P3 : OAuth (PKCE, renouvellement, révocation) et pilotage des connecteurs. Fournisseurs et jetons SIMULÉS (httpx.MockTransport) :
ces tests ne prouvent aucune synchronisation réelle avec Google ou Microsoft."""

import json
import re
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.api.routes import connectors, documents
from backend.app.api.routes.invoices import require_local_corrections
from backend.app.db.database import get_db
from backend.app.services import oauth_service as oauth
from backend.app.services.external_ingestion import ProviderError
from test_external_ingestion import SourceAPI

SECRET_ACCESS, SECRET_REFRESH, CLIENT_SECRET = "ACCESS-TOKEN-VALUE-1", "REFRESH-TOKEN-VALUE-1", "client-secret-value"
REDIRECT = "http://127.0.0.1:18080/api/v1/connectors/oauth/callback"


class OAuthServer:
    """Faux serveurs d'autorisation Google et Microsoft."""

    def __init__(self):
        self.requests, self.fail_refresh, self.expires_in, self.counter = [], False, 3600, 0

    def __call__(self, request):
        self.requests.append(request)
        form = parse_qs(request.content.decode()) if request.content else {}
        if request.url.path.endswith("/revoke"):
            return httpx.Response(200)
        if form.get("grant_type") == ["authorization_code"]:
            assert form["code_verifier"] and form["redirect_uri"] == [REDIRECT]
            return httpx.Response(200, json={"access_token": SECRET_ACCESS, "refresh_token": SECRET_REFRESH,
                                             "expires_in": self.expires_in, "token_type": "Bearer", "scope": "x"})
        if form.get("grant_type") == ["refresh_token"]:
            if self.fail_refresh:
                return httpx.Response(400, json={"error": "invalid_grant", "error_description": "secret detail"})
            self.counter += 1
            return httpx.Response(200, json={"access_token": f"NEW-ACCESS-{self.counter}", "expires_in": 3600, "token_type": "Bearer"})
        return httpx.Response(400, json={"error": "unsupported_grant_type"})


@pytest.fixture
def secrets_dir(tmp_path):
    root = tmp_path / "secrets"
    (root / "clients").mkdir(parents=True)
    for family in ("google", "microsoft"):
        (root / "clients" / f"{family}.json").write_text(json.dumps(
            {"client_id": f"{family}-client-id", "client_secret": CLIENT_SECRET, "redirect_uri": REDIRECT, "tenant": "contoso"}))
    return root


@pytest.fixture
def store(secrets_dir):
    return oauth.SecretStore(secrets_dir)


# ---------------------------------------------------------------- OAuth
def test_authorization_url_uses_pkce_and_hides_secret(store):
    result = oauth.start_authorization(store, "google_drive", "a" * 32, pending=oauth.PendingAuthorizations())
    url = urlsplit(result["authorization_url"]); query = parse_qs(url.query)
    assert url.hostname == "accounts.google.com" and url.scheme == "https"
    assert query["code_challenge_method"] == ["S256"] and len(query["code_challenge"][0]) == 43
    assert query["redirect_uri"] == [REDIRECT] and query["access_type"] == ["offline"]
    assert CLIENT_SECRET not in result["authorization_url"] and "code_verifier" not in result["authorization_url"]


def test_microsoft_scopes_and_tenant(store):
    drive = oauth.start_authorization(store, "graph_drive", "b" * 32, pending=oauth.PendingAuthorizations())["authorization_url"]
    mail = oauth.start_authorization(store, "graph_mail", "c" * 32, pending=oauth.PendingAuthorizations())["authorization_url"]
    assert "/contoso/oauth2/v2.0/authorize" in drive
    assert parse_qs(urlsplit(drive).query)["scope"] == ["offline_access Files.Read"]
    assert parse_qs(urlsplit(mail).query)["scope"] == ["offline_access Mail.Read"]


def test_state_is_single_use_and_expires(store, monkeypatch):
    pending = oauth.PendingAuthorizations()
    state = pending.add("a" * 32, "verifier")
    assert pending.pop(state) == ("a" * 32, "verifier")
    with pytest.raises(oauth.OAuthError, match="oauth_state_invalid"):
        pending.pop(state)
    state = pending.add("a" * 32, "verifier")
    real = time.monotonic()
    monkeypatch.setattr(oauth.time, "monotonic", lambda: real + oauth.STATE_TTL_SECONDS + 1)
    with pytest.raises(oauth.OAuthError, match="oauth_state_invalid"):
        pending.pop(state)


def test_client_with_non_loopback_redirect_is_refused(secrets_dir, store):
    path = secrets_dir / "clients" / "google.json"
    path.write_text(json.dumps({"client_id": "x", "redirect_uri": "https://evil.example/cb"}))
    with pytest.raises(oauth.OAuthError, match="oauth_client_invalid"):
        store.client("google_drive")
    path.unlink()
    with pytest.raises(oauth.OAuthError, match="oauth_client_not_configured"):
        store.client("google_drive")


def test_secret_store_refuses_project_and_onedrive_paths(tmp_path):
    from pathlib import Path
    project = Path(oauth.__file__).resolve().parents[3]
    with pytest.raises(oauth.OAuthError):
        oauth.SecretStore(project)
    od = tmp_path / "OneDrive" / "s"; od.mkdir(parents=True)
    with pytest.raises(oauth.OAuthError):
        oauth.SecretStore(od)


def test_code_exchange_writes_token_only_to_the_store(store):
    pending, server = oauth.PendingAuthorizations(), OAuthServer()
    state = parse_qs(urlsplit(oauth.start_authorization(store, "google_drive", "a" * 32, pending)["authorization_url"]).query)["state"][0]
    with httpx.Client(transport=httpx.MockTransport(server)) as http:
        assert oauth.complete_authorization(store, lambda _id: "google_drive", state, "code-123", http, pending) == "a" * 32
    saved = store.read("a" * 32)
    assert saved["access_token"] == SECRET_ACCESS and saved["refresh_token"] == SECRET_REFRESH
    sent = server.requests[0].content.decode()
    assert "client_secret=" + CLIENT_SECRET in sent and "code_verifier=" in sent


def test_provider_error_bodies_are_not_propagated(store):
    pending = oauth.PendingAuthorizations()
    state = pending.add("a" * 32, "v")
    handler = lambda request: httpx.Response(400, json={"error": "access_denied", "error_description": "LEAKY-DETAIL"})
    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(oauth.OAuthError) as caught:
            oauth.complete_authorization(store, lambda _id: "google_drive", state, "code", http, pending)
    assert caught.value.code == "oauth_token_refused" and "LEAKY" not in str(caught.value)


def _supplier(store, server, clock=time.time, provider="google_drive"):
    return oauth.TokenSupplier(store, provider, "a" * 32, lambda: httpx.Client(transport=httpx.MockTransport(server)), clock)


def test_token_is_reused_then_refreshed_before_expiry_and_after_refusal(store):
    server = OAuthServer()
    store.write("a" * 32, {"access_token": SECRET_ACCESS, "refresh_token": SECRET_REFRESH, "expires_at": time.time() + 3600})
    supplier = _supplier(store, server)
    assert supplier() == SECRET_ACCESS and supplier() == SECRET_ACCESS and not server.requests
    assert supplier.after_refusal() == "NEW-ACCESS-1"
    assert store.read("a" * 32)["refresh_token"] == SECRET_REFRESH  # le jeton de rafraîchissement est conservé
    store.write("a" * 32, {"access_token": "old", "refresh_token": SECRET_REFRESH, "expires_at": time.time() + 5})
    assert supplier() == "NEW-ACCESS-2"


def test_revoked_refresh_token_requires_reauthorization(store):
    server = OAuthServer(); server.fail_refresh = True
    store.write("a" * 32, {"access_token": "old", "refresh_token": SECRET_REFRESH, "expires_at": time.time() - 10})
    with pytest.raises(ProviderError) as caught:
        _supplier(store, server)()
    assert caught.value.code == "oauth_reauthorization_required"
    assert store.read("a" * 32)["reauthorization_required"] is True
    with pytest.raises(ProviderError, match="oauth_reauthorization_required"):
        _supplier(store, OAuthServer())()


def test_missing_token_is_unavailable(store):
    with pytest.raises(ProviderError, match="oauth_token_unavailable"):
        _supplier(store, OAuthServer())()


def test_revocation_google_remote_microsoft_local_only(store):
    server = OAuthServer()
    for provider, remote, supported in (("google_drive", True, True), ("graph_drive", None, False)):
        store.write("a" * 32, {"access_token": SECRET_ACCESS, "refresh_token": SECRET_REFRESH, "expires_at": time.time() + 99})
        with httpx.Client(transport=httpx.MockTransport(server)) as http:
            outcome = oauth.revoke(store, provider, "a" * 32, http)
        assert outcome == {"local_token_deleted": True, "remote_revoked": remote, "remote_revocation_supported": supported}
        assert store.read("a" * 32) is None


# ---------------------------------------------------------------- API
@pytest.fixture
def api(isolated_app, secrets_dir, store, monkeypatch):
    sessions, storage = isolated_app["sessions"], isolated_app["storage"]
    upstream, server = SourceAPI("google_drive"), OAuthServer()
    app = FastAPI()
    app.include_router(connectors.router, prefix="/api/v1")

    def db():
        with sessions() as session:
            yield session

    app.dependency_overrides[get_db] = db
    app.dependency_overrides[require_local_corrections] = lambda: None
    app.dependency_overrides[connectors.get_secret_store] = lambda: store
    app.dependency_overrides[connectors.get_session_factory] = lambda: sessions
    app.dependency_overrides[connectors.get_async_client_factory] = lambda: (lambda: httpx.AsyncClient(transport=httpx.MockTransport(upstream)))
    app.dependency_overrides[connectors.get_sync_client_factory] = lambda: (lambda: httpx.Client(transport=httpx.MockTransport(server)))
    monkeypatch.setattr(documents, "UPLOAD_DIR", storage)
    oauth.PENDING._items.clear()
    with TestClient(app) as client:
        yield client, upstream, server, store


GOOGLE = {"provider": "google_drive", "name": "Factures Drive", "scope": {"folder_id": "folder-1"}, "supplier": "Synthetic", "document_type": "invoice"}


def connect_flow(client):
    created = client.post("/api/v1/connectors", json=GOOGLE)
    assert created.status_code == 201, created.text
    cid = created.json()["id"]
    url = client.post(f"/api/v1/connectors/{cid}/connect").json()["authorization_url"]
    state = parse_qs(urlsplit(url).query)["state"][0]
    done = client.get("/api/v1/connectors/oauth/callback", params={"code": "code-1", "state": state})
    assert done.status_code == 200, done.text
    return cid


def test_state_is_honest_before_during_and_after_connection(api):
    client, *_ = api
    cid = client.post("/api/v1/connectors", json=GOOGLE).json()["id"]
    assert client.get(f"/api/v1/connectors/{cid}").json()["connection"] == "disconnected"
    assert client.post(f"/api/v1/connectors/{cid}/sync").status_code == 409  # pas de synchronisation sans accès réel
    connect_flow_id = connect_flow(client)
    assert client.get(f"/api/v1/connectors/{connect_flow_id}").json()["connection"] == "connected"


def test_google_drive_folder_navigation_scope_selection_and_multi_import(api):
    client, upstream, _server, _store = api
    connector_id = connect_flow(client)
    listing = client.get(f"/api/v1/connectors/{connector_id}/browse", params={"parent_id": "folder-1"})
    assert listing.status_code == 200, listing.text
    assert {item["id"] for item in listing.json()["items"]} == {"folder-2", "one"}
    selected_folder = client.put(f"/api/v1/connectors/{connector_id}/scope", json={"folder_id": "folder-2"})
    assert selected_folder.status_code == 200 and selected_folder.json()["scope"]["folder_id"] == "folder-2"
    selected_folder = client.put(f"/api/v1/connectors/{connector_id}/scope", json={"folder_id": "folder-1"})
    assert selected_folder.status_code == 200

    imported = client.post(f"/api/v1/connectors/{connector_id}/import", json={"file_ids": ["one", "two"]})
    assert imported.status_code == 202, imported.text
    assert imported.json()["selected"] == 2
    run = client.get(f"/api/v1/connectors/{connector_id}/runs").json()[0]
    assert run["trigger"] == "import" and run["created"] == 2 and run["status"] == "succeeded"
    replay = client.post(f"/api/v1/connectors/{connector_id}/import", json={"file_ids": ["one", "two"]})
    assert replay.status_code == 202
    second_run = client.get(f"/api/v1/connectors/{connector_id}/runs").json()[0]
    assert second_run["created"] == 0 and second_run["replayed"] == 2 and second_run["status"] == "succeeded"
    assert client.post(f"/api/v1/connectors/{connector_id}/import", json={"file_ids": ["one", "one"]}).status_code == 422
    assert len([request for request in upstream.requests if request.url.params.get("alt") == "media"]) == 2


def test_scope_validation_and_unknown_provider(api):
    client, *_ = api
    assert client.post("/api/v1/connectors", json={**GOOGLE, "scope": {"folder_id": "../x"}}).status_code == 422
    assert client.post("/api/v1/connectors", json={**GOOGLE, "scope": {"folder_id": "a", "extra": "b"}}).status_code == 422
    assert client.post("/api/v1/connectors", json={**GOOGLE, "provider": "dropbox"}).status_code == 422
    assert client.post("/api/v1/connectors", json={**GOOGLE, "scope": {}}).status_code == 422


def test_callback_rejects_replayed_or_forged_state_and_denied_consent(api):
    client, *_ = api
    cid = client.post("/api/v1/connectors", json=GOOGLE).json()["id"]
    url = client.post(f"/api/v1/connectors/{cid}/connect").json()["authorization_url"]
    state = parse_qs(urlsplit(url).query)["state"][0]
    assert client.get("/api/v1/connectors/oauth/callback", params={"code": "c", "state": "forged"}).status_code == 400
    assert client.get("/api/v1/connectors/oauth/callback", params={"error": "access_denied", "state": state}).status_code == 400
    assert client.get("/api/v1/connectors/oauth/callback", params={"code": "c", "state": state}).status_code == 400  # état déjà consommé
    assert client.get(f"/api/v1/connectors/{cid}").json()["connection"] == "disconnected"


def test_sync_history_stats_idempotence_and_no_secret_in_any_response(api):
    client, upstream, server, store = api
    cid = connect_flow(client)
    bodies = []
    # Synchronisation incrémentale : la première exécution ne fait que poser la ligne de base (curseur initial), sans importer l'existant.
    first = client.post(f"/api/v1/connectors/{cid}/sync", json={"max_pages": 5}); bodies.append(first.text)
    assert first.status_code == 202
    runs = client.get(f"/api/v1/connectors/{cid}/runs").json(); bodies.append(json.dumps(runs))
    assert runs[0]["status"] == "succeeded" and runs[0]["created"] == 0 and runs[0]["pages"] == 1
    second = client.post(f"/api/v1/connectors/{cid}/sync", json={"max_pages": 5}); bodies.append(second.text)
    runs = client.get(f"/api/v1/connectors/{cid}/runs").json(); bodies.append(json.dumps(runs))
    assert runs[0]["status"] == "succeeded" and runs[0]["created"] >= 1 and runs[0]["pages"] >= 2 and not runs[0]["more"]
    created = runs[0]["created"]
    third = client.post(f"/api/v1/connectors/{cid}/sync"); bodies.append(third.text)
    runs = client.get(f"/api/v1/connectors/{cid}/runs").json()
    assert len(runs) == 3 and runs[0]["created"] == 0  # curseur durable : rien n'est recréé
    stats = client.get(f"/api/v1/connectors/{cid}/stats").json(); bodies.append(json.dumps(stats))
    assert stats["runs"] == 3 and stats["documents_created"] == created and stats["failed_runs"] == 0
    detail = client.get(f"/api/v1/connectors/{cid}"); bodies.append(detail.text); bodies.append(client.get("/api/v1/connectors").text)
    assert detail.json()["last_sync_at"] is not None and detail.json()["last_error"] is None
    for text in bodies:
        assert SECRET_ACCESS not in text and SECRET_REFRESH not in text and CLIENT_SECRET not in text and "cursor" not in text.lower()


def test_upstream_failure_is_recorded_with_a_classified_code(api):
    client, upstream, *_ = api
    cid = connect_flow(client)
    upstream.override = lambda request: httpx.Response(403)
    assert client.post(f"/api/v1/connectors/{cid}/sync").status_code == 202
    run = client.get(f"/api/v1/connectors/{cid}/runs").json()[0]
    assert run["status"] == "failed" and run["error_code"] == "provider_permission"
    assert client.get(f"/api/v1/connectors/{cid}").json()["last_error"] == "provider_permission"
    assert client.get(f"/api/v1/connectors/{cid}/stats").json()["error_codes"] == {"provider_permission": 1}
    upstream.override = None
    assert client.post(f"/api/v1/connectors/{cid}/sync").status_code == 202
    assert client.get(f"/api/v1/connectors/{cid}/runs").json()[0]["status"] == "succeeded"  # reprise après incident
    assert client.get(f"/api/v1/connectors/{cid}").json()["last_error"] is None


def test_revoked_grant_surfaces_as_reauthorization_required(api):
    client, upstream, server, store = api
    cid = connect_flow(client)
    token = store.read(cid); store.write(cid, {**token, "expires_at": time.time() - 5})
    server.fail_refresh = True
    assert client.post(f"/api/v1/connectors/{cid}/sync").status_code == 202
    assert client.get(f"/api/v1/connectors/{cid}/runs").json()[0]["error_code"] == "oauth_reauthorization_required"
    assert client.get(f"/api/v1/connectors/{cid}").json()["connection"] == "reauthorization_required"
    assert client.post(f"/api/v1/connectors/{cid}/sync").status_code == 409


def test_disconnect_deletes_token_and_blocks_sync(api):
    client, upstream, server, store = api
    cid = connect_flow(client)
    result = client.post(f"/api/v1/connectors/{cid}/disconnect").json()
    assert result["local_token_deleted"] and result["remote_revoked"] is True and result["connection"] == "disconnected"
    assert store.read(cid) is None
    assert client.post(f"/api/v1/connectors/{cid}/sync").status_code == 409


def test_concurrent_sync_is_refused_and_stale_run_is_recovered(api):
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import update
    from backend.app.models.connector import ConnectorSyncRun
    client, upstream, server, store = api
    cid = connect_flow(client)
    sessions = client.app.dependency_overrides[connectors.get_session_factory]()
    with sessions.begin() as db:
        db.add(ConnectorSyncRun(connector_id=cid, status="running", started_at=datetime.now(timezone.utc), trigger="manual"))
    assert client.post(f"/api/v1/connectors/{cid}/sync").status_code == 409
    with sessions.begin() as db:
        db.execute(update(ConnectorSyncRun).values(started_at=datetime.now(timezone.utc) - timedelta(hours=1)))
    assert client.post(f"/api/v1/connectors/{cid}/sync").status_code == 202
    statuses = [r["status"] for r in client.get(f"/api/v1/connectors/{cid}/runs").json()]
    assert statuses == ["succeeded", "failed"]


def test_routes_are_hidden_without_the_local_guard():
    app = FastAPI(); app.include_router(connectors.router, prefix="/api/v1")
    with TestClient(app) as client:  # client « testclient », pas la boucle locale
        assert client.get("/api/v1/connectors").status_code == 404


def test_without_secrets_dir_state_and_connect_are_explicit(isolated_app):
    sessions = isolated_app["sessions"]
    app = FastAPI(); app.include_router(connectors.router, prefix="/api/v1")
    def db():
        with sessions() as session:
            yield session
    app.dependency_overrides[get_db] = db
    app.dependency_overrides[require_local_corrections] = lambda: None
    app.dependency_overrides[connectors.get_secret_store] = lambda: None
    with TestClient(app) as client:
        cid = client.post("/api/v1/connectors", json=GOOGLE).json()["id"]
        assert client.get(f"/api/v1/connectors/{cid}").json()["connection"] == "secrets_dir_not_configured"
        assert client.post(f"/api/v1/connectors/{cid}/connect").status_code == 503
