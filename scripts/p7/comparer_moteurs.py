"""DOC.35-36 (DASH.27) — Tesseract et EasyOCR sur les MÊMES documents annotés (partition DEV synthétique).

Aucun corpus scellé (EVAL, TEST, QUAL) n'est lu. Un moteur puis l'autre, jamais en même temps.
  python -m scripts.p7.comparer_moteurs run <sortie.jsonl> [documents]     (dans le conteneur hors ligne)
  python -m scripts.p7.comparer_moteurs resume <sortie.jsonl>
"""
from __future__ import annotations

import collections
import json
import sys
import time
from pathlib import Path

from scripts.p1_ocr.ocr_metrics import cer, wer
from scripts.p7.evaluer import CRITICAL, documents, verdict

ENGINES = ("tesseract", "easyocr")


def selection(count: int) -> list[dict]:
    """Images et PDF scannés de DEV, répartis également entre (format, qualité) ; ordre fixe."""
    groups = collections.defaultdict(list)
    for document in sorted(documents("DEV", ["synth"]), key=lambda d: d["id"]):
        if document["format"] != "pdf_native":
            groups[(document["format"], document.get("quality"))].append(document)
    chosen = []
    while len(chosen) < count and any(groups.values()):
        for key in sorted(groups, key=str):
            if groups[key] and len(chosen) < count:
                chosen.append(groups[key].pop(0))
    return chosen


def run(output: Path, count: int) -> None:
    from backend.app.services.document_analysis_service import analyze

    truth = {d["id"]: d for d in json.loads(Path("/corpus/manifeste.json").read_text(encoding="utf-8"))["documents"]}
    with output.open("w", encoding="utf-8") as stream:
        for engine in ENGINES:
            for index, document in enumerate(selection(count)):
                started = time.perf_counter()
                row = {"id": document["id"], "format": document["format"], "quality": document.get("quality"),
                       "engine": engine}
                try:
                    result = analyze(document["file"], engine=engine)
                    fields, text = result["fields"], result["extraction"]["text"]
                    row["verdicts"] = {name: verdict(name, document["expected"].get(name), fields.get(name))
                                       for name in document["scored"]}
                    reference = truth[document["id"]]["text"]
                    row["cer"], row["wer"] = cer(reference, text), wer(reference, text)
                except Exception as failure:  # compté comme échec, jamais écarté
                    row["error"] = type(failure).__name__
                row["seconds"] = round(time.perf_counter() - started, 2)
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                stream.flush()
                print(f"{engine} {index + 1}/{count} {row['seconds']} s", flush=True)


def resume(path: Path) -> None:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    common = set.intersection(*({r["id"] for r in rows if r["engine"] == e and "verdicts" in r} for e in ENGINES))
    for engine in ENGINES:
        mine = [r for r in rows if r["engine"] == engine and r["id"] in common]
        outcomes = collections.Counter(v for r in mine for v in r["verdicts"].values())
        critical = sum(r["verdicts"].get(name) == "wrong" for r in mine for name in CRITICAL)
        times = sorted(r["seconds"] for r in mine)
        rank = lambda q: times[min(len(times) - 1, max(0, -(-len(times) * q // 100) - 1))]
        mean = lambda key: round(sum(r[key] for r in mine) / len(mine), 4)
        print(json.dumps({"engine": engine, "documents": len(mine), "fields": dict(outcomes),
                          "critical_wrong": critical, "cer": mean("cer"), "wer": mean("wer"),
                          "median_s": times[len(times) // 2], "p95_s": rank(95),
                          "errors": sum("error" in r for r in rows if r["engine"] == engine)}, ensure_ascii=False))


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(Path(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 24)
    else:
        resume(Path(sys.argv[2]))
