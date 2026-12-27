"""DOC.35-36 — évaluation sur le corpus gelé : un mode par processus (mémoire mesurée séparément), jamais en parallèle.

    python -m scripts.p7.evaluer_gele figer <corpus> <gel.json>
    python -m scripts.p7.evaluer_gele run <corpus> <mode> <sortie.jsonl>   mode : tesseract|easyocr|hybride|hybride_sans_critere
    python -m scripts.p7.evaluer_gele resume <corpus> <gel.json> <sorties...>
"""
from __future__ import annotations

import collections
import hashlib
import json
import sys
import time
from pathlib import Path

from scripts.p1_ocr.ocr_metrics import cer, wer
from scripts.p7.evaluer import CRITICAL, FIELDS, verdict

ROOT = Path(__file__).resolve().parents[2]
FROZEN = ["backend/app/services/" + name for name in (
    "document_analysis_service.py", "document_representation.py", "structured_extraction_service.py",
    "field_extraction_service.py", "field_verification_service.py", "value_location.py", "vat_breakdown_service.py",
    "ocr_service.py", "ocr_engine_service.py", "line_item_extraction_service.py", "ocr_table_service.py")] + [
    "scripts/p7/criteres_doc35.json", "scripts/p7/corpus_gele.py", "scripts/p7/evaluer_gele.py"]
digest = lambda path: hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def manifest(corpus: Path) -> list[dict]:
    return json.loads((corpus / "manifeste.json").read_text(encoding="utf-8"))


def freeze(corpus: Path, target: Path) -> None:
    if target.exists():
        raise SystemExit("Déjà figé.")
    state = {"code": {name: digest(ROOT / name) for name in FROZEN}, "manifeste": digest(corpus / "manifeste.json"),
             "documents": {d["id"]: d["sha256"] for d in manifest(corpus)}, "fige_le": time.strftime("%Y-%m-%d %H:%M:%S")}
    target.write_text(json.dumps(state, indent=1), encoding="utf-8")
    print("figé :", len(state["code"]), "fichiers,", len(state["documents"]), "documents")


def run(corpus: Path, mode: str, output: Path) -> None:
    import resource

    from backend.app.services import document_analysis_service as a

    engine = mode if mode in ("tesseract", "easyocr") else None
    if mode == "hybride_sans_critere":
        a.printed_inconsistency = lambda *args: False
        a.second_reading_useless = lambda *args: False
    with output.open("w", encoding="utf-8") as stream:
        for document in manifest(corpus):
            row = {"id": document["id"], "mode": mode, "condition": document["condition"], "template": document["template"]}
            started = time.perf_counter()
            try:
                result = a.analyze(corpus / document["file"], engine=engine)
                fields = result["fields"]
                row["verdicts"] = {n: verdict(n, document["expected"][n], fields.get(n)) for n in FIELDS}
                row["values"] = {n: fields.get(n) for n in FIELDS}
                text = result["extraction"]["text"]
                row["cer"], row["wer"] = cer(document["text"], text), wer(document["text"], text)
                pages = result["analysis"]["representation"]
                row["confidence"] = [p.get("mean_conf") for p in pages if p["method"] != "pymupdf"]
                row["decisions"] = [d["reason"] for d in result["analysis"]["decisions"]]
            except Exception as failure:  # compté, jamais écarté
                row["error"] = type(failure).__name__
            row["seconds"] = round(time.perf_counter() - started, 2)
            # pic du processus et du plus gros sous-processus Tesseract, en Mo (Linux : ru_maxrss en Kio)
            row["peak_mb"] = round((resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                                    + resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss) / 1024)
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            stream.flush()
            print("G", mode, row["id"], row["seconds"], flush=True)


def resume(corpus: Path, frozen: Path, outputs: list[Path]) -> None:
    state = json.loads(frozen.read_text(encoding="utf-8"))
    changed = [name for name, value in state["code"].items() if digest(ROOT / name) != value]
    print("fichiers modifiés depuis le gel :", changed or "aucun")
    values = {}
    for output in outputs:
        rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
        done = [r for r in rows if "verdicts" in r]
        count = collections.Counter(v for r in done for v in r["verdicts"].values())
        asserted = count["correct"] + count["wrong"]
        times = sorted(r["seconds"] for r in rows)
        values[rows[0]["mode"]] = {r["id"]: r.get("values") for r in rows}
        print(json.dumps({
            "mode": rows[0]["mode"], "documents": len(rows), "exceptions": len(rows) - len(done),
            "champs_attendus": sum(d["expected"][n] is not None for d in manifest(corpus) for n in FIELDS),
            "exacts": count["correct"], "faux": count["wrong"], "abstentions": count["abstention"],
            "absents_reconnus": count["correct_absent"],
            "faux_critiques": sum(r["verdicts"][n] == "wrong" for r in done for n in CRITICAL),
            "taux_faux": round(count["wrong"] / asserted, 4) if asserted else None,
            "documents_complets": sum(all(v in ("correct", "correct_absent") for v in r["verdicts"].values()) for r in done),
            "cer": round(sum(r["cer"] for r in done) / len(done), 4), "wer": round(sum(r["wer"] for r in done) / len(done), 4),
            "mediane_s": times[len(times) // 2], "p95_s": times[max(0, -(-len(times) * 95 // 100) - 1)],
            "pic_mo": max(r["peak_mb"] for r in rows),
            "faux_par_champ": dict(collections.Counter(n for r in done for n, v in r["verdicts"].items() if v == "wrong")),
        }, ensure_ascii=False))
    if {"hybride", "hybride_sans_critere"} <= values.keys():
        print("écarts raccourcis :", [i for i, v in values["hybride"].items() if v != values["hybride_sans_critere"][i]])


if __name__ == "__main__":
    command, corpus = sys.argv[1], Path(sys.argv[2])
    if command == "figer":
        freeze(corpus, Path(sys.argv[3]))
    elif command == "run":
        run(corpus, sys.argv[3], Path(sys.argv[4]))
    else:
        resume(corpus, Path(sys.argv[3]), [Path(p) for p in sys.argv[4:]])
