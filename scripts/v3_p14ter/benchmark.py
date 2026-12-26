"""Compare V2 and the hybrid pipeline in separate CPU processes on frozen DEV."""

import argparse
from collections import Counter
from decimal import Decimal
from importlib.metadata import version
import json
from math import ceil
from pathlib import Path
import platform
import resource
import signal
from statistics import median
import sys
from time import perf_counter, process_time

import pymupdf
from PIL import Image

from .prepare_dev import digest, load

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v2_phase0"))
from benchmark_p17 import line_key
from benchmark_v1 import CHAMPS, MONTANTS, egal

from backend.app.services import ocr_service
from backend.app.services.document_file_service import validate_document_file
from backend.app.services.field_extraction_service import extract_invoice_fields
from backend.app.services.field_verification_service import verify_extraction_fields
from backend.app.services.hybrid_extraction_service import extract_hybrid_document
from backend.app.services.line_item_extraction_service import extract_line_items

FINANCIAL = MONTANTS | {"currency", "invoice_date"}


def baseline(path):
    extraction = extract_hybrid_document(path)
    fields = verify_extraction_fields(extract_invoice_fields(extraction["text"]), extraction)
    lines = extract_line_items(path)["lines"] if path.suffix == ".pdf" else []
    return fields, lines, [bool(page["text"].strip()) for page in extraction["pages"]]


def configure_cpu():
    import cv2
    import easyocr
    import torch

    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    cv2.setNumThreads(1)
    # One process per variant, with lazy initialization on the first OCR page.
    reader = easyocr.Reader
    easyocr.Reader = lambda *args, **kwargs: reader(*args, **{**kwargs, "download_enabled": False})


def line_scores(expected, lines):
    def name(description):
        key = line_key(description, 1, 1)
        return key[0] if key else None

    gold = Counter(name(line[0]) for line in expected)
    predicted = Counter(name(line["description"]) for line in lines)
    expected_amounts = Counter((name(description), Decimal(str(amount))) for description, _, amount in expected)
    emitted_amounts = Counter((name(line["description"]), Decimal(str(line["line_total"]))) for line in lines
                              if line["line_total"] is not None)
    correct_amounts = (expected_amounts & emitted_amounts).total()
    # An amount on an unmatched designation is also unsupported by the benchmark.
    return dict(expected=gold.total(), predicted=predicted.total(), tp=(gold & predicted).total(),
                correct_amounts=correct_amounts, unsupported_amounts=emitted_amounts.total() - correct_amounts,
                missing_amounts=predicted.total() - emitted_amounts.total())


def timeout(*_):
    raise TimeoutError("Délai de traitement de 300 s dépassé")


def measure(operation, path, row):
    error = None
    started, cpu = perf_counter(), process_time()
    signal.setitimer(signal.ITIMER_REAL, 300)
    try:
        validate_document_file(path)
        fields, lines, pages = operation(path)
    except Exception as exc:
        fields, lines, pages, error = {}, [], [], f"{type(exc).__name__}: {exc}"
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    elapsed, cpu_seconds = perf_counter() - started, process_time() - cpu
    return dict(file=path.name, cohort=row["cohort"], kind="native" if path.suffix == ".pdf" else "image",
                seconds=elapsed, cpu_seconds=cpu_seconds, peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
                pages_done=sum(pages), pages=len(pages) or row["pages"], error=error,
                fields={key: ("abstention" if fields.get(column) is None else
                              "correct" if egal(key, row["fields"][key], fields[column]) else "faux")
                        for key, column in CHAMPS.items()},
                obtained={key: fields.get(column) for key, column in CHAMPS.items()},
                lines=line_scores(row["lines"], lines), review=fields.get("requires_review"))


def ratio(num, den):
    return num / den if den else None


def latency(values):
    values = sorted(values)
    return dict(median=median(values), p95=values[ceil(.95 * len(values)) - 1]) if values else None


def summarize(rows):
    counts = Counter(value for row in rows for value in row["fields"].values())
    answered = counts["correct"] + counts["faux"]
    lines = {key: sum(row["lines"][key] for row in rows) for key in rows[0]["lines"]}
    pages = sum(row["pages"] for row in rows)
    return dict(documents=len(rows), fields=dict(counts), accuracy=ratio(counts["correct"], counts.total()),
                coverage=ratio(answered, counts.total()), precision=ratio(counts["correct"], answered),
                abstention=ratio(counts["abstention"], counts.total()),
                financial_false=sum(row["fields"][key] == "faux" for row in rows for key in FINANCIAL),
                lines={**lines, "precision": ratio(lines["tp"], lines["predicted"]),
                       "recall": ratio(lines["tp"], lines["expected"]),
                       "f1": ratio(2 * lines["tp"], lines["expected"] + lines["predicted"])},
                pages=pages, pages_done=sum(row["pages_done"] for row in rows),
                errors=sum(bool(row["error"]) for row in rows),
                wall_per_page_s=latency(row["seconds"] / row["pages"] for row in rows),
                cpu_per_page_s=latency(row["cpu_seconds"] / row["pages"] for row in rows),
                pages_per_hour=3600 * pages / sum(row["seconds"] for row in rows),
                peak_rss_bytes=max(row["peak_rss_bytes"] for row in rows))


def run(mode, dev, destination):
    signal.signal(signal.SIGALRM, timeout)
    configure_cpu()
    operation = baseline
    if mode == "hybrid":
        from .pipeline import extract

        operation = extract
    manifest = dev / "manifest.json"
    cases = load(manifest)
    for case in cases:
        path = dev / case["file"]
        if path.resolve().parent != dev.resolve() or digest(path) != case["sha256"]:
            raise ValueError(f"Document DEV inattendu : {path}")
        with (pymupdf.open(path) if path.suffix == ".pdf" else Image.open(path)) as doc:
            case["pages"] = len(doc) if path.suffix == ".pdf" else 1
    first = next(case for case in cases if Path(case["file"]).suffix != ".pdf")

    def execute(case):
        row = measure(operation, dev / case["file"], case)
        print(mode, row["file"], round(row["seconds"], 3), dict(Counter(row["fields"].values())),
              row["lines"]["tp"], row["error"] or "", flush=True)
        return row

    cold = execute(first)
    rows = [execute(case) for case in cases]
    groups = {"all": rows, **{kind: [row for row in rows if row["kind"] == kind] for kind in ("image", "native")}}
    for cohort in sorted({row["cohort"] for row in rows}):
        groups[cohort] = [row for row in rows if row["cohort"] == cohort]
    evidence = dict(mode=mode, dev_manifest_sha256=digest(manifest), cold=cold,
                    runtime=platform.python_version(), versions={p: version(p) for p in ("easyocr", "PyMuPDF", "torch")},
                    groups={key: summarize(group) for key, group in groups.items()}, documents=rows)
    with destination.open("x", encoding="utf-8") as stream:
        json.dump(evidence, stream, default=str, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["baseline", "hybrid"])
    parser.add_argument("dev", type=Path)
    parser.add_argument("destination", type=Path)
    run(**vars(parser.parse_args()))
