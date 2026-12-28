"""In-process controller for the existing isolated local inbox watcher."""

import asyncio
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from backend.app.schemas.document import DocumentType
from backend.app.services import ingestion_stream


class LocalWatcher:
    def __init__(self):
        self._task = None
        self._stop = None
        self._inbox = None
        self._supplier = None
        self._document_type = DocumentType.INVOICE
        self._poll_seconds = 3
        self._receipts = {}
        self._error = None
        self._received = 0

    def status(self):
        running = self._task is not None and not self._task.done()
        return {"state": "running" if running else "error" if self._error else "stopped",
                "inbox_name": self._inbox.name if self._inbox else None,
                "document_type": self._document_type.value, "supplier": self._supplier,
                "poll_seconds": self._poll_seconds, "received": self._received, "last_error": self._error}

    async def start(self, inbox, storage, *, supplier, document_type, poll_seconds):
        if self._task is not None and not self._task.done():
            raise RuntimeError("watcher_already_running")
        if not 1 <= len(supplier.strip()) <= 200 or "\x00" in supplier:
            raise ValueError("supplier_invalid")
        kind = DocumentType(document_type)
        safe_inbox = ingestion_stream.isolated_path(Path(inbox))
        safe_storage = ingestion_stream.isolated_path(Path(storage), must_exist=False)
        if safe_inbox.is_relative_to(safe_storage) or safe_storage.is_relative_to(safe_inbox):
            raise ValueError("watcher_path_conflict")
        if not 1 <= poll_seconds <= 60:
            raise ValueError("poll_interval_invalid")
        self._inbox, self._supplier, self._document_type = safe_inbox, supplier.strip(), kind
        self._poll_seconds, self._receipts, self._error = poll_seconds, {}, None
        self._stop = asyncio.Event()
        self._task = asyncio.create_task(self._run(safe_storage), name="local-inbox-watcher")
        return self.status()

    async def _run(self, storage):
        from backend.app.db.database import SessionLocal

        while not self._stop.is_set():
            try:
                batches = await ingestion_stream.scan_once(
                    SessionLocal, self._inbox, storage, document_type=self._document_type,
                    supplier=self._supplier, receipts=self._receipts,
                )
                self._received += len(batches)
                self._error = None
            except (OSError, ValueError, SQLAlchemyError):
                self._error = "local_watcher_unavailable"
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self._poll_seconds)
            except TimeoutError:
                pass

    async def stop(self):
        if self._task is not None and not self._task.done():
            self._stop.set()
            await self._task
        self._task = self._stop = None
        return self.status()


WATCHER = LocalWatcher()
