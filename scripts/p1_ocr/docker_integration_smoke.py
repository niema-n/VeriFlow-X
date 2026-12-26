"""P1.11 : preuve d'exécution du routage OCR du backend, dans le conteneur, avec le vrai Tesseract.

Construit des PDF « scannés » (page rastérisée à 150 DPI, sans couche texte) à partir de PDF natifs du banc, puis appelle
``extract_hybrid_document`` sous chaque politique : easyocr (historique) et hybrid (défaut). Écrit la trace de chaque page."""

import json
import os
from pathlib import Path
import sys
import tempfile
import time

import pymupdf

sys.path[:0] = ["/work", "/work/scripts/v2_phase0"]
from backend.app.services import hybrid_extraction_service as hybrid, ocr_engine_service  # noqa: E402
from backend.app.services.field_extraction_service import extract_invoice_fields  # noqa: E402
from backend.app.services.field_verification_service import verify_extraction_fields  # noqa: E402
from backend.app.services import image_preprocessing_service as prep  # noqa: E402

manifest = json.loads(Path(os.environ["MANIFEST"]).read_text(encoding="utf-8"))
root = Path(os.environ["OCR_BENCH_ROOT"])
docs = [d for d in manifest["documents"] if d["chemin"].endswith(".pdf")][:int(os.environ.get("SMOKE_DOCS", "6"))]
out = {"tesseract_version": None, "documents": len(docs), "runs": {}}
with tempfile.TemporaryDirectory() as tmp:
    pdfs = []
    for d in docs:
        with pymupdf.open(root / d["chemin"]) as source:
            image = prep.render_pdf_page(source[0], 150)
        path = Path(tmp) / (Path(d["chemin"]).stem + "-scan.pdf")
        import io
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        pdf = pymupdf.open()
        page = pdf.new_page(width=595, height=842)
        page.insert_image(page.rect, stream=buffer.getvalue())
        pdf.save(path)
        pdfs.append((d, path))
    for policy in ("easyocr", "hybrid"):
        os.environ["OCR_ENGINE_POLICY"] = policy
        rows, started = [], time.perf_counter()
        for d, path in pdfs:
            t0 = time.perf_counter()
            result = hybrid.extract_hybrid_document(path)
            seconds = time.perf_counter() - t0
            fields = verify_extraction_fields(extract_invoice_fields(result["text"]), result)
            page = result["pages"][0]
            rows.append({"doc": Path(d["chemin"]).stem, "seconds": round(seconds, 2), "method": page["method"], "trace": {k: v for k, v in page.items() if k.startswith("ocr_")},
                         "chars": len(result["text"]), "ocr_pages": result["ocr_pages"],
                         "fields_found": sorted(k for k in ("invoice_number", "invoice_date", "total_ttc", "currency", "supplier") if fields.get(k) is not None)})
        out["runs"][policy] = {"total_seconds": round(time.perf_counter() - started, 1), "rows": rows}
out["tesseract_version"] = ocr_engine_service.tesseract_version()
Path(os.environ["SMOKE_OUT"]).write_text(json.dumps(out, indent=1), encoding="utf-8")
print(json.dumps({p: {"total_seconds": r["total_seconds"], "methods": sorted({x["method"] for x in r["rows"]})} for p, r in out["runs"].items()}))
