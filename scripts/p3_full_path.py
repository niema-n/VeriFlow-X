"""P3 : parcours complet réel (OCR réel, aucune simulation d'OCR) : MP4 synthétique -> capture OpenCV -> lot API -> worker -> OCR
-> extraction -> contrôles financiers -> facture « pending » -> export JSON/CSV. AUCUNE décision humaine n'est prise ni simulée.
Usage : python -m scripts.p3_full_path OUT_DIR"""
import json, os, sys, tempfile
from pathlib import Path

os.environ.update(DATABASE_URL="sqlite+pysqlite:///:memory:", APP_ENV="local", ENABLE_LOCAL_INVOICE_CORRECTIONS="true")

from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, Integer, MetaData, create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.api.routes import documents
from backend.app.api.routes.invoices import require_local_corrections
from backend.app.db.database import Base, get_db
from backend.app.main import app
from backend.app.services import ingestion_worker
from scripts.v3_cv import live_capture, p2_video_e2e as video


def main(out_dir):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    metadata = MetaData()
    for table in Base.metadata.sorted_tables:
        copied = table.to_metadata(metadata)
        for column in copied.c:
            if column.primary_key and isinstance(column.type, BigInteger):
                column.type = Integer()
    metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    storage = Path(tempfile.mkdtemp(prefix="p3-full-path-"))
    documents.UPLOAD_DIR = storage

    def db():
        with sessions() as session:
            yield session
    app.dependency_overrides[get_db] = db
    app.dependency_overrides[require_local_corrections] = lambda: None  # boucle locale simulée par TestClient ; la garde est testée ailleurs

    # 1. Acquisition : vidéo 1440p (≈ 129 DPI après redressement) et vidéo 1080p (≈ 97 DPI -> agrandissement x1,5 mesuré)
    results = {}
    pdf_path = video.SRC / "corpus-synthetique/pdf/facture-nominale.pdf"
    for label, size in (("1440p", (2560, 1440)), ("1080p", (1920, 1080))):
        video.W, video.H = size
        k = size[1] / 1080
        video.POSE_A = [(x * k + (size[0] - 1920 * k) / 2, y * k) for x, y in [(560, 60), (1360, 90), (1330, 1030), (590, 1000)]]
        mp4 = out / f"synthetic-{label}.mp4"
        video.build_video(mp4)
        capture = live_capture.run(mp4, out / f"captures-{label}", interval=1.0, max_captures=1, duration=60)
        meta = json.loads(Path(capture["saved"][0]).with_suffix(".json").read_text(encoding="utf-8"))
        results[label] = {"capture": {k: meta[k] for k in ("estimated_dpi", "low_resolution", "perspective_corrected", "review_required", "financial_approval") } | {"upscale_factor": meta.get("upscale_factor")},
                          "negotiated_resolution": capture["negotiated_resolution"], "rejections": capture["rejections"], "png": capture["saved"][0]}
    results["pdf_natif"] = {"png": str(pdf_path)}

    # 2-6. Ingestion -> OCR -> extraction -> contrôles -> pending
    with TestClient(app) as client:
        for label, item in results.items():
            path = Path(item["png"])
            mime = "application/pdf" if path.suffix == ".pdf" else "image/png"
            response = client.post("/api/v1/batches", files={"files": (path.name, path.read_bytes(), mime)},
                                   data={"document_type": "invoice", "supplier": "Synthetic"}, headers={"Idempotency-Key": f"p3-{label}"})
            item["batch_http"] = response.status_code
            while ingestion_worker.process_one(sessions, worker_id="p3-full-path", upload_dir=storage):
                pass
        export = client.get("/api/v1/exports/invoices.json").json()
        csv_text = client.get("/api/v1/exports/invoices.csv").text
    for label, record in zip(results, sorted(export["invoices"], key=lambda r: r["invoice_id"])):
        results[label]["export"] = {"fields": record["fields"], "validation": {k: record["validation"][k] for k in ("status", "requires_review")},
                                    "provenance": record["provenance"], "anomalies": record["anomalies"]}
    report = {"documents": len(export["invoices"]), "csv_rows": len(csv_text.strip().splitlines()) - 1, "results": results,
              "no_automatic_approval": all(r["validation"]["status"] == "pending" for r in export["invoices"]),
              "images_requiring_review": [r["invoice_id"] for r in export["invoices"] if r["validation"]["requires_review"]]}
    (out / "p3-full-path.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    return report


if __name__ == "__main__":
    r = main(sys.argv[1])
    print(json.dumps({k: (v if k != "results" else {l: {"capture": x.get("capture"), "fields": x.get("export", {}).get("fields"), "status": x.get("export", {}).get("validation"),
                                                       "withheld": x.get("export", {}).get("provenance", {}).get("withheld_fields"), "engines": x.get("export", {}).get("provenance", {}).get("ocr_engines")} for l, x in v.items()}) for k, v in r.items()}, indent=1, default=str))
