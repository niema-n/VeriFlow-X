"""Folder-scoped Microsoft Graph delta polling for OneDrive and Outlook."""

import re
from urllib.parse import quote, unquote

from backend.app.services.document_file_service import MAX_FILE_SIZE
from backend.app.services.external_ingestion import (
    ProviderError, RejectedDocument, RemoteEvent, RemotePage, UPLOAD_MEDIA_TYPES,
    bounded_cursor, identity, page_objects, remote_id, url_for_host,
)


HOST = "graph.microsoft.com"
BASE = f"https://{HOST}/v1.0"
DRIVE_FIELDS = "id,name,parentReference,file,folder,deleted,remoteItem,eTag,cTag,size"
MAIL_PREFER = {"Prefer": 'IdType="ImmutableId", odata.maxpagesize=25'}
ATTACHMENT_FIELDS = "id,name,contentType,size,isInline,lastModifiedDateTime"
BASELINE = "baseline:"


def segment(value):
    return quote(remote_id(value), safe="")


def download_hosts(values):
    if (not isinstance(values, (list, tuple)) or any(not isinstance(host, str) or not re.fullmatch(
            r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:sharepoint\.com|1drv\.com|storage\.live\.com)", host)
            for host in values)):
        raise ValueError("Hôte de téléchargement Microsoft non autorisé.")
    return frozenset(values)


def restricted_link(link, resource):
    link = bounded_cursor(link)
    actual = unquote(url_for_host(link, HOST).path)
    expected = unquote(url_for_host(resource, HOST).path)
    if actual != expected and actual != expected.replace("/mailFolders/", "/mailfolders/"):
        raise ProviderError("unsafe_provider_url")
    return link


def next_delta(payload, resource):
    later, final = payload.get("@odata.nextLink"), payload.get("@odata.deltaLink")
    if (later is None) == (final is None):
        raise ProviderError("provider_invalid_page")
    return restricted_link(later if later is not None else final, resource), later is not None


def known_size_exceeded(value):
    return type(value) is int and value > MAX_FILE_SIZE


class GraphDrive:
    provider = "graph_drive"

    def __init__(self, http, *, drive_id, folder_id, allowed_download_hosts=()):
        self.http = http
        self.drive_id, self.folder_id = remote_id(drive_id), remote_id(folder_id)
        self.scope = (self.drive_id, self.folder_id)
        self.items = f"{BASE}/drives/{segment(drive_id)}/items"
        self.delta = f"{self.items}/{segment(folder_id)}/delta"
        self.allowed_download_hosts = download_hosts(allowed_download_hosts)

    @staticmethod
    def _revision(item):
        version = item.get("cTag") or item.get("eTag")
        if not isinstance(version, str) or not 1 <= len(version) <= 300:
            raise ProviderError("provider_version_missing")
        return version

    def _in_scope(self, item):
        ref = item.get("parentReference") or {}
        return (isinstance(ref, dict) and ref.get("id") == self.folder_id
                and ref.get("driveId", self.drive_id) == self.drive_id
                and not any(item.get(key) is not None for key in ("deleted", "remoteItem", "@removed")))

    async def _item(self, item_id):
        data, _ = await self.http.json(f"{self.items}/{segment(item_id)}", HOST, params={"$select": DRIVE_FIELDS})
        if data.get("id") != item_id:
            raise ProviderError("provider_invalid_identity")
        return data

    async def _download(self, item_id, revision):
        try:
            before = await self._item(item_id)
            if not self._in_scope(before) or (before.get("file") or {}).get("mimeType") not in UPLOAD_MEDIA_TYPES:
                raise RejectedDocument("Document OneDrive déplacé ou hors périmètre.")
            if self._revision(before) != revision:
                raise RejectedDocument("Version OneDrive remplacée.")
            data = await self.http.file(f"{self.items}/{segment(item_id)}/content", HOST,
                                        redirect_host=self.allowed_download_hosts.__contains__)
            after = await self._item(item_id)
        except ProviderError as error:
            if error.status == 404:
                raise RejectedDocument("Document OneDrive introuvable.") from None
            raise
        if not self._in_scope(after) or self._revision(after) != revision:
            raise RejectedDocument("Document OneDrive modifié pendant la lecture.")
        return data

    def _event(self, item, cursor):
        item_id = remote_id(item.get("id"))
        if item_id == self.folder_id:
            if "deleted" in item or "@removed" in item:
                raise ProviderError("provider_source_removed")
            return None
        if "deleted" in item or "@removed" in item or not self._in_scope(item):
            return RemoteEvent(item_id, f"removed:{identity(cursor)}", "document",
                               rejection="Document OneDrive supprimé ou déplacé.", removal=True)
        file = item.get("file")
        if not isinstance(file, dict):
            return None
        name = item.get("name")
        if not isinstance(name, str) or not name:
            raise ProviderError("provider_invalid_page")
        revision = self._revision(item)
        provenance = {"drive_id": self.drive_id, "folder_id": self.folder_id, "etag": item.get("eTag")}
        if file.get("mimeType") not in UPLOAD_MEDIA_TYPES or known_size_exceeded(item.get("size")):
            return RemoteEvent(item_id, revision, name, provenance=provenance,
                               rejection="Format ou taille OneDrive non autorisé.")

        async def download():
            return await self._download(item_id, revision)

        return RemoteEvent(item_id, revision, name, download, provenance)

    async def page(self, cursor):
        baseline = cursor is None or cursor.startswith(BASELINE)
        if cursor is None:
            folder = await self._item(self.folder_id)
            if not isinstance(folder.get("folder"), dict) or any(folder.get(key) is not None for key in ("deleted", "remoteItem")):
                raise ProviderError("provider_permission")
            url, params = self.delta, {"token": "latest", "$select": DRIVE_FIELDS}
        else:
            url, params = restricted_link(cursor.removeprefix(BASELINE), self.delta), None
        result, _ = await self.http.json(url, HOST, params=params)
        link, more = next_delta(result, self.delta)
        rows = page_objects(result, "value")
        events = () if baseline else tuple(event for row in rows if (event := self._event(row, cursor)) is not None)
        return RemotePage(BASELINE + link if baseline and more else link, more, events)


class GraphMail:
    provider = "graph_mail"

    def __init__(self, http, *, mailbox_id, folder_id):
        self.http = http
        self.folder_id = remote_id(folder_id)
        self.scope = (remote_id(mailbox_id), self.folder_id)
        self.root = f"{BASE}/users/{segment(mailbox_id)}"
        self.folder = f"{self.root}/mailFolders/{segment(folder_id)}"
        self.delta = f"{self.folder}/messages/delta"

    async def _verify_parent(self, message):
        try:
            item, _ = await self.http.json(message, HOST, params={"$select": "id,parentFolderId"}, headers=MAIL_PREFER)
        except ProviderError as error:
            if error.status == 404:
                raise RejectedDocument("Message Outlook introuvable.") from None
            raise
        if item.get("id") != unquote(message.rsplit("/", 1)[1]):
            raise ProviderError("provider_invalid_identity")
        if item.get("parentFolderId") != self.folder_id:
            raise RejectedDocument("Message Outlook hors du dossier autorisé.")

    async def _attachments(self, item):
        if "@removed" in item or item.get("hasAttachments") is not True or item.get("parentFolderId") != self.folder_id:
            return ()
        message_id = remote_id(item.get("id"))
        message = f"{self.root}/messages/{segment(message_id)}"
        resource = f"{message}/attachments"
        url, params = resource, {"$select": ATTACHMENT_FIELDS, "$top": 25}
        events = []
        for _ in range(20):
            try:
                await self._verify_parent(message)
                result, _ = await self.http.json(url, HOST, params=params, headers=MAIL_PREFER)
            except (RejectedDocument, ProviderError) as error:
                if isinstance(error, RejectedDocument) or error.status == 404:
                    return tuple(events)
                raise
            for item in page_objects(result, "value"):
                if item.get("isInline") or item.get("@odata.type") != "#microsoft.graph.fileAttachment":
                    continue
                attachment_id = remote_id(item.get("id"))
                name = item.get("name")
                if not isinstance(name, str) or not name:
                    raise ProviderError("provider_invalid_page")
                modified = item.get("lastModifiedDateTime")
                if modified is not None and (not isinstance(modified, str) or len(modified) > 80):
                    raise ProviderError("provider_invalid_page")
                provenance = {"folder_id": self.folder_id, "message_id": message_id, "attachment_id": attachment_id}

                async def download(attachment=attachment_id, version=modified):
                    await self._verify_parent(message)
                    endpoint = f"{resource}/{segment(attachment)}"
                    data = await self.http.file(f"{endpoint}/$value", HOST, headers=MAIL_PREFER)
                    try:
                        current, _ = await self.http.json(endpoint, HOST, params={"$select": ATTACHMENT_FIELDS},
                                                          headers=MAIL_PREFER)
                    except ProviderError as error:
                        if error.status == 404:
                            raise RejectedDocument("Pièce jointe Outlook introuvable.") from None
                        raise
                    if (current.get("id") != attachment or current.get("lastModifiedDateTime") != version
                            or current.get("isInline") or current.get("contentType") not in UPLOAD_MEDIA_TYPES
                            or current.get("@odata.type") != "#microsoft.graph.fileAttachment"):
                        raise RejectedDocument("Pièce jointe Outlook modifiée pendant la lecture.")
                    await self._verify_parent(message)
                    return data

                error = None
                if item.get("contentType") not in UPLOAD_MEDIA_TYPES or known_size_exceeded(item.get("size")):
                    error = "Format ou taille de la pièce jointe Outlook non autorisé."
                events.append(RemoteEvent(identity(message_id, attachment_id), modified or "attachment",
                                          name, download, provenance, rejection=error))
            link = result.get("@odata.nextLink")
            if link is None:
                return tuple(events)
            url, params = restricted_link(link, resource), None
        raise ProviderError("provider_attachment_page_limit")

    async def page(self, cursor):
        baseline = cursor is None or cursor.startswith(BASELINE)
        if cursor is None:
            folder, _ = await self.http.json(self.folder, HOST, params={"$select": "id"}, headers=MAIL_PREFER)
            if folder.get("id") != self.folder_id:
                raise ProviderError("provider_permission")
            url, params = self.delta, {"$select": "id,hasAttachments,parentFolderId"}
        else:
            url, params = restricted_link(cursor.removeprefix(BASELINE), self.delta), None
        result, _ = await self.http.json(url, HOST, params=params, headers=MAIL_PREFER)
        link, more = next_delta(result, self.delta)
        rows = page_objects(result, "value")
        events = []
        if not baseline:
            for row in rows:
                events.extend(await self._attachments(row))
        return RemotePage(BASELINE + link if baseline and more else link, more, tuple(events))
