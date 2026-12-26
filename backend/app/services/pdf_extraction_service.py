
from pathlib import Path

import pymupdf


def extract_pdf_text(file_path: Path) -> dict:
    if not file_path.is_file():
        raise FileNotFoundError("Le document PDF est introuvable.")

    pages = []

    with pymupdf.open(file_path) as document:
        for index, page in enumerate(document):
            text = page.get_text("text", sort=True)

            pages.append({
                "page_number": index + 1,
                "text": text.strip()
            })

    full_text = "\n\n".join(
        page["text"] for page in pages
        if page["text"]
    )

    return {
        "page_count": len(pages),
        "text": full_text,
        "pages": pages,
        "requires_ocr": not bool(full_text.strip())
    }
