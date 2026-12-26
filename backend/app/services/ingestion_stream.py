"""Poll a private, non-recursive inbox for atomically published *.ready files."""

import argparse
import asyncio
import logging
import os
from pathlib import Path
import signal
import stat
from tempfile import SpooledTemporaryFile
from threading import Event

from sqlalchemy.exc import SQLAlchemyError
from starlette.datastructures import UploadFile
from starlette.concurrency import run_in_threadpool

from backend.app.schemas.document import DocumentType
from backend.app.services import ingestion_batch_service as batches
from backend.app.services.document_file_service import DEFAULT_UPLOAD_DIR, MAX_FILE_SIZE


LOG = logging.getLogger(__name__)
PROTECTED_PORTS = {5432, 55432, 55433, 45434}


def _reparse(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def isolated_path(path: Path, *, must_exist=True) -> Path:
    if not path.is_absolute() or any(
        part.casefold().startswith("onedrive") for part in path.parts
    ):
        raise ValueError("Chemin absolu hors OneDrive requis.")
    resolved = path.resolve(strict=must_exist)
    project = DEFAULT_UPLOAD_DIR.parent
    if resolved.is_relative_to(project) or project.is_relative_to(resolved) or resolved != path:
        raise ValueError("Le chemin doit être isolé du projet et sans lien.")
    if any(_reparse(parent.lstat()) for parent in (path, *path.parents) if parent.exists()):
        raise ValueError("Les liens et points de réanalyse sont refusés.")
    if must_exist and not resolved.is_dir():
        raise ValueError("Un répertoire existant est requis.")
    return resolved


def _signature(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _regular(info):
    return not _reparse(info) and stat.S_ISREG(info.st_mode) and info.st_nlink == 1


def _snapshot(path, initial, snapshot):
    """Never pass a live inbox file to validation or persistence."""
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as source:
        opened = os.fstat(source.fileno())
        current = path.lstat()
        expected = _signature(initial)
        if not _regular(opened) or not _regular(current):
            return False
        if _signature(opened) != expected or _signature(current) != expected:
            return False
        if initial.st_size <= MAX_FILE_SIZE:
            while chunk := source.read(min(1024 * 1024, MAX_FILE_SIZE + 1 - snapshot.tell())):
                snapshot.write(chunk)
            if snapshot.tell() != initial.st_size:
                return False
        final = path.lstat()
        if not _regular(final) or _signature(final) != expected or _signature(os.fstat(source.fileno())) != expected:
            return False
    snapshot.seek(0)
    return True


async def scan_once(sessions, inbox, storage, *, document_type, supplier, receipts=None):
    """Return newly persisted receipts. Unstable or unreadable publications can be retried."""
    inbox = isolated_path(inbox)
    storage = isolated_path(storage, must_exist=False)
    if inbox.is_relative_to(storage) or storage.is_relative_to(inbox):
        raise ValueError("Le dossier surveillé et le stockage doivent être distincts.")
    # This cache is only an optimization. PostgreSQL arbitrates replays after restart.
    receipts = {} if receipts is None else receipts
    observed = {}
    new = []
    for path in sorted(inbox.iterdir()):
        if not path.name.endswith(".ready"):
            continue
        name = "".join(char for char in path.name.removesuffix(".ready") if char.isprintable())
        name = name[:255] or "document"
        try:
            initial = path.lstat()
            signature = _signature(initial)
            if receipts.get(path.name) == signature:
                observed[path.name] = signature
                continue
            with sessions() as db, SpooledTemporaryFile(max_size=1024 * 1024) as snapshot:
                if not _regular(initial):
                    result = await run_in_threadpool(batches.record_stream_rejection, db, name,
                                                    "Lien ou fichier non autorisé.", signature)
                elif not await run_in_threadpool(_snapshot, path, initial, snapshot):
                    LOG.warning("Publication modifiée pendant la lecture, nouvel essai au prochain passage.")
                    continue
                elif initial.st_size > MAX_FILE_SIZE:
                    result = await run_in_threadpool(batches.record_stream_rejection, db, name,
                                                    "Le fichier dépasse 10 Mo.", signature)
                else:
                    result = await batches.submit_batch(
                        db, [UploadFile(snapshot, filename=name)], document_type=document_type,
                        supplier=supplier, upload_dir=storage, idempotency_key=None, stream=True,
                    )
                batch_id, replayed = result
            observed[path.name] = signature
            if not replayed:
                new.append(batch_id)
                LOG.info("Publication enregistrée dans le lot %s.", batch_id)
        except (OSError, SQLAlchemyError):
            LOG.warning("Publication non enregistrée, nouvel essai au prochain passage.")
    receipts.clear()
    receipts.update(observed)
    return new


def main():
    parser = argparse.ArgumentParser(description="Connecteur d'arrivée local de VeriFlow X")
    parser.add_argument("inbox", type=Path)
    parser.add_argument("--document-type", type=DocumentType, default=DocumentType.INVOICE)
    parser.add_argument("--supplier", required=True)
    parser.add_argument("--poll-seconds", type=int, default=3, choices=range(1, 61), metavar="1..60")
    args = parser.parse_args()
    if not 1 <= len(args.supplier.strip()) <= 200 or "\x00" in args.supplier:
        parser.error("Fournisseur invalide.")
    if not os.environ.get("VERIFLOW_ENV_FILE"):
        parser.error("VERIFLOW_ENV_FILE doit désigner la configuration isolée.")
    from sqlalchemy.engine import make_url
    from backend.app.core.config import settings
    from backend.app.db.database import SessionLocal

    url = make_url(settings.DATABASE_URL)
    if (settings.APP_ENV not in {"local", "test"} or settings.UPLOAD_DIR is None
            or url.drivername != "postgresql+psycopg" or url.host != "127.0.0.1"
            or url.port is None or url.port in PROTECTED_PORTS or url.query):
        parser.error("PostgreSQL local isolé et UPLOAD_DIR explicite requis.")
    stop = Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    logging.basicConfig(level=logging.INFO)
    receipts = {}
    with asyncio.Runner() as runner:
        while not stop.is_set():
            runner.run(scan_once(SessionLocal, args.inbox, settings.UPLOAD_DIR,
                                 document_type=args.document_type, supplier=args.supplier.strip(),
                                 receipts=receipts))
            stop.wait(args.poll_seconds)


if __name__ == "__main__":
    main()
