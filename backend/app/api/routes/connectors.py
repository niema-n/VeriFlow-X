"""Pilotage des connecteurs Google Drive, OneDrive et Outlook (mode local uniquement, même garde que les corrections).

Aucune réponse ne contient de jeton, de secret client ou de curseur. Les secrets vivent dans CONNECTOR_SECRETS_DIR (hors base).
"""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.api.routes import documents
from backend.app.api.routes.invoices import require_local_corrections
from backend.app.core.config import settings
from backend.app.db.database import SessionLocal, get_db
from backend.app.security import audit, heartbeat
from backend.app.security.deps import client_ip, current_principal
from backend.app.services import connector_control_service as control
from backend.app.services import oauth_service as oauth

router = APIRouter(prefix="/connectors", tags=["Connecteurs externes"], dependencies=[Depends(require_local_corrections)])
ConnectorId = Annotated[str, Path(pattern="^[0-9a-f]{32}$")]


class ConnectorCreate(BaseModel):
    provider: str = Field(..., max_length=32)
    name: str = Field(..., max_length=120)
    scope: dict[str, Any]
    supplier: str = Field(..., max_length=200)
    document_type: str = "invoice"


class ScheduleRequest(BaseModel):
    interval_minutes: int | None = Field(default=None, description="Minutes entre deux synchronisations ; nul = désactivée")


class SyncRequest(BaseModel):
    max_pages: int = Field(default=5, ge=1, le=control.MAX_PAGES_LIMIT)


class ImportRequest(BaseModel):
    file_ids: list[str] = Field(min_length=1, max_length=20)


class GoogleScopeRequest(BaseModel):
    folder_id: str = Field(min_length=1, max_length=512)


def get_secret_store():
    if settings.CONNECTOR_SECRETS_DIR is None:
        return None
    try:
        return oauth.SecretStore(settings.CONNECTOR_SECRETS_DIR)
    except oauth.OAuthError:
        return None


def get_session_factory():
    return SessionLocal


def get_async_client_factory():
    return lambda: httpx.AsyncClient(timeout=httpx.Timeout(20, connect=5), trust_env=False)


def get_sync_client_factory():
    return lambda: httpx.Client(timeout=httpx.Timeout(20, connect=5), trust_env=False)


def _store_or_503(store):
    if store is None:
        raise HTTPException(503, "CONNECTOR_SECRETS_DIR n'est pas configuré (dossier absolu, hors projet et hors OneDrive).")
    return store


def _guard(call):
    try:
        return call()
    except control.ControlError as error:
        raise HTTPException(error.status, error.message) from None


@router.get("", summary="Lister les connecteurs et leur état réel")
def list_connectors(db: Session = Depends(get_db), store=Depends(get_secret_store)):
    from sqlalchemy import select
    from backend.app.models.connector import ConnectorConfig

    return [control.describe(db, store, row) for row in db.scalars(select(ConnectorConfig).order_by(ConnectorConfig.created_at))]


@router.post("", status_code=201, summary="Configurer un connecteur (sans secret)")
def create_connector(body: ConnectorCreate, db: Session = Depends(get_db), store=Depends(get_secret_store)):
    row = _guard(lambda: control.create_config(db, provider=body.provider, name=body.name, scope=body.scope,
                                               supplier=body.supplier, document_type=body.document_type))
    return control.describe(db, store, row)


@router.get("/oauth/callback", response_class=HTMLResponse, summary="Retour OAuth (navigateur, boucle locale)")
def oauth_callback(request: Request, code: str | None = Query(None, max_length=4096), state: str | None = Query(None, max_length=256),
                   error: str | None = Query(None, max_length=64), db: Session = Depends(get_db),
                   store=Depends(get_secret_store), http_factory=Depends(get_sync_client_factory)):
    who = current_principal(request)
    if settings.AUTH_ENABLED and who is None:  # le retour doit venir de la session qui a lancé l'autorisation
        if state:
            try:
                oauth.PENDING.pop(state, "no-session")
            except oauth.OAuthError:
                pass
        audit.record(db, "connector.oauth_callback", "denied", detail={"reason": "no_session"}, client_ip=client_ip(request))
        return HTMLResponse("<p>Session expirée ou absente. Reconnectez-vous à VeriFlow X puis relancez l'autorisation.</p>", status_code=401)
    store = _store_or_503(store)
    bind = who.session_id if who is not None and not who.auth_disabled else None
    if error or not code or not state:
        try:
            oauth.PENDING.pop(state, bind) if state else None
        except oauth.OAuthError:
            pass
        return HTMLResponse("<p>Autorisation refusée ou incomplète. Aucun accès n'a été accordé.</p>", status_code=400)
    from backend.app.models.connector import ConnectorConfig

    def provider_of(connector_id):
        row = db.get(ConnectorConfig, connector_id)
        if row is None:
            raise oauth.OAuthError("oauth_state_invalid")
        return row.provider

    try:
        with http_factory() as http:
            connector_id = oauth.complete_authorization(store, provider_of, state, code, http, bind=bind)
    except oauth.OAuthError as exc:
        audit.record(db, "connector.oauth_callback", "failure", actor=who, detail={"code": exc.code}, client_ip=client_ip(request))
        return HTMLResponse(f"<p>Connexion impossible ({exc.code}). Aucun accès n'a été enregistré.</p>", status_code=400)
    row = db.get(ConnectorConfig, connector_id)
    row.connected_at, row.disconnected_at, row.last_error = datetime.now(timezone.utc), None, None
    db.commit()
    audit.record(db, "connector.oauth_callback", "success", actor=who, resource_type="connector", resource_id=connector_id, client_ip=client_ip(request))
    return HTMLResponse("<p>Connexion réussie. Vous pouvez fermer cet onglet et revenir à VeriFlow X.</p>")


@router.get("/{connector_id}", summary="État réel d'un connecteur")
def read_connector(connector_id: ConnectorId, db: Session = Depends(get_db), store=Depends(get_secret_store)):
    return control.describe(db, store, _guard(lambda: control.get_config(db, connector_id)))


@router.get("/{connector_id}/browse", summary="Lister les dossiers et documents Google Drive autorisés")
async def browse_google_drive(connector_id: ConnectorId, parent_id: str | None = None, page_token: str | None = Query(None, max_length=16384), db: Session = Depends(get_db),
                              store=Depends(get_secret_store), client_factory=Depends(get_async_client_factory),
                              oauth_client_factory=Depends(get_sync_client_factory)):
    row = _guard(lambda: control.get_config(db, connector_id))
    if row.provider != "google_drive":
        raise HTTPException(422, "La navigation est disponible uniquement pour Google Drive.")
    if control.connection_state(store, row) != "connected":
        raise HTTPException(409, "Connectez d'abord Google Drive.")
    from backend.app.services.external_ingestion import ProviderError, ProviderHTTP, remote_id
    from backend.app.services.drive_connector import GoogleDrive
    try:
        target = remote_id(parent_id) if parent_id else row.scope["folder_id"]
        supplier = oauth.TokenSupplier(store, row.provider, row.id, oauth_client_factory)
        async with client_factory() as client:
            answer = await GoogleDrive(ProviderHTTP(client, supplier), **row.scope).list_children(target, page_token)
        return {"parent_id": target, **answer}
    except ProviderError as error:
        raise HTTPException(403 if error.code == "provider_permission" else 502, error.code) from None


@router.put("/{connector_id}/scope", summary="Choisir un dossier Google Drive")
def select_google_folder(connector_id: ConnectorId, body: GoogleScopeRequest, db: Session = Depends(get_db),
                         store=Depends(get_secret_store)):
    row = _guard(lambda: control.get_config(db, connector_id))
    if row.provider != "google_drive":
        raise HTTPException(422, "La sélection de dossier est disponible uniquement pour Google Drive.")
    try:
        row.scope = control.validate_scope("google_drive", {**row.scope, "folder_id": body.folder_id})
        db.commit()
    except control.ControlError as error:
        raise HTTPException(error.status, error.message) from None
    return control.describe(db, store, row)


@router.post("/{connector_id}/connect", summary="Démarrer l'autorisation OAuth (PKCE)")
def connect(request: Request, connector_id: ConnectorId, db: Session = Depends(get_db), store=Depends(get_secret_store)):
    row = _guard(lambda: control.get_config(db, connector_id))
    who = current_principal(request)
    try:
        return oauth.start_authorization(_store_or_503(store), row.provider, row.id,
                                         bind=None if who is None or who.auth_disabled else who.session_id)
    except oauth.OAuthError as error:
        raise HTTPException(409, f"Client OAuth non utilisable : {error.code}.") from None


@router.post("/{connector_id}/disconnect", summary="Révoquer l'accès et supprimer le jeton local")
def disconnect(connector_id: ConnectorId, db: Session = Depends(get_db), store=Depends(get_secret_store),
               http_factory=Depends(get_sync_client_factory)):
    row = _guard(lambda: control.get_config(db, connector_id))
    with http_factory() as http:
        outcome = oauth.revoke(_store_or_503(store), row.provider, row.id, http)
    row.disconnected_at = datetime.now(timezone.utc)
    db.commit()
    return {**outcome, "connection": control.connection_state(store, row)}


@router.post("/{connector_id}/sync", status_code=202, summary="Déclencher une synchronisation incrémentale bornée")
def trigger_sync(connector_id: ConnectorId, background: BackgroundTasks, body: SyncRequest | None = None,
                 db: Session = Depends(get_db), store=Depends(get_secret_store),
                 sessions=Depends(get_session_factory), client_factory=Depends(get_async_client_factory),
                 oauth_client_factory=Depends(get_sync_client_factory)):
    row = _guard(lambda: control.get_config(db, connector_id))
    if documents.UPLOAD_DIR is None:
        raise HTTPException(503, "UPLOAD_DIR n'est pas configuré.")
    run_id = _guard(lambda: control.begin_run(db, row, _store_or_503(store)))
    background.add_task(control.execute_run, sessions, store, connector_id, run_id, documents.UPLOAD_DIR,
                        client_factory=client_factory, oauth_client_factory=oauth_client_factory, max_pages=(body or SyncRequest()).max_pages)
    return {"run_id": run_id, "status": "running", "connector_id": connector_id}


@router.post("/{connector_id}/import", status_code=202, summary="Importer un ou plusieurs fichiers sélectionnés dans Drive")
def import_google_files(connector_id: ConnectorId, body: ImportRequest, background: BackgroundTasks,
                        db: Session = Depends(get_db), store=Depends(get_secret_store),
                        sessions=Depends(get_session_factory), client_factory=Depends(get_async_client_factory),
                        oauth_client_factory=Depends(get_sync_client_factory)):
    row = _guard(lambda: control.get_config(db, connector_id))
    if row.provider != "google_drive":
        raise HTTPException(422, "L'import par sélection est disponible uniquement pour Google Drive.")
    from backend.app.services.external_ingestion import ProviderError, remote_id
    try:
        selected = tuple(dict.fromkeys(remote_id(item) for item in body.file_ids))
    except ProviderError:
        raise HTTPException(422, "Identifiant de fichier Drive invalide.") from None
    if len(selected) != len(body.file_ids):
        raise HTTPException(422, "La sélection contient des doublons.")
    if documents.UPLOAD_DIR is None:
        raise HTTPException(503, "UPLOAD_DIR n'est pas configuré.")
    run_id = _guard(lambda: control.begin_run(db, row, _store_or_503(store), trigger="import"))
    background.add_task(control.execute_run, sessions, store, connector_id, run_id, documents.UPLOAD_DIR,
                        client_factory=client_factory, oauth_client_factory=oauth_client_factory,
                        max_pages=1, selected_ids=selected)
    return {"run_id": run_id, "status": "running", "connector_id": connector_id, "selected": len(selected)}


@router.put("/{connector_id}/schedule", summary="Configurer la synchronisation périodique (désactivée par défaut)")
def set_schedule(connector_id: ConnectorId, body: ScheduleRequest, db: Session = Depends(get_db), store=Depends(get_secret_store)):
    row = _guard(lambda: control.get_config(db, connector_id))
    _guard(lambda: control.set_schedule(db, row, body.interval_minutes))
    return control.describe(db, store, row)


@router.get("/{connector_id}/runs", summary="Historique des synchronisations")
def runs(connector_id: ConnectorId, db: Session = Depends(get_db), limit: Annotated[int, Query(ge=1, le=100)] = 20,
         offset: Annotated[int, Query(ge=0)] = 0):
    _guard(lambda: control.get_config(db, connector_id))
    return control.history(db, connector_id, limit, offset)


@router.get("/{connector_id}/stats", summary="Statistiques et codes d'erreur")
def connector_stats(connector_id: ConnectorId, db: Session = Depends(get_db)):
    _guard(lambda: control.get_config(db, connector_id))
    return control.stats(db, connector_id)


async def scheduler_loop(*, sleep=asyncio.sleep, iterations=None):
    """Boucle du planificateur, lancée au démarrage UNIQUEMENT si CONNECTOR_SCHEDULER_ENABLED est vrai. Ne journalise jamais le contenu
    d'une exception (pas de jeton ni d'URL), seulement son type."""
    done = 0
    while iterations is None or done < iterations:
        store = get_secret_store()
        heartbeat.beat(get_session_factory(), "scheduler", "api")
        if store is not None and documents.UPLOAD_DIR is not None:
            try:
                await control.run_due(get_session_factory(), store, documents.UPLOAD_DIR, client_factory=get_async_client_factory(),
                                      oauth_client_factory=get_sync_client_factory())
            except Exception as error:  # noqa: BLE001 - la boucle ne doit jamais s'arrêter
                logging.getLogger(__name__).warning("connector_scheduler_tick_failed type=%s", type(error).__name__)
        done += 1
        await sleep(max(5, settings.CONNECTOR_SCHEDULER_TICK_SECONDS))
