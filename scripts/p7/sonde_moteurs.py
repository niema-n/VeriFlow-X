"""P7.B1.3 — sonde DEV des moteurs et prétraitements sur images : rappel des mots porteurs de chiffres et des mots,
précision, latence. Lecture des seuls documents DEV.

Usage (conteneur) : python -m scripts.p7.sonde_moteurs <corpus> <sortie.json> [variante ...]
"""
import json
import re
import sys
import time
import unicodedata
from collections import Counter
from pathlib import Path

from backend.app.services import document_representation as rep
from backend.app.services.document_file_service import load_document_image

VARIANTS = {
    "tess4": lambda image: rep.tesseract_page(image, 1, psm="4"),
    "tess6": lambda image: rep.tesseract_page(image, 1, psm="6"),
    "tess3": lambda image: rep.tesseract_page(image, 1, psm="3"),
    "tess4_filets": lambda image: rep.tesseract_page(image, 1, psm="4", remove_rules=False),
    "easyocr": lambda image: rep.easyocr_page(image, 1),
}


def bag(text):
    text = "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))
    return Counter(re.findall(r"[a-z0-9]+(?:[.,/-][a-z0-9]+)*", text))


def main(corpus, output, names):
    documents = [d for d in json.loads((corpus / "manifeste.json").read_text(encoding="utf-8"))["documents"]
                 if d["split"] == "DEV" and d["format"] in ("png", "jpg")]
    rows = []
    for document in documents:
        image = load_document_image(corpus / document["path"])
        truth = bag(document["text"])
        for name in names:
            started = time.perf_counter()
            try:
                page = VARIANTS[name](image)
                got = bag(rep.page_text(page))
                error = None
            except Exception as failure:  # mesure de robustesse
                got, error, page = Counter(), type(failure).__name__, {"mean_conf": None}
            digits = Counter({k: v for k, v in truth.items() if any(c.isdigit() for c in k)})
            rows.append({"id": document["id"], "quality": document["quality"], "variant": name,
                         "seconds": round(time.perf_counter() - started, 2), "error": error,
                         "conf": page["mean_conf"], "words": [sum((truth & got).values()), sum(truth.values())],
                         "digits": [sum((digits & got).values()), sum(digits.values())],
                         "produced": sum(got.values())})
    output.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    for name in names:
        part = [r for r in rows if r["variant"] == name]
        times = sorted(r["seconds"] for r in part)
        total = lambda key, i: sum(r[key][i] for r in part)
        print(f"{name:14s} chiffres {total('digits', 0) / total('digits', 1):.3f}  mots {total('words', 0) / total('words', 1):.3f}"
              f"  precision {total('words', 0) / max(1, sum(r['produced'] for r in part)):.3f}"
              f"  latence med {times[len(times) // 2]:.2f}s max {times[-1]:.2f}s  erreurs {sum(bool(r['error']) for r in part)}")
        by_quality = {}
        for r in part:
            hit = by_quality.setdefault(r["quality"], [0, 0])
            hit[0] += r["digits"][0]
            hit[1] += r["digits"][1]
        print("      chiffres par qualite :", {k: round(v[0] / v[1], 2) for k, v in by_quality.items()})


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:] or list(VARIANTS))
