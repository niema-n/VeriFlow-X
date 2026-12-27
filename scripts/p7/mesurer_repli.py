"""DOC.33 — sur DEV : ce que la seconde lecture EasyOCR ajoute, retire ou fausse, et ce qu'elle coûte.

    python -m scripts.p7.mesurer_repli <sortie.jsonl>     (conteneur hors ligne)
Aucun corpus scellé n'est lu.
"""
import json
import sys
import time
from pathlib import Path

from backend.app.services import document_analysis_service as a
from scripts.p7.evaluer import documents, verdict


def main(output: Path) -> None:
    images = [d for d in documents("DEV", ["synth", "ieb"]) if d["format"] != "pdf_native"]
    with output.open("w", encoding="utf-8") as stream:
        for document in sorted(images, key=lambda d: d["id"]):
            started = time.perf_counter()
            first = a.analyze(document["file"], engine="tesseract")
            fast = time.perf_counter() - started
            pages = first["analysis"]["representation"]
            fields = first["fields"]
            row = {"id": document["id"], "first_s": round(fast, 2), "insufficient": a.insufficient(fields),
                   "confidence": min((p.get("mean_conf") or 0) for p in pages),
                   "missing": {n: (fields["verification"]["fields"].get(n) or {}).get("reasons") or ["absent"]
                               for n in a.FIELD_NAMES if fields.get(n) is None},
                   "first": {n: verdict(n, document["expected"].get(n), fields.get(n)) for n in document["scored"]}}
            if row["insufficient"]:
                started = time.perf_counter()
                full = a.analyze(document["file"])["fields"]
                row["full_s"] = round(time.perf_counter() - started, 2)
                row["full"] = {n: verdict(n, document["expected"].get(n), full.get(n)) for n in document["scored"]}
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            stream.flush()
            print("M", row["id"], row["insufficient"], row.get("full_s"), flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
