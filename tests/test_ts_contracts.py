"""Les types TypeScript doivent nommer exactement les champs que l'API sert (pas de compilateur TS dans cet environnement :
ce test vérifie la présence des noms de champs ; la compilation `tsc` reste à faire au démarrage du frontend)."""

import re
from datetime import datetime, timezone
from pathlib import Path

from backend.app.models.connector import ConnectorConfig, ConnectorSyncRun
from backend.app.services import connector_control_service as control
from backend.app.services import export_service

TS = (Path(__file__).resolve().parents[1] / "frontend" / "contracts" / "veriflow-api.ts").read_text(encoding="utf-8")


def interface_body(name):
    match = re.search(r"export interface %s \{(.*?)\n\}" % name, TS, re.S)
    assert match, f"interface {name} absente"
    return match.group(1)


def assert_keys(name, keys):
    body = interface_body(name)
    missing = [k for k in keys if not re.search(r"(^|\W)%s\??:" % re.escape(k), body)]
    assert not missing, f"{name} : champs absents du contrat TS : {missing}"


def test_sync_run_contract_matches_api_view():
    run = ConnectorSyncRun(id=1, connector_id="a" * 32, status="running", started_at=datetime.now(timezone.utc), trigger="manual",
                           pages=0, created=0, replayed=0, rejected=0, ignored=0, bytes_received=0, more=False)
    assert_keys("SyncRun", control.run_view(run))


def test_connector_state_contract_matches_api_description(isolated_app):
    with isolated_app["sessions"]() as db:
        row = control.create_config(db, provider="google_drive", name="n", scope={"folder_id": "f"}, supplier="s", document_type="invoice")
        assert_keys("ConnectorState", control.describe(db, None, row))
        assert_keys("ConnectorStats", control.stats(db, row.id))


def test_export_contract_matches_export_service(isolated_app):
    document = export_service.to_json_document([])
    assert_keys("InvoiceExport", document)
    source = Path(export_service.__file__).read_text(encoding="utf-8")
    for key in ("invoice_id", "document_id", "filename", "fields", "validation", "provenance", "anomalies"):
        assert f'"{key}"' in source
    assert_keys("ExportedInvoice", ("invoice_id", "document_id", "filename", "fields", "validation", "provenance", "anomalies"))
    assert_keys("ExportProvenance", ("extraction_method", "extracted_at", "text_source", "withheld_fields", "ocr_engines", "amounts_consistent"))
    assert f'"{export_service.SCHEMA_VERSION}"' in TS


def test_capture_metadata_contract_matches_capture_writer():
    import numpy as np
    from scripts.v3_cv import live_capture

    image = np.full((100, 80, 3), 200, np.uint8)
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        capture = {"image": image, "seconds": 0.0, "sharpness": 1.0, "brightness": 2.0, "estimated_dpi": 10.0, "low_resolution": True, "manual": False,
                   "perspective_corrected": True, "corners": [[0, 0]] * 4}
        _, metadata = live_capture.save_capture(tmp, capture, source="mp4", index=0)
    assert_keys("CaptureMetadata", metadata)
    assert_keys("NegotiatedResolution", live_capture.negotiation_report((1280, 720), 640, 480, True))
    assert '"resolution"' in TS
