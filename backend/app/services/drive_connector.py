"""Google Drive incremental changes for an explicitly selected folder."""

import hashlib
import re

from backend.app.services.document_file_service import MAX_FILE_SIZE
from backend.app.services.external_ingestion import (
    ProviderError, RejectedDocument, RemoteEvent, RemotePage, UPLOAD_MEDIA_TYPES,
    bounded_cursor, identity, page_objects, remote_id,
)


HOST = "www.googleapis.com"
BASE = f"https://{HOST}/drive/v3"
METADATA = "id,name,mimeType,parents,trashed,driveId,version,headRevisionId,md5Checksum,size"


class GoogleDrive:
    provider = "google_drive"

    def __init__(self, http, *, folder_id, drive_id=None, selected_ids=None):
        self.http = http
        self.folder_id = remote_id(folder_id)
        self.drive_id = remote_id(drive_id) if drive_id is not None else None
        self.scope = (self.drive_id, self.folder_id)
        self.verified_folder = False
        self.selected_ids = tuple(dict.fromkeys(remote_id(value) for value in selected_ids)) if selected_ids is not None else None

    async def _file(self, file_id):
        answer, _ = await self.http.json(f"{BASE}/files/{file_id}", HOST, params={
            "fields": METADATA, "supportsAllDrives": "true",
        })
        if answer.get("id") != file_id:
            raise ProviderError("provider_invalid_identity")
        return answer

    def _in_scope(self, metadata):
        parents = metadata.get("parents")
        return (isinstance(parents, list) and self.folder_id in parents and not metadata.get("trashed")
                and metadata.get("driveId") == self.drive_id)

    async def _within_scope(self, folder_id):
        """Check folder ancestry through provider metadata before exposing a listing."""
        pending, seen = [(remote_id(folder_id), 0)], set()
        while pending and len(seen) < 64:
            current, depth = pending.pop()
            if current == self.folder_id:
                return True
            if current in seen or depth >= 32:
                continue
            seen.add(current)
            metadata = await self._file(current)
            if metadata.get("trashed") or metadata.get("mimeType") != "application/vnd.google-apps.folder" or metadata.get("driveId") != self.drive_id:
                continue
            parents = metadata.get("parents")
            if isinstance(parents, list):
                pending.extend((remote_id(item), depth + 1) for item in parents)
        return False

    async def list_children(self, parent_id, page_token=None):
        parent_id = remote_id(parent_id)
        parent = await self._file(parent_id)
        if (parent.get("trashed") or parent.get("mimeType") != "application/vnd.google-apps.folder"
                or parent.get("driveId") != self.drive_id or parent_id != self.folder_id and not await self._within_scope(parent_id)):
            raise ProviderError("provider_permission")
        scope = {"driveId": self.drive_id} if self.drive_id else {}
        pagination = {"pageToken": bounded_cursor(page_token)} if page_token else {}
        result, _ = await self.http.json(f"{BASE}/files", HOST, params={
            **pagination,
            **scope, "q": f"'{parent_id}' in parents and trashed = false", "pageSize": 100,
            "orderBy": "folder,name", "supportsAllDrives": "true", "includeItemsFromAllDrives": "true",
            "fields": "nextPageToken,files(id,name,mimeType,size,modifiedTime,parents,driveId,trashed)",
        })
        files = page_objects(result, "files")
        visible = []
        for item in files:
            if item.get("trashed") or parent_id not in item.get("parents", []):
                continue
            if item.get("driveId") != self.drive_id:
                continue
            mime = item.get("mimeType")
            if mime != "application/vnd.google-apps.folder" and mime not in UPLOAD_MEDIA_TYPES:
                continue
            visible.append({key: item.get(key) for key in ("id", "name", "mimeType", "size", "modifiedTime")})
        next_token = result.get("nextPageToken")
        return {"items": visible, "next_page_token": bounded_cursor(next_token) if next_token is not None else None}

    @staticmethod
    def _revision(file):
        checksum = file.get("md5Checksum")
        if isinstance(checksum, str) and re.fullmatch(r"[0-9a-fA-F]{32}", checksum):
            return f"md5:{checksum.lower()}"
        version = file.get("headRevisionId") or file.get("version")
        if not isinstance(version, (str, int)) or isinstance(version, bool) or not 1 <= len(str(version)) <= 300:
            raise ProviderError("provider_version_missing")
        return str(version)

    async def _download(self, file_id, revision):
        try:
            before = await self._file(file_id)
            if not self._in_scope(before) or before.get("mimeType") not in UPLOAD_MEDIA_TYPES:
                raise RejectedDocument("Document Google Drive déplacé ou hors périmètre.")
            if self._revision(before) != revision:
                raise RejectedDocument("Version Google Drive remplacée.")
            data = await self.http.file(f"{BASE}/files/{file_id}", HOST,
                                        params={"alt": "media", "supportsAllDrives": "true"})
            after = await self._file(file_id)
        except ProviderError as error:
            if error.status == 404:
                raise RejectedDocument("Document Google Drive introuvable.") from None
            raise
        if not self._in_scope(after) or self._revision(after) != revision:
            raise RejectedDocument("Document Google Drive modifié pendant la lecture.")
        if revision.startswith("md5:") and hashlib.md5(data, usedforsecurity=False).hexdigest() != revision[4:]:
            raise ProviderError("provider_content_changed")
        return data

    def _event(self, change, cursor):
        metadata = change.get("file")
        if change.get("changeType") == "drive":
            return None
        file_id = remote_id(change.get("fileId"))
        if change.get("removed") or (isinstance(metadata, dict) and metadata.get("trashed")):
            return RemoteEvent(file_id, f"removed:{identity(cursor)}", "document",
                               rejection="Document Google Drive supprimé ou inaccessible.", removal=True)
        if not isinstance(metadata, dict) or metadata.get("id") != file_id:
            raise ProviderError("provider_invalid_page")
        if not self._in_scope(metadata):
            return RemoteEvent(file_id, f"removed:{identity(cursor)}", "document",
                               rejection="Document Google Drive déplacé hors du dossier.", removal=True)
        mime = metadata.get("mimeType")
        if mime == "application/vnd.google-apps.folder":
            return None
        name = metadata.get("name")
        if not isinstance(name, str) or not name:
            raise ProviderError("provider_invalid_page")
        revision = self._revision(metadata) if mime in UPLOAD_MEDIA_TYPES else str(metadata.get("version", "unsupported"))
        provenance = {"folder_id": self.folder_id, "drive_id": self.drive_id,
                      "provider_version": metadata.get("version"), "head_revision_id": metadata.get("headRevisionId")}
        if mime not in UPLOAD_MEDIA_TYPES or str(metadata.get("size")).isdigit() and int(metadata["size"]) > MAX_FILE_SIZE:
            return RemoteEvent(file_id, revision, name, provenance=provenance,
                               rejection="Format ou taille Google Drive non autorisé.")

        async def download():
            return await self._download(file_id, revision)

        return RemoteEvent(file_id, revision, name, download, provenance)

    async def page(self, cursor):
        if not self.verified_folder:
            folder = await self._file(self.folder_id)
            if (folder.get("trashed") or folder.get("mimeType") != "application/vnd.google-apps.folder"
                    or folder.get("driveId") != self.drive_id):
                raise ProviderError("provider_permission")
            self.verified_folder = True
        if self.selected_ids is not None:
            token = cursor
            if token is None:
                scope = {"driveId": self.drive_id} if self.drive_id else {}
                result, _ = await self.http.json(f"{BASE}/changes/startPageToken", HOST,
                                                 params={**scope, "supportsAllDrives": "true"})
                token = bounded_cursor(result.get("startPageToken"))
            events = []
            for file_id in self.selected_ids:
                metadata = await self._file(file_id)
                if not self._in_scope(metadata):
                    raise ProviderError("provider_permission")
                event = self._event({"fileId": file_id, "file": metadata}, token)
                if event is not None:
                    events.append(event)
            return RemotePage(token, False, tuple(events))
        scope = {"driveId": self.drive_id} if self.drive_id else {}
        if cursor is None:
            result, _ = await self.http.json(f"{BASE}/changes/startPageToken", HOST,
                                             params={**scope, "supportsAllDrives": "true"})
            return RemotePage(bounded_cursor(result.get("startPageToken")), False)
        result, _ = await self.http.json(f"{BASE}/changes", HOST, params={
            **scope, "pageToken": bounded_cursor(cursor), "pageSize": 25, "supportsAllDrives": "true",
            "includeRemoved": "true", "includeItemsFromAllDrives": "true",
            "fields": f"nextPageToken,newStartPageToken,changes(changeType,fileId,removed,file({METADATA}))",
        })
        later, final = result.get("nextPageToken"), result.get("newStartPageToken")
        if (later is None) == (final is None):
            raise ProviderError("provider_invalid_page")
        next_cursor = bounded_cursor(later if later is not None else final)
        events = tuple(event for change in page_objects({"changes": result.get("changes", [])}, "changes")
                       if (event := self._event(change, cursor)) is not None)
        return RemotePage(next_cursor, later is not None, events)
