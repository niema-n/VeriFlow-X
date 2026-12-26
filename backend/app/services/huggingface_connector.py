"""Ingest bounded slices of a public, revision-attested Hugging Face dataset."""

import re
from pathlib import PurePosixPath
from urllib.parse import parse_qsl

from backend.app.services.external_ingestion import ProviderError, RemoteEvent, RemotePage, page_objects, url_for_host


HUB = "huggingface.co"
VIEWER = "datasets-server.huggingface.co"
# Selection policy was reviewed against the provider's dataset card and schema.
AUTHORIZED_DATASETS = {"alamgirqazi/invoice-ocr-synthetic": "cc-by-4.0"}
VIEWER_ASSET_ROOTS = ("assets", "cached-assets")


class HuggingFace:
    provider = "huggingface"

    def __init__(self, http, *, dataset, revision, config="default", split="train", page_size=4, max_rows=20):
        if dataset not in AUTHORIZED_DATASETS or not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise ValueError("Dataset ou révision non autorisé.")
        if (config, split) != ("default", "train") or not 1 <= page_size <= max_rows <= 20:
            raise ValueError("Portée ou quota Hugging Face invalide.")
        self.http = http
        self.dataset, self.revision, self.config, self.split = dataset, revision, config, split
        self.page_size, self.max_rows = page_size, max_rows
        self.scope = (dataset, revision, config, split)
        self.checked = False

    async def discover(self):
        metadata, _ = await self.http.json(f"https://{HUB}/api/datasets/{self.dataset}/revision/{self.revision}", HUB)
        card = metadata.get("cardData") or {}
        if (metadata.get("id") != self.dataset or metadata.get("sha") != self.revision
                or metadata.get("private") is not False or metadata.get("gated") is not False
                or not isinstance(card, dict) or card.get("license") != AUTHORIZED_DATASETS[self.dataset]):
            raise ProviderError("provider_dataset_not_authorized")
        payload, headers = await self.http.json(f"https://{VIEWER}/splits", VIEWER,
                                                params={"dataset": self.dataset})
        self._check_revision(headers)
        if payload.get("pending") or payload.get("failed"):
            raise ProviderError("provider_split_unavailable")
        splits = [(row.get("config"), row.get("split")) for row in page_objects(payload, "splits")
                  if row.get("dataset") == self.dataset]
        if (self.config, self.split) not in splits:
            raise ProviderError("provider_split_unavailable")
        self.checked = True
        return splits

    def _check_revision(self, headers):
        # Dataset Viewer rows follow the default revision. Only process a page
        # if the revision actually served matches the pinned commit.
        if headers.get("x-revision") != self.revision:
            raise ProviderError("provider_revision_mismatch")

    def _event(self, index, data):
        # This dataset contains receipts and three image variants per document.
        if data.get("quality") != "clean" or not data.get("invoice_number") or data.get("receipt_number"):
            return None
        image = data.get("image")
        source = image.get("src") if isinstance(image, dict) else None
        if not isinstance(source, str):
            return None
        path = url_for_host(source, VIEWER)
        suffix = PurePosixPath(path.path).suffix.lower()
        allowed = tuple(f"/{root}/{self.dataset}/--/{self.revision}/--/{self.config}/{self.split}/{index}/image/"
                        for root in VIEWER_ASSET_ROOTS)
        try:
            query = parse_qsl(path.query, max_num_fields=3, strict_parsing=True)
        except ValueError:
            raise ProviderError("unsafe_provider_url") from None
        signed = not query or (len(query) == 3 and {key for key, _ in query} ==
                               {"Expires", "Signature", "Key-Pair-Id"})
        asset = next((path.path[len(prefix):] for prefix in allowed if path.path.startswith(prefix)), "")
        if (not signed or len(path.query) > 2048 or not re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", asset)
                or suffix not in {".png", ".jpg", ".jpeg", ".pdf"}):
            raise ProviderError("unsafe_provider_url")
        # Pin the downloaded representation as well as the row revision.
        name = f"facture-{index}{suffix}"
        annotations = {name: data[name] for name in ("invoice_number", "document_date", "document_currency",
                       "document_total_amount", "document_total_net", "document_total_tax", "line_items") if name in data}

        async def download():
            return await self.http.file(source, VIEWER, limit=50 * 1024 * 1024 // 20)

        provenance = {"dataset": self.dataset, "dataset_revision": self.revision, "config": self.config,
                      "split": self.split, "row_index": index, "license": AUTHORIZED_DATASETS[self.dataset],
                      "annotations": annotations}
        return RemoteEvent(str(index), self.revision, name, download, provenance)

    async def page(self, cursor):
        if not self.checked:
            await self.discover()
        if cursor == "complete":
            return RemotePage(cursor, False)
        if cursor is not None and not re.fullmatch(r"[0-9]{1,2}", cursor):
            raise ProviderError("provider_invalid_cursor")
        offset = int(cursor or 0)
        if offset >= self.max_rows:
            return RemotePage("complete", False)
        length = min(self.page_size, self.max_rows - offset)
        result, headers = await self.http.json(f"https://{VIEWER}/rows", VIEWER, params={
            "dataset": self.dataset, "config": self.config, "split": self.split, "offset": offset, "length": length,
        })
        self._check_revision(headers)
        features = {row.get("name"): row.get("type") for row in page_objects(result, "features")}
        if features.get("image", {}) != {"_type": "Image"} or not {"invoice_number", "receipt_number", "quality"} <= features.keys():
            raise ProviderError("provider_dataset_schema_mismatch")
        rows = page_objects(result, "rows")
        total = result.get("num_rows_total")
        if (type(total) is not int or total < 0
                or len(rows) != max(0, min(length, total - offset))
                or any(row.get("row_idx") != i or not isinstance(row.get("row"), dict)
                       for i, row in enumerate(rows, start=offset))):
            raise ProviderError("provider_invalid_page")
        events = tuple(event for row in rows if (event := self._event(row["row_idx"], row["row"])) is not None)
        stop = offset + len(rows) >= min(total, self.max_rows)
        return RemotePage("complete" if stop else str(offset + len(rows)), not stop, events)
