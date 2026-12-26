"""Durable polling, provider HTTP and a local entry point for external ingestion."""

import argparse
import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
from io import BytesIO
import json
import logging
import os
from pathlib import Path
import re
from typing import Callable
from urllib.parse import unquote, urlsplit

import httpx
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from backend.app.schemas.document import DocumentType
from backend.app.services.document_file_service import MEDIA_TYPES, MAX_FILE_SIZE


LOGGER = logging.getLogger(__name__)
MAX_CURSOR_LENGTH = 16384
AUTHENTICATED_PROVIDERS = {"google_drive", "graph_drive", "graph_mail"}
UPLOAD_MEDIA_TYPES = set(MEDIA_TYPES.values())


class ProviderError(RuntimeError):
    def __init__(self, code, *, status=None, delay=0):
        super().__init__(code)
        self.code, self.status, self.delay = code, status, delay


class RejectedDocument(ValueError):
    """A provider event with a durable rejection instead of a retry."""


def url_for_host(url, host):
    try:
        parts = urlsplit(url)
        decoded = unquote(parts.path)
        valid = (parts.scheme == "https" and parts.hostname == host and parts.port in (None, 443)
                 and parts.username is None and parts.password is None and not parts.fragment
                 and "\\" not in decoded and not any(ch.isspace() or ord(ch) < 32 for ch in url)
                 and not any(piece in {".", ".."} for piece in decoded.split("/")))
    except ValueError:
        valid = False
    if not valid:
        raise ProviderError("unsafe_provider_url")
    return parts


def retry_delay(value, attempt):
    if value:
        try:
            return max(0, int(value))
        except ValueError:
            try:
                stamp = parsedate_to_datetime(value)
                if stamp.tzinfo is None:
                    stamp = stamp.replace(tzinfo=timezone.utc)
                return max(0, (stamp - datetime.now(timezone.utc)).total_seconds())
            except (ValueError, TypeError, OverflowError):
                pass
    return 2 ** attempt


class ProviderHTTP:
    """Bounded GETs. Bearer tokens are never sent to a download redirect."""

    def __init__(self, client, token_supplier=None, *, pause=asyncio.sleep):
        self.client, self.token_supplier, self.pause = client, token_supplier, pause

    async def get(self, url, host, *, limit, params=None, headers=None, redirect_host=None):
        url_for_host(url, host)
        auth_headers = {"Accept-Encoding": "identity", **(headers or {})}
        if self.token_supplier is not None:
            auth_headers["Authorization"] = f"Bearer {self.token_supplier()}"
        renewed = False
        attempt = 0
        redirects = 0
        while True:
            try:
                async with self.client.stream("GET", url, params=params, headers=auth_headers,
                                              follow_redirects=False) as response:
                    status = response.status_code
                    if status == 200:
                        length = response.headers.get("Content-Length", "")
                        if length.isdecimal() and int(length) > limit:
                            raise ProviderError("provider_size_limit")
                        body = bytearray()
                        async for chunk in response.aiter_bytes(chunk_size=65536):
                            if len(body) + len(chunk) > limit:
                                raise ProviderError("provider_size_limit")
                            body.extend(chunk)
                        return bytes(body), response.headers
                    if status in (301, 302, 303, 307, 308) and redirect_host is not None and redirects < 2:
                        candidate = response.headers.get("Location", "")
                        try:
                            destination = urlsplit(candidate).hostname
                        except ValueError:
                            destination = None
                        if destination is None or not redirect_host(destination):
                            raise ProviderError("unsafe_provider_redirect")
                        url_for_host(candidate, destination)
                        url, params, auth_headers = candidate, None, {"Accept-Encoding": "identity"}
                        redirects += 1
                        continue
                    if status == 401 and not renewed and "Authorization" in auth_headers:
                        updated = f"Bearer {getattr(self.token_supplier, 'after_refusal', self.token_supplier)()}"
                        renewed = True
                        if updated != auth_headers["Authorization"]:
                            auth_headers["Authorization"] = updated
                            continue
                    if status != 429 and not 500 <= status < 600:
                        code = {401: "oauth_expired", 403: "provider_permission", 410: "provider_cursor_expired"}.get(
                            status, "provider_http_error",
                        )
                        raise ProviderError(code, status=status)
                    delay = retry_delay(response.headers.get("Retry-After"), attempt)
                    error = ProviderError("provider_rate_limit" if status == 429 else "provider_unavailable",
                                          status=status, delay=delay)
            except httpx.TimeoutException:
                error = ProviderError("provider_timeout")
            except httpx.TransportError:
                error = ProviderError("provider_network_error")
            if attempt >= 2 or error.delay > 3:
                raise error
            await self.pause(max(error.delay, 2 ** attempt))
            attempt += 1

    async def json(self, url, host, **kwargs):
        body, headers = await self.get(url, host, limit=2 * 1024 * 1024, **kwargs)
        try:
            data = json.loads(body)
            if isinstance(data, dict):
                return data, headers
        except (ValueError, RecursionError):
            pass
        raise ProviderError("provider_invalid_json")

    async def file(self, url, host, *, limit=MAX_FILE_SIZE, **kwargs):
        try:
            content, _ = await self.get(url, host, limit=limit, **kwargs)
            return content
        except ProviderError as error:
            if error.code == "provider_size_limit":
                raise RejectedDocument("Document distant trop volumineux.") from None
            if error.status == 404:
                raise RejectedDocument("Document distant introuvable.") from None
            raise


@dataclass(frozen=True)
class RemoteEvent:
    remote_id: str
    revision: str
    name: str
    download: Callable | None = field(default=None, repr=False)
    provenance: dict = field(default_factory=dict)
    rejection: str | None = None
    removal: bool = False


@dataclass(frozen=True)
class RemotePage:
    cursor: str
    more: bool
    events: tuple[RemoteEvent, ...] = ()


def remote_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.!@=+-]{1,512}", value) or value in {".", ".."}:
        raise ProviderError("provider_invalid_identity")
    return value


def bounded_cursor(value):
    if not isinstance(value, str) or not 1 <= len(value) <= MAX_CURSOR_LENGTH or "\x00" in value:
        raise ProviderError("provider_invalid_cursor")
    return value


def page_objects(payload, key):
    records = payload.get(key)
    if not isinstance(records, list) or any(not isinstance(item, dict) for item in records):
        raise ProviderError("provider_invalid_page")
    return records


def identity(*parts):
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode("ascii")).hexdigest()


def _checkpoint(sessions, key, provider):
    from backend.app.models.ingestion_job import IngestionSource

    with sessions.begin() as db:
        dialect = db.get_bind().dialect.name
        insert = {"sqlite": sqlite_insert, "postgresql": postgres_insert}[dialect]
        db.execute(insert(IngestionSource).values(key=key, provider=provider, generation=0).on_conflict_do_nothing(
            index_elements=[IngestionSource.key],
        ))
        return db.execute(select(IngestionSource.cursor, IngestionSource.generation).where(
            IngestionSource.key == key,
        )).one()


def _finish(sessions, key, generation, *, cursor=None, error=None):
    from backend.app.models.ingestion_job import IngestionSource

    values = {"last_error": error}
    if error is None:
        values.update(cursor=bounded_cursor(cursor), generation=generation + 1,
                      last_success_at=datetime.now(timezone.utc))
    with sessions.begin() as db:
        return db.execute(update(IngestionSource).where(
            IngestionSource.key == key, IngestionSource.generation == generation,
        ).values(**values)).rowcount == 1


async def sync_page(sessions, connector, storage, *, supplier, document_type=DocumentType.INVOICE):
    """Commit every receipt before advancing the checkpoint with compare-and-swap."""
    from backend.app.services import ingestion_batch_service as batches

    if not isinstance(supplier, str) or not supplier.strip() or len(supplier) > 200 or "\x00" in supplier:
        raise ValueError("Fournisseur invalide.")
    key = identity(connector.provider, connector.scope)
    cursor, generation = await run_in_threadpool(_checkpoint, sessions, key, connector.provider)
    counts = dict(created=0, rejected=0, replayed=0, ignored=0, bytes=0, batches=[])
    try:
        page = await connector.page(cursor)
        bounded_cursor(page.cursor)
        if page.more and page.cursor == cursor:
            raise ProviderError("provider_cursor_not_advancing")
        for event in page.events:
            batch_key = f"external:{key}:{identity(event.remote_id, event.revision)}"
            with sessions() as db:
                prior = await run_in_threadpool(batches.external_receipt, db, batch_key)
                if prior is not None:
                    counts["replayed"] += 1
                    continue
                if event.removal and not await run_in_threadpool(
                    batches.known_external_document, db, key, event.remote_id,
                ):
                    counts["ignored"] += 1
                    continue
                provenance = {**event.provenance, "provider": connector.provider, "source_key": key,
                              "remote_id": event.remote_id, "revision": event.revision}
                rejection, content = event.rejection, None
                if rejection is None:
                    try:
                        content = await event.download()
                        counts["bytes"] += len(content)
                    except RejectedDocument as error:
                        rejection = str(error)
                if rejection is not None:
                    batch_id, replayed = await run_in_threadpool(
                        batches.record_external_rejection, db, batch_key, event.name, provenance, rejection,
                    )
                else:
                    with BytesIO(content) as binary:
                        batch_id, replayed = await batches.submit_batch(
                            db, [UploadFile(binary, filename=event.name)], document_type=document_type,
                            supplier=supplier, upload_dir=storage, idempotency_key=batch_key, external=provenance,
                        )
                summary = await run_in_threadpool(batches.read_batch, db, batch_id)
            counts["batches"].append(batch_id)
            counts["replayed" if replayed else "created" if summary["job_count"] else "rejected"] += 1
        advanced = await run_in_threadpool(_finish, sessions, key, generation, cursor=page.cursor)
        return {**counts, "more": page.more or not advanced}
    except ProviderError as error:
        await run_in_threadpool(_finish, sessions, key, generation, error=error.code)
        raise
    except (OSError, SQLAlchemyError):
        await run_in_threadpool(_finish, sessions, key, generation, error="local_storage_unavailable")
        raise


def file_token(path):
    def provide():
        try:
            with path.open("rb") as stream:
                data = stream.read(16385)
            token = data.decode("ascii").strip()
        except (OSError, UnicodeError):
            raise ProviderError("oauth_token_unavailable") from None
        if not re.fullmatch(r"[A-Za-z0-9._~+/=-]{1,16384}", token):
            raise ProviderError("oauth_token_unavailable")
        return token
    return provide


async def run_connector(args, config, sessions, storage, token_supplier):
    from backend.app.services.drive_connector import GoogleDrive
    from backend.app.services.graph_connector import GraphDrive, GraphMail
    from backend.app.services.huggingface_connector import HuggingFace

    async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=5), trust_env=False) as client:
        http = ProviderHTTP(client, token_supplier)
        connectors = {"huggingface": HuggingFace, "google_drive": GoogleDrive,
                      "graph_drive": GraphDrive, "graph_mail": GraphMail}
        connector = connectors[args.provider](http, **config)
        while True:
            try:
                result = await sync_page(sessions, connector, storage, supplier=args.supplier,
                                         document_type=DocumentType(args.document_type))
            except ProviderError as error:
                LOGGER.warning("%s", error.code)
                if error.code in {"provider_cursor_expired", "unsafe_provider_url", "unsafe_provider_redirect",
                                  "provider_revision_mismatch", "provider_permission", "provider_source_removed",
                                  "provider_dataset_not_authorized"} or not args.poll:
                    return 1
                await asyncio.sleep(max(args.poll, error.delay))
                continue
            except (OSError, SQLAlchemyError):
                LOGGER.warning("local_storage_unavailable")
                return 1
            print(json.dumps(result, default=str), flush=True)
            if not result["more"]:
                if not args.poll:
                    return 0
                await asyncio.sleep(args.poll)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=["huggingface", *sorted(AUTHENTICATED_PROVIDERS)])
    parser.add_argument("source_config", type=Path, help="Fichier JSON local avec la portée autorisée.")
    parser.add_argument("--token-file", type=Path, help="Jeton d'accès local renouvelé par un client OAuth autorisé.")
    parser.add_argument("--supplier", required=True)
    parser.add_argument("--document-type", choices=[item.value for item in DocumentType], default="invoice")
    parser.add_argument("--poll", type=int, choices=range(15, 301), metavar="15..300")
    args = parser.parse_args()
    for logger_name in ("httpx", "httpcore"):
        logging.getLogger(logger_name).setLevel(logging.WARNING)
    config_env = Path(os.environ.get("VERIFLOW_ENV_FILE", ""))
    if not config_env.is_absolute():
        parser.error("VERIFLOW_ENV_FILE doit désigner une configuration externe.")
    resolved = config_env.resolve()
    if (resolved.is_relative_to(Path(__file__).resolve().parents[3])
            or any(part.casefold().startswith("onedrive") for part in resolved.parts)
            or not resolved.is_file()):
        parser.error("VERIFLOW_ENV_FILE doit se trouver hors du projet et de OneDrive.")
    if bool(args.token_file) != (args.provider in AUTHENTICATED_PROVIDERS):
        parser.error("Un fichier de jeton est requis uniquement pour une source OAuth.")
    if args.provider == "huggingface" and args.document_type != "invoice":
        parser.error("Seules les factures sont sélectionnées dans le jeu Hugging Face autorisé.")
    if args.poll and args.provider == "huggingface":
        parser.error("Un lot Hugging Face figé se lance sans polling.")
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url
    from sqlalchemy.orm import sessionmaker
    from backend.app.core.config import settings
    from backend.app.services.ingestion_stream import PROTECTED_PORTS, isolated_path

    url = make_url(settings.DATABASE_URL)
    if (settings.APP_ENV not in {"local", "test"} or settings.UPLOAD_DIR is None
            or url.drivername != "postgresql+psycopg" or url.host != "127.0.0.1"
            or url.port is None or url.port in PROTECTED_PORTS or url.query or settings.SQL_ECHO):
        parser.error("PostgreSQL local isolé, UPLOAD_DIR explicite et SQL_ECHO désactivé requis.")
    try:
        storage = isolated_path(settings.UPLOAD_DIR, must_exist=False)
        config_path = isolated_path(args.source_config.parent) / args.source_config.name
        if config_path.resolve() != config_path or config_path.is_symlink():
            raise ValueError
        with config_path.open("rb") as stream:
            raw = stream.read(16385)
        if len(raw) > 16384:
            raise ValueError
        config = json.loads(raw)
        token_supplier = None
        if args.token_file:
            token_parent = isolated_path(args.token_file.parent)
            path = token_parent / args.token_file.name
            if path.resolve() != path or not path.is_file() or path.is_symlink():
                raise ValueError
            token_supplier = file_token(path)
        engine = create_engine(url, connect_args={"hostaddr": "127.0.0.1"}, hide_parameters=True)
        try:
            return asyncio.run(run_connector(args, config, sessionmaker(engine), storage, token_supplier))
        finally:
            engine.dispose()
    except (ValueError, TypeError, OSError, ProviderError):
        parser.error("Configuration source ou fichier local invalide.")
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
