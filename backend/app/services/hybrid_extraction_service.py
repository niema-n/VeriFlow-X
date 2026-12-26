from pathlib import Path

import pymupdf

from backend.app.services import ocr_service


MIN_TEXT_LENGTH = 50


def extract_hybrid_pdf(file_path: Path, *, contextual=False) -> dict:
    """Conserve l'API PDF existante et choisit la méthode pour chaque page."""
    pages = []
    ocr_pages = 0
    trace = None
    with pymupdf.open(file_path) as document:
        for index, page in enumerate(document):
            text = page.get_text("text", sort=True).strip()
            method = "pymupdf"
            # Un court texte natif sans image ne nécessite pas de modèle OCR.
            if not text or (len(text) < MIN_TEXT_LENGTH and page.get_images()):
                if contextual:
                    text, rows, height = ocr_service.extract_page_ocr(page, spatial=True)
                else:
                    text = ocr_service.extract_page_ocr(page)
                trace = ocr_service.last_trace("scanned_pdf_page") if not contextual else \
                    ocr_service.ocr_engine_service.trace("easyocr", "layout_requires_easyocr", "scanned_pdf_page")
                method = trace["ocr_engine"]
                ocr_pages += 1
            elif contextual:
                from backend.app.services.document_layout_service import native_rows

                rows, height = native_rows(page), page.rect.height
            pages.append({
                "page_number": index + 1,
                "method": method,
                "text": text,
            })
            if method != "pymupdf":
                pages[-1].update(ocr_service.ocr_engine_service.visible_trace(trace))
            if contextual:
                pages[-1].update(layout_rows=rows, layout_height=height)
    return {
        "page_count": len(pages),
        "ocr_pages": ocr_pages,
        "extraction_mode": "hybrid",
        "text": "\n\n".join(page["text"] for page in pages if page["text"]),
        "pages": pages,
    }


def extract_hybrid_document(file_path: Path, *, ocr_layout="paragraph") -> dict:
    """Le mode contextuel expose les preuves géométriques à la qualification."""
    if ocr_layout not in {"paragraph", "spatial", "spatial_scaled", "contextual"}:
        raise ValueError("Mode OCR invalide.")
    if file_path.suffix.lower() == ".pdf":
        return extract_hybrid_pdf(file_path, contextual=True) if ocr_layout == "contextual" else extract_hybrid_pdf(file_path)
    if ocr_layout == "paragraph":
        result = ocr_service.extract_image_text(file_path)
    else:
        max_edge = ocr_service.SPATIAL_MAX_EDGE if ocr_layout == "spatial_scaled" else None
        result = ocr_service.extract_image_text(file_path, spatial=True, max_edge=max_edge)
    if ocr_layout == "contextual":
        for page in result["pages"]:
            page["layout_rows"] = page.pop("ocr_rows")
    return {
        "page_count": result["page_count"],
        "ocr_pages": result["page_count"],
        "extraction_mode": "hybrid",
        "text": result["text"],
        "pages": result["pages"],
    }
