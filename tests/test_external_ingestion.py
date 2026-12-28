import asyncio
import hashlib
from io import BytesIO
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from backend.app.models import Invoice
from backend.app.models.ingestion_job import IngestionBatch, IngestionJob, IngestionSource
from backend.app.services import external_ingestion as sync, ingestion_batch_service as batches
from backend.app.services import ingestion_worker
from backend.app.services.drive_connector import GoogleDrive
from backend.app.services.graph_connector import GraphDrive, GraphMail
from backend.app.services.huggingface_connector import HuggingFace
from test_ingestion_batches import counts, fresh_app
from test_ingestion_jobs import postgres_sessions  # noqa: F401
from test_ingestion_worker import invoice_pdf


DATASET = "alamgirqazi/invoice-ocr-synthetic"
REVISION = "a" * 40
DRIVE_DELTA = "/v1.0/drives/drive-1/items/folder-1/delta"
MAIL_ROOT = "/v1.0/users/account-1"
MAIL_DELTA = MAIL_ROOT + "/mailFolders/folder-1/messages/delta"
CLASSES = {"huggingface": HuggingFace, "google_drive": GoogleDrive, "graph_drive": GraphDrive, "graph_mail": GraphMail}
PDF = "application/pdf"


def photo():
    output = BytesIO()
    with Image.new("RGB", (32, 24), "white") as image:
        image.save(output, "JPEG")
    return output.getvalue()


class SourceAPI:
    """Simulated upstream supporting two incremental pages and overlapping observations."""

    def __init__(self, provider):
        self.provider = provider
        self.requests = []
        self.override = None
        self.hf_asset_host = "datasets-server.huggingface.co"
        self.hf_revision = REVISION
        self.unsafe_next = False
        self.redirect = "https://tenant.sharepoint.com/opaque"

    def factory(self, client, tokens=None):
        http = sync.ProviderHTTP(client, tokens, pause=lambda _: asyncio.sleep(0))
        options = {
            "huggingface": dict(dataset=DATASET, revision=REVISION, page_size=2, max_rows=4),
            "google_drive": dict(folder_id="folder-1"),
            "graph_drive": dict(drive_id="drive-1", folder_id="folder-1", allowed_download_hosts=["tenant.sharepoint.com"]),
            "graph_mail": dict(mailbox_id="account-1", folder_id="folder-1"),
        }
        return CLASSES[self.provider](http, **options[self.provider])

    def __call__(self, request):
        self.requests.append(request)
        if self.override:
            override = self.override(request)
            if override is not None:
                return override
        return getattr(self, self.provider)(request.url.path, request.url.params)

    def huggingface(self, path, params):
        headers = {"x-revision": self.hf_revision}
        if path.startswith("/api/datasets/"):
            return httpx.Response(200, json=dict(id=DATASET, sha=REVISION, private=False, gated=False,
                                                cardData={"license": "cc-by-4.0"}))
        if path == "/splits":
            return httpx.Response(200, json={"splits": [{"dataset": DATASET, "config": "default", "split": "train"}]},
                                  headers=headers)
        if path == "/rows":
            start = int(params["offset"])
            rows = []
            for idx in range(start, start + int(params["length"])):
                source = (f"https://{self.hf_asset_host}/cached-assets/{DATASET}/--/{REVISION}/--/default/train/"
                          f"{idx}/image/image.jpg")
                rows.append({"row_idx": idx, "row": {"image": {"src": source}, "quality": "clean",
                             "receipt_number": "receipt" if idx == 3 else None, "invoice_number": f"INV-{idx}"}})
            features = [{"name": "image", "type": {"_type": "Image"}}] + [
                {"name": name, "type": {}} for name in ("invoice_number", "receipt_number", "quality")
            ]
            return httpx.Response(200, json=dict(rows=rows, features=features, num_rows_total=4), headers=headers)
        assert path.startswith("/cached-assets/")
        return httpx.Response(200, content=b"invalid" if "/1/image/" in path else photo())

    @staticmethod
    def google_item(item_id):
        if item_id == "folder-1":
            return {"id": item_id, "mimeType": "application/vnd.google-apps.folder"}
        if item_id == "folder-2":
            return {"id": item_id, "mimeType": "application/vnd.google-apps.folder", "parents": ["folder-1"]}
        return dict(id=item_id, name=item_id + ".pdf", parents=["folder-1"], mimeType=PDF, version="3")

    def google_drive(self, path, params):
        if path == "/drive/v3/files":
            parent = "folder-2" if "'folder-2' in parents" in params.get("q", "") else "folder-1"
            items = ([{"id": "nested", "name": "nested.pdf", "mimeType": PDF, "parents": [parent]}]
                     if parent == "folder-2" else [
                         {"id": "folder-2", "name": "2026", "mimeType": "application/vnd.google-apps.folder", "parents": ["folder-1"]},
                         {"id": "one", "name": "one.pdf", "mimeType": PDF, "parents": ["folder-1"]},
                         {"id": "ignored", "name": "notes.txt", "mimeType": "text/plain", "parents": ["folder-1"]},
                     ])
            return httpx.Response(200, json={"files": [
                {**item, "driveId": None, "trashed": False} for item in items
            ]})
        if path == "/drive/v3/changes/startPageToken":
            return httpx.Response(200, json={"startPageToken": "first"})
        if path == "/drive/v3/changes":
            marker = params["pageToken"]
            ids = {"first": ["one", "invalid"], "second": ["one", "two"], "end": []}[marker]
            items = [dict(fileId=item_id, file=self.google_item(item_id)) for item_id in ids]
            if marker == "second":
                items.extend([{"fileId": "one", "removed": True}, {"fileId": "outside", "removed": True}])
            response = {"changes": items, "nextPageToken": "second"} if marker == "first" else {
                "changes": items, "newStartPageToken": "end",
            }
            return httpx.Response(200, json=response)
        item_id = path.rsplit("/", 1)[-1]
        if params.get("alt") == "media":
            return httpx.Response(200, content=b"invalid" if item_id == "invalid" else invoice_pdf())
        return httpx.Response(200, json=self.google_item(item_id))
    @staticmethod
    def graph_item(item_id):
        if item_id == "folder-1":
            return {"id": item_id, "folder": {"childCount": 3}}
        return {"id": item_id, "name": item_id + ".pdf", "file": {"mimeType": PDF},
                "parentReference": {"id": "folder-1", "driveId": "drive-1"}, "eTag": "metadata", "cTag": "contents"}

    def delta_page(self, path, params, make, *, seed):
        marker = params.get("marker")
        if marker is None:
            rows, link, more = [make("old")], seed, seed == "initial"
        elif marker == "initial":
            rows, link, more = [make("old-2")], "first", False
        elif marker == "first":
            rows, link, more = [make("one"), make("invalid")], "second", True
        elif marker == "second":
            rows, link, more = [make("one"), make("two"), {"id": "one", "@removed": {"reason": "deleted"}}], "end", False
        else:
            rows, link, more = [], "end", False
        origin = "https://127.0.0.1" if self.unsafe_next else "https://graph.microsoft.com"
        return httpx.Response(200, json={"value": rows,
                              "@odata.nextLink" if more else "@odata.deltaLink": f"{origin}{path}?marker={link}"})

    def graph_drive(self, path, params):
        if path == DRIVE_DELTA:
            return self.delta_page(path, params, self.graph_item, seed="first")
        if path == "/opaque":
            return httpx.Response(200, content=invoice_pdf())
        if path.endswith("/content"):
            return httpx.Response(200, content=b"invalid") if "/invalid/" in path else httpx.Response(
                302, headers={"Location": self.redirect},
            )
        return httpx.Response(200, json=self.graph_item(path.rsplit("/", 1)[-1]))

    def graph_mail(self, path, params):
        if path == MAIL_DELTA:
            return self.delta_page(path, params, lambda item_id: dict(
                id=item_id, hasAttachments=True, parentFolderId="folder-1",
            ), seed="initial")
        if path.endswith("/$value"):
            return httpx.Response(200, content=b"invalid" if "/invalid/" in path else invoice_pdf())
        item = {"id": "att", "name": "facture.pdf", "@odata.type": "#microsoft.graph.fileAttachment",
                "contentType": PDF, "size": 400, "lastModifiedDateTime": "2026-11-01T00:00:00Z"}
        if path.endswith("/attachments"):
            link = {"@odata.nextLink": f"https://graph.microsoft.com{path}?p=2"} if not params.get("p") else {}
            return httpx.Response(200, json={"value": [item], **link})
        if path.endswith("/attachments/att"):
            return httpx.Response(200, json=item)
        item = path.rsplit("/", 1)[-1]
        return httpx.Response(200, json={"id": item, "parentFolderId": "folder-1"})


def test_google_drive_navigation_is_scoped_and_selected_import_is_reusable():
    api = SourceAPI("google_drive")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(api)) as client:
            connector = GoogleDrive(sync.ProviderHTTP(client, lambda: "test-token"), folder_id="folder-1")
            result = await connector.list_children("folder-1")
            assert {item["id"] for item in result["items"]} == {"folder-2", "one"}
            nested = await connector.list_children("folder-2")
            assert nested["items"]  # metadata establishes ancestry under the configured root
            try:
                await connector.list_children("outside")
            except sync.ProviderError as error:
                assert error.code == "provider_permission"
            else:
                raise AssertionError("A folder outside the configured scope was listed.")

            selected = GoogleDrive(sync.ProviderHTTP(client, lambda: "test-token"), folder_id="folder-1", selected_ids=["one"])
            page = await selected.page("checkpoint")
            assert page.cursor == "checkpoint" and not page.more and len(page.events) == 1
            assert page.events[0].remote_id == "one" and page.events[0].name == "one.pdf"
            downloaded = await page.events[0].download()
            assert downloaded.startswith(b"%PDF-") and len(downloaded) > 500

    asyncio.run(run())


def checkpoint(sessions):
    with sessions() as db:
        row = db.scalar(select(IngestionSource))
        return row.cursor, row.generation, row.last_success_at, row.last_error


async def bootstrap(api, client, sessions, storage):
    if api.provider == "huggingface":
        return None
    connector = api.factory(client, lambda: "test-token")
    initial = await sync.sync_page(sessions, connector, storage, supplier="Synthetic")
    again = initial["more"]
    if again:
        initial = await sync.sync_page(sessions, connector, storage, supplier="Synthetic")
    assert not initial["more"] and not initial["batches"] and not counts(sessions)[2]
    if api.provider == "graph_mail":
        assert again and not any("attachments" in req.url.path for req in api.requests)
    return checkpoint(sessions)


@pytest.mark.parametrize("provider", CLASSES)
def test_external_pagination_restart_replay_and_worker(provider, postgres_sessions, isolated_app, monkeypatch):
    api = SourceAPI(provider)
    storage = isolated_app["storage"]
    sessions = postgres_sessions
    original = batches.submit_batch

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(api)) as client:
            state = await bootstrap(api, client, sessions, storage)
            def connector():
                return api.factory(client, None if provider == "huggingface" else lambda: "test-token")

            calls = 0
            async def interrupted(*args, **kwargs):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise OSError("simulated interruption after download")
                return await original(*args, **kwargs)
            with monkeypatch.context() as patch:
                patch.setattr(batches, "submit_batch", interrupted)
                with pytest.raises(OSError):
                    await sync.sync_page(sessions, connector(), storage, supplier="Synthetic")
            assert counts(sessions)[:3] == (1, 1, 1)
            failed_state = checkpoint(sessions)
            assert failed_state[:2] == (state[:2] if state else (None, 0))
            assert failed_state[3] == "local_storage_unavailable"
            first = await sync.sync_page(sessions, connector(), storage, supplier="Synthetic")
            second = await sync.sync_page(sessions, connector(), storage, supplier="Synthetic")
            assert first["replayed"] >= 1 and first["rejected"] == 1 and first["more"]
            assert second["created"] == 1 and not second["more"]
            assert checkpoint(sessions)[2] is not None and checkpoint(sessions)[3] is None
            if provider == "google_drive":
                assert second["rejected"] == 1 and second["ignored"] == 1
            if provider == "graph_drive":
                assert all("Authorization" not in req.headers for req in api.requests if req.url.host != sync_host(provider))
            if provider == "graph_mail":
                assert any(req.url.params.get("p") == "2" for req in api.requests)
                assert all(not {"old", "old-2"}.intersection(req.url.path.split("/")) for req in api.requests)

    asyncio.run(run())
    with sessions() as db:
        rows = db.execute(select(IngestionJob, IngestionBatch).join(IngestionBatch)).all()
        assert len(rows) == 2
        for job, batch in rows:
            provenance = batch.manifest[0]["provenance"]
            assert job.source == provenance["provider"] == provider
            assert job.content_sha256 == provenance["sha256"]
            if provider == "huggingface":
                assert provenance["annotations"]["invoice_number"] and job.result is None
        batch_id = rows[0][1].id
    with TestClient(fresh_app(sessions)) as http:
        response = http.get(f"/api/v1/batches/{batch_id}/items")
        assert response.status_code == 200
        assert "provenance" not in response.json()["items"][0]
    while ingestion_worker.process_one(sessions, worker_id="external-test", upload_dir=Path(storage)):
        pass
    assert counts(sessions)[2:] == (2, 2, 2, 0)
    with sessions() as db:
        assert {invoice.validation_status for invoice in db.scalars(select(Invoice))} == {"pending"}
        assert all(job.result["financial_approval"] is False for job in db.scalars(select(IngestionJob)))


def sync_host(provider):
    return {"huggingface": "huggingface.co", "google_drive": "www.googleapis.com",
            "graph_drive": "graph.microsoft.com", "graph_mail": "graph.microsoft.com"}[provider]


@pytest.mark.parametrize("provider", CLASSES)
@pytest.mark.parametrize("fault", ["network", "timeout", "429", "503", "401", "410"])
def test_upstream_failures_keep_cursor_and_can_resume(provider, fault, isolated_app):
    api = SourceAPI(provider)
    sessions, storage = isolated_app["sessions"], isolated_app["storage"]

    def fail(request):
        if fault == "network":
            raise httpx.ConnectError("sensitive detail", request=request)
        if fault == "timeout":
            raise httpx.ReadTimeout("opaque cursor", request=request)
        return httpx.Response(int(fault), headers={"Retry-After": "8"} if fault == "429" else None)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(api)) as client:
            state = await bootstrap(api, client, sessions, storage)
            connector = api.factory(client, None if provider == "huggingface" else lambda: "expired")
            api.override = fail
            expected = {"network": "provider_network_error", "timeout": "provider_timeout", "429": "provider_rate_limit",
                        "503": "provider_unavailable", "401": "oauth_expired", "410": "provider_cursor_expired"}[fault]
            with pytest.raises(sync.ProviderError, match=f"^{expected}$"):
                await sync.sync_page(sessions, connector, storage, supplier="Synthetic")
            assert checkpoint(sessions)[:2] == (state[:2] if state else (None, 0))
            assert checkpoint(sessions)[3] == expected and counts(sessions)[2] == 0
            api.override = None
            outcome = await sync.sync_page(sessions, connector, storage, supplier="Synthetic")
            assert outcome["created"] == 1
    asyncio.run(run())


@pytest.mark.parametrize("provider", ["google_drive", "graph_drive", "graph_mail"])
def test_failed_access_token_is_reread_and_retried_once(provider):
    api = SourceAPI(provider)
    tokens = iter(("expired", "renewed"))
    def respond(request):
        assert request.headers["Authorization"] in ("Bearer expired", "Bearer renewed")
        return httpx.Response(401 if request.headers["Authorization"] == "Bearer expired" else 200, json={"authorized": True})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            gateway = api.factory(client, lambda: next(tokens)).http
            host = sync_host(provider)
            body, _ = await gateway.json(f"https://{host}/gated", host)
            assert body["authorized"] is True
    asyncio.run(run())


@pytest.mark.parametrize(("provider", "field", "value"), [
    ("huggingface", "hf_asset_host", "127.0.0.1"),
    ("huggingface", "hf_revision", "b" * 40),
    ("graph_drive", "unsafe_next", True),
    ("graph_drive", "redirect", "https://tenant.sharepoint.com.evil.test/signed-secret"),
    ("graph_mail", "unsafe_next", True),
])
def test_untrusted_urls_or_revisions_are_rejected_before_external_calls(provider, field, value, isolated_app):
    api = SourceAPI(provider)
    sessions, storage = isolated_app["sessions"], isolated_app["storage"]
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(api)) as client:
            await bootstrap(api, client, sessions, storage)
            setattr(api, field, value)
            connector = api.factory(client, None if provider == "huggingface" else lambda: "test-token")
            with pytest.raises(sync.ProviderError, match="unsafe_provider|provider_revision_mismatch"):
                await sync.sync_page(sessions, connector, storage, supplier="Synthetic")
            assert counts(sessions)[2] == 0
    asyncio.run(run())
    assert not any(req.url.host in ("127.0.0.1", "tenant.sharepoint.com.evil.test") for req in api.requests)


def test_concurrent_pollers_share_receipts_and_compare_and_swap(postgres_sessions, isolated_app):
    api = SourceAPI("huggingface")
    sessions, storage = postgres_sessions, isolated_app["storage"]

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(api)) as client:
            connectors = [api.factory(client), api.factory(client)]
            ready = 0
            same_checkpoint = asyncio.Event()
            def align(old_page):
                async def page(cursor):
                    nonlocal ready
                    assert cursor is None
                    ready += 1
                    if ready == 2:
                        same_checkpoint.set()
                    await asyncio.wait_for(same_checkpoint.wait(), timeout=5)
                    return await old_page(cursor)
                return page
            for connector in connectors:
                connector.page = align(connector.page)
            results = await asyncio.gather(*(sync.sync_page(sessions, connector, storage, supplier="Synthetic")
                                             for connector in connectors))
            assert sum(result["created"] for result in results) == 1
            assert sum(result["rejected"] for result in results) == 1
            assert checkpoint(sessions)[:2] == ("2", 1)
    asyncio.run(run())
    assert counts(sessions)[:3] == (2, 1, 1)


@pytest.mark.parametrize("provider", ["google_drive", "graph_drive"])
def test_metadata_edit_replays_but_new_content_version_creates_a_job(provider, isolated_app):
    api = SourceAPI(provider)
    sessions, storage = isolated_app["sessions"], isolated_app["storage"]
    stage = 0
    content = [invoice_pdf(), invoice_pdf("131.00")]

    def edited(request):
        url = request.url
        base = api.google_item("one") if provider == "google_drive" else api.graph_item("one")
        # Rename at stage 1, new content at stage 2.
        if provider == "google_drive":
            base.update(name=f"changed-{stage}.pdf", version=str(stage), md5Checksum=hashlib.md5(
                content[stage // 2], usedforsecurity=False,
            ).hexdigest())
            if url.path == "/drive/v3/changes":
                return httpx.Response(200, json={"changes": [{"fileId": "one", "file": base}],
                                                 "newStartPageToken": f"cursor-{stage}"})
            if url.path.endswith("/files/one"):
                if url.params.get("alt") == "media":
                    return httpx.Response(200, content=content[stage // 2])
                return httpx.Response(200, json=base)
        else:
            base.update(name=f"changed-{stage}.pdf", eTag=str(stage), cTag=str(stage // 2))
            if url.path == DRIVE_DELTA:
                return httpx.Response(200, json={"value": [base],
                                                 "@odata.deltaLink": f"https://graph.microsoft.com{DRIVE_DELTA}?c={stage}"})
            if url.path.endswith("/one/content"):
                return httpx.Response(200, content=content[stage // 2])
            if url.path.endswith("/one"):
                return httpx.Response(200, json=base)
        return None

    async def run():
        nonlocal stage
        async with httpx.AsyncClient(transport=httpx.MockTransport(api)) as client:
            await bootstrap(api, client, sessions, storage)
            api.override = edited
            connector = api.factory(client, lambda: "test-token")
            outcomes = []
            for stage in range(3):
                outcomes.append(await sync.sync_page(sessions, connector, storage, supplier="Synthetic"))
        assert [row["created"] for row in outcomes] == [1, 0, 1]
        assert outcomes[1]["replayed"] == 1 and outcomes[1]["bytes"] == 0
    asyncio.run(run())
    assert counts(sessions)[:3] == (2, 2, 2)
