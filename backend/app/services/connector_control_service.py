"""Pilotage des connecteurs externes : configuration, état réel, synchronisation bornée et historique.

Réutilise tel quel l'orchestrateur ``external_ingestion.sync_page`` (curseur durable, idempotence, déduplication, filtrage
PDF/JPG/PNG, pagination, backoff dans ProviderHTTP). Ce module n'ajoute que l'état de pilotage ; aucun secret n'y transite.
"""

import re
import uuid
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from backend.app.core.config import settings
from backend.app.models.connector import ConnectorConfig, ConnectorSyncRun
from backend.app.schemas.document import DocumentType
from backend.app.services import oauth_service as oauth
from backend.app.services.external_ingestion import AUTHENTICATED_PROVIDERS, ProviderError, ProviderHTTP, remote_id, sync_page

MAX_PAGES_LIMIT = 20
STALE_RUN = timedelta(minutes=15)
SCOPE_FIELDS = {
    "google_drive": {"required": {"folder_id"}, "optional": {"drive_id"}},
    "graph_drive": {"required": {"drive_id", "folder_id"}, "optional": {"allowed_download_hosts"}},
    "graph_mail": {"required": {"mailbox_id", "folder_id"}, "optional": set()},
}
FATAL = {"unsafe_provider_url", "unsafe_provider_redirect", "provider_revision_mismatch", "provider_permission",
         "provider_source_removed", "oauth_reauthorization_required", "oauth_token_unavailable"}


class ControlError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def _now():
    return datetime.now(timezone.utc)


def validate_scope(provider, scope):
    spec = SCOPE_FIELDS.get(provider)
    if spec is None:
        raise ControlError(422, "Fournisseur inconnu.")
    if not isinstance(scope, dict) or not spec["required"] <= set(scope) <= spec["required"] | spec["optional"]:
        raise ControlError(422, "Portée invalide pour ce fournisseur.")
    clean = {}
    try:
        for key, value in scope.items():
            if key == "allowed_download_hosts":
                from backend.app.services.graph_connector import download_hosts  # liste blanche stricte : domaines Microsoft uniquement (SSRF)

                if not isinstance(value, list) or len(value) > 5:
                    raise ProviderError("bad")
                try:
                    download_hosts(value)
                except ValueError:
                    raise ProviderError("bad") from None
                clean[key] = value
            elif key == "drive_id" and value is None:
                clean[key] = None
            else:
                clean[key] = remote_id(value)
    except ProviderError:
        raise ControlError(422, "Identifiant de portée invalide.") from None
    return clean


def create_config(db, *, provider, name, scope, supplier, document_type):
    if provider not in AUTHENTICATED_PROVIDERS:
        raise ControlError(422, "Fournisseur inconnu.")
    name, supplier = (name or "").strip(), (supplier or "").strip()
    if not 1 <= len(name) <= 120 or not 1 <= len(supplier) <= 200 or "\x00" in name + supplier:
        raise ControlError(422, "Nom ou fournisseur invalide.")
    try:
        DocumentType(document_type)
    except ValueError:
        raise ControlError(422, "Type de document invalide.") from None
    row = ConnectorConfig(id=uuid.uuid4().hex, provider=provider, name=name, scope=validate_scope(provider, scope),
                          supplier=supplier, document_type=document_type, created_at=_now())
    db.add(row)
    db.commit()
    return row


def get_config(db, connector_id):
    row = db.get(ConnectorConfig, connector_id) if re.fullmatch(r"[0-9a-f]{32}", connector_id or "") else None
    if row is None:
        raise ControlError(404, "Connecteur introuvable.")
    return row


def connection_state(store, row):
    """État réel, jamais déduit d'un succès simulé : fichier de client, fichier de jeton, drapeau de réautorisation."""
    if store is None:
        return "secrets_dir_not_configured"
    try:
        store.client(row.provider)
    except oauth.OAuthError as error:
        return error.code
    try:
        token = store.read(row.id)
    except oauth.OAuthError:
        return "token_unreadable"
    if not token or not token.get("access_token"):
        return "disconnected"
    return "reauthorization_required" if token.get("reauthorization_required") else "connected"


def describe(db, store, row):
    last = db.scalar(select(ConnectorSyncRun).where(ConnectorSyncRun.connector_id == row.id).order_by(ConnectorSyncRun.id.desc()).limit(1))
    return {"id": row.id, "provider": row.provider, "name": row.name, "scope": row.scope, "supplier": row.supplier,
            "document_type": row.document_type, "connection": connection_state(store, row),
            "sync_interval_minutes": row.sync_interval_minutes, "periodic_sync_active": row.sync_interval_minutes is not None and settings.CONNECTOR_SCHEDULER_ENABLED,
            "created_at": row.created_at, "connected_at": row.connected_at, "disconnected_at": row.disconnected_at,
            "last_sync_at": row.last_sync_at, "last_error": row.last_error, "last_run": run_view(last) if last else None}


def run_view(run):
    return {"id": run.id, "status": run.status, "trigger": run.trigger, "started_at": run.started_at, "finished_at": run.finished_at,
            "pages": run.pages, "created": run.created, "replayed": run.replayed, "rejected": run.rejected,
            "ignored": run.ignored, "bytes": run.bytes_received, "more": run.more, "error_code": run.error_code}


def begin_run(db, row, store, trigger="manual"):
    if connection_state(store, row) != "connected":
        raise ControlError(409, "Connecteur non connecté : autorisez d'abord l'accès.")
    now = _now()
    # Verrou de ligne : deux processus du planificateur ne peuvent pas passer ensemble le contrôle « déjà en cours ».
    db.execute(select(ConnectorConfig.id).where(ConnectorConfig.id == row.id).with_for_update())
    for stale in db.scalars(select(ConnectorSyncRun).where(ConnectorSyncRun.connector_id == row.id, ConnectorSyncRun.status == "running")):
        started = stale.started_at if stale.started_at.tzinfo else stale.started_at.replace(tzinfo=timezone.utc)
        if now - started < STALE_RUN:
            raise ControlError(409, "Une synchronisation est déjà en cours.")
        stale.status, stale.finished_at, stale.error_code = "failed", now, "run_abandoned"
    run = ConnectorSyncRun(connector_id=row.id, status="running", started_at=now, trigger=trigger)
    db.add(run)
    try:
        db.commit()
    except IntegrityError:  # filet de sécurité : index unique partiel « une seule exécution running par connecteur »
        db.rollback()
        raise ControlError(409, "Une synchronisation est déjà en cours.") from None
    return run.id


def _build(provider, http, scope, *, selected_ids=None):
    from backend.app.services.drive_connector import GoogleDrive
    from backend.app.services.graph_connector import GraphDrive, GraphMail

    if provider == "google_drive" and selected_ids is not None:
        return GoogleDrive(http, **scope, selected_ids=selected_ids)
    return {"google_drive": GoogleDrive, "graph_drive": GraphDrive, "graph_mail": GraphMail}[provider](http, **scope)


async def execute_run(sessions, store, connector_id, run_id, storage, *, client_factory, oauth_client_factory=None, max_pages=5, pause=None, selected_ids=None):
    """Exécute au plus ``max_pages`` pages, puis ferme TOUJOURS l'historique (réussite, échec classé ou interruption)."""
    max_pages = max(1, min(int(max_pages), MAX_PAGES_LIMIT))
    totals = dict(pages=0, created=0, replayed=0, rejected=0, ignored=0, bytes_received=0, more=False)
    error_code = None
    try:
        with sessions() as db:
            row = get_config(db, connector_id)
            provider, scope, supplier, doc_type = row.provider, dict(row.scope), row.supplier, DocumentType(row.document_type)
        supplier_token = oauth.TokenSupplier(store, provider, connector_id, oauth_client_factory or (lambda: httpx.Client(timeout=httpx.Timeout(20, connect=5), trust_env=False)))
        async with client_factory() as client:
            kwargs = {"pause": pause} if pause else {}
            connector = _build(provider, ProviderHTTP(client, supplier_token, **kwargs), scope, selected_ids=selected_ids)
            for _ in range(max_pages):
                result = await sync_page(sessions, connector, storage, supplier=supplier, document_type=doc_type)
                totals["pages"] += 1
                for key, source in (("created", "created"), ("replayed", "replayed"), ("rejected", "rejected"), ("ignored", "ignored"), ("bytes_received", "bytes")):
                    totals[key] += result[source]
                totals["more"] = bool(result["more"])
                if not result["more"]:
                    break
    except ProviderError as error:
        error_code = error.code
    except oauth.OAuthError as error:
        error_code = error.code
    except Exception:  # noqa: BLE001 - l'historique doit toujours être fermé ; le détail n'est pas exposé
        error_code = "sync_internal_error"
    finally:
        with sessions.begin() as db:
            run = db.get(ConnectorSyncRun, run_id)
            row = db.get(ConnectorConfig, connector_id)
            run.finished_at, run.status, run.error_code = _now(), "failed" if error_code else "succeeded", error_code
            for key, value in totals.items():
                setattr(run, key, value)
            if row is not None:
                row.last_error = error_code
                if not error_code:
                    row.last_sync_at = run.finished_at
    return {"status": "failed" if error_code else "succeeded", "error_code": error_code, **totals}


def history(db, connector_id, limit=20, offset=0):
    rows = db.scalars(select(ConnectorSyncRun).where(ConnectorSyncRun.connector_id == connector_id)
                      .order_by(ConnectorSyncRun.id.desc()).limit(limit).offset(offset)).all()
    return [run_view(r) for r in rows]


def stats(db, connector_id):
    q = select(func.count(), func.coalesce(func.sum(ConnectorSyncRun.created), 0), func.coalesce(func.sum(ConnectorSyncRun.replayed), 0),
               func.coalesce(func.sum(ConnectorSyncRun.rejected), 0), func.coalesce(func.sum(ConnectorSyncRun.bytes_received), 0)).where(
        ConnectorSyncRun.connector_id == connector_id, ConnectorSyncRun.status != "running")
    runs, created, replayed, rejected, received = db.execute(q).one()
    failed = db.scalar(select(func.count()).where(ConnectorSyncRun.connector_id == connector_id, ConnectorSyncRun.status == "failed")) or 0
    errors = {}
    for code in db.scalars(select(ConnectorSyncRun.error_code).where(ConnectorSyncRun.connector_id == connector_id,
                                                                   ConnectorSyncRun.error_code.is_not(None)).order_by(ConnectorSyncRun.id.desc()).limit(100)):
        errors[code] = errors.get(code, 0) + 1
    return {"runs": runs, "failed_runs": failed, "documents_created": int(created), "documents_replayed": int(replayed),
            "documents_rejected": int(rejected), "bytes_received": int(received), "error_codes": errors}


# ------------------------------------------------------------------ synchronisation périodique (P3.11), désactivée par défaut
MIN_INTERVAL_MINUTES, MAX_INTERVAL_MINUTES = 15, 1440


def set_schedule(db, row, minutes):
    """``None`` désactive. Un intervalle ne déclenche rien tant que CONNECTOR_SCHEDULER_ENABLED n'est pas vrai (double verrou)."""
    if minutes is not None and (isinstance(minutes, bool) or not isinstance(minutes, int) or not MIN_INTERVAL_MINUTES <= minutes <= MAX_INTERVAL_MINUTES):
        raise ControlError(422, f"Intervalle entre {MIN_INTERVAL_MINUTES} et {MAX_INTERVAL_MINUTES} minutes, ou nul pour désactiver.")
    row.sync_interval_minutes = minutes
    db.commit()
    return row


def due_connectors(db, now=None):
    now = now or _now()
    due = []
    for row in db.scalars(select(ConnectorConfig).where(ConnectorConfig.sync_interval_minutes.is_not(None)).order_by(ConnectorConfig.created_at)):
        last = db.scalar(select(func.max(ConnectorSyncRun.started_at)).where(ConnectorSyncRun.connector_id == row.id))
        if last is not None and last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        # Une exécution échouée compte aussi : la reprise suit la cadence normale (pas de martèlement d'un fournisseur en erreur).
        if last is None or now - last >= timedelta(minutes=row.sync_interval_minutes):
            due.append(row.id)
    return due


async def run_due(sessions, store, storage, *, client_factory, oauth_client_factory=None, now=None, max_pages=5, pause=None):
    """Un passage du planificateur : exécute séquentiellement les connecteurs échus et connectés. Même garde de concurrence que le
    déclenchement manuel (begin_run : 409 si une exécution est en cours ou si le connecteur n'est pas connecté -> ignoré, jamais forcé)."""
    outcome = {"ran": [], "skipped": []}
    with sessions() as db:
        ids = due_connectors(db, now)
    for connector_id in ids:
        with sessions() as db:
            row = db.get(ConnectorConfig, connector_id)
            try:
                run_id = begin_run(db, row, store, trigger="scheduled")
            except ControlError as error:
                outcome["skipped"].append({"connector_id": connector_id, "reason": error.message})
                continue
        await execute_run(sessions, store, connector_id, run_id, storage, client_factory=client_factory,
                          oauth_client_factory=oauth_client_factory, max_pages=max_pages, pause=pause)
        outcome["ran"].append({"connector_id": connector_id, "run_id": run_id})
    return outcome
