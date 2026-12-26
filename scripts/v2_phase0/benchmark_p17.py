"""P1.7 holdout benchmark. Run in a new directory outside the project."""

import argparse
from collections import Counter
from decimal import Decimal, InvalidOperation
import hashlib
import json
from math import ceil
import multiprocessing as mp
import os
from pathlib import Path
import statistics
import sys
import time
import unicodedata
from urllib.request import urlopen
from uuid import uuid4

import psutil
import pymupdf
from PIL import Image

from benchmark_v1 import CHAMPS, MONTANTS, Pic, egal


ROOT = Path(__file__).resolve().parents[2]
NATIVE = ("https://huggingface.co/datasets/djo33350/french-synthetic-document-test-samples"
          "/resolve/77093929500213b6dedc7841f6b4bbb3f86ae998")
SCANNED = ("https://raw.githubusercontent.com/sinouw/doc-ai-pipeline/"
           "466bf56f255ff7f114e7261ecdc12c43a4e51c9f/data/test")
FR_IDS = {"construction": ("BT-01-D03", "BT-07-D02"), "ecommerce": ("EC-01-D03", "EC-07-D02"),
          "restaurant": ("RE-01-D03", "RE-07-D02")}


def fetch(url, path):
    with urlopen(url, timeout=25) as response:
        data = response.read(2 * 1024 * 1024 + 1)
    if len(data) > 2 * 1024 * 1024:
        raise ValueError("Plafond par fichier externe dépassé.")
    path.write_bytes(data)
    return {"url": url, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}


def expected(label, native):
    if native:
        fields = dict(vendor_name=label["seller"]["legal_name"], invoice_number=label["document_number"],
                      invoice_date=label["issue_date"], currency=label["currency"])
        totals = label["printed_totals"]
        fields.update({field: Decimal(totals[key]) / 100 for field, key in
                       (("subtotal", "ht_cents"), ("tax", "vat_cents"), ("total", "ttc_cents"))})
        lines = [(line["label"], line["quantity"], Decimal(line["line_total_cents"]) / 100)
                 for line in label["line_items"]]
    else:
        fields = dict(vendor_name=label["seller_name"], invoice_number=label["invoice_number"],
                      invoice_date=label["issue_date"], currency=label["currency"],
                      subtotal=label["subtotal"], tax=label["vat_amount"], total=label["total"])
        lines = [(line["description"], line["quantity"], line["amount"]) for line in label["line_items"]]
    return fields, lines


def corpus(destination):
    for category, names in FR_IDS.items():
        for name in names:
            source = f"{NATIVE}/samples/{category}"
            pdf = destination / f"{name}.pdf"
            annotation = destination / f"{name}.json"
            media = fetch(f"{source}/pdf/{name}.pdf", pdf)
            label = fetch(f"{source}/ground_truth/{name}.json", annotation)
            yield pdf, "fr", "pdf_natif", media, label, expected(json.loads(annotation.read_bytes()), True)

    for language in ("fr", "en"):
        for number, extension in ((1, "png"), (2, "jpg"), (3, "png")):
            name = f"{language}-{number:03}"
            pdf = destination / f"{name}.pdf"
            annotation = destination / f"{name}.json"
            media = fetch(f"{SCANNED}/{name}.pdf", pdf)
            label = fetch(f"{SCANNED}/{name}.json", annotation)
            derived = destination / f"{name}.{extension}"
            with pymupdf.open(pdf) as scan:
                page = scan[0]
                if page.get_text().strip() or len(scan) != 1:
                    raise ValueError("Le PDF source doit être constitué d’une unique image.")
                pixmap = page.get_pixmap(dpi=170, alpha=False)
                with Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples) as image:
                    image.save(derived, **({"quality": 92} if extension == "jpg" else {}))
            yield derived, language, extension, media, label, expected(
                json.loads(annotation.read_bytes())["label"], False,
            )


def line_key(description, quantity, amount):
    text = unicodedata.normalize("NFKD", description or "").casefold()
    normalized = "".join(char for char in text if not unicodedata.combining(char))
    words = " ".join("".join(char if char.isalnum() else " " for char in normalized).split())
    try:
        quantity, amount = Decimal(str(quantity)), Decimal(str(amount))
    except InvalidOperation:
        return None
    return (words, quantity, amount) if words and quantity.is_finite() and amount.is_finite() else None


def line_counts(expected_lines, extracted):
    gold = Counter(line_key(*item) for item in expected_lines)
    if None in gold:
        raise ValueError("Annotation de ligne invalide.")
    predictions = Counter(line_key(line["description"], line["quantity"], line["line_total"])
                          for line in extracted)
    return {"expected": gold.total(), "predicted": predictions.total(),
            "true_positive": (gold & predictions).total()}


def measure(path, gold, base):
    from backend.app.services.document_file_service import validate_document_file
    from backend.app.services.field_extraction_service import extract_invoice_fields
    from backend.app.services.field_verification_service import verify_extraction_fields
    from backend.app.services.hybrid_extraction_service import extract_hybrid_document
    from backend.app.services.line_item_extraction_service import extract_line_items

    fields, lines = gold
    started = time.perf_counter()
    with Pic() as memory:
        try:
            validate_document_file(path)
            extraction = extract_hybrid_document(path)
            output = verify_extraction_fields(extract_invoice_fields(extraction["text"]), extraction)
            predictions = extract_line_items(path).get("lines", []) if path.suffix == ".pdf" else []
            scores = {
                key: ("abstention" if output[column] is None else
                      "correct" if egal(key, fields[key], output[column]) else "faux")
                for key, column in CHAMPS.items()
            }
            base.update(fields=scores, lines=line_counts(lines, predictions), ocr_pages=extraction["ocr_pages"],
                        review=bool(output["requires_review"]), technical_error=None)
        except Exception as error:
            base.update(fields=dict.fromkeys(CHAMPS, "abstention"), lines=line_counts(lines, []),
                        technical_error=type(error).__name__)
    return {**base, "seconds": time.perf_counter() - started, "max_rss_bytes": memory.max}


def ratio(n, d):
    return round(n / d, 4) if d else None


def summarize(rows):
    counts = Counter(status for row in rows for status in row["fields"].values())
    total = counts.total()
    answered = counts["correct"] + counts["faux"]
    lines = {key: sum(row["lines"][key] for row in rows) for key in ("expected", "predicted", "true_positive")}
    tp, predicted, expected_count = lines["true_positive"], lines["predicted"], lines["expected"]
    latencies = sorted(row["seconds"] for row in rows)
    return dict(documents=len(rows), fields=dict(counts), expected_fields=total, answered=answered,
                accuracy=ratio(counts["correct"], total), precision=ratio(counts["correct"], answered),
                abstention=ratio(counts["abstention"], total), false_rate=ratio(counts["faux"], total),
                monetary_correct=sum(row["fields"][key] == "correct" for row in rows for key in MONTANTS),
                monetary_expected=len(MONTANTS) * len(rows),
                dates_correct=sum(row["fields"]["invoice_date"] == "correct" for row in rows),
                dates_expected=len(rows),
                lines={**lines, "precision": ratio(tp, predicted), "recall": ratio(tp, expected_count),
                       "f1": ratio(2 * tp, predicted + expected_count)},
                median_s=statistics.median(latencies), p95_s=latencies[ceil(.95 * len(rows)) - 1],
                documents_per_minute=60 * len(rows) / sum(latencies),
                max_rss_bytes=max(row["max_rss_bytes"] for row in rows),
                technical_errors=sum(row["technical_error"] is not None for row in rows), retries=0)


def warm_ocr():
    import easyocr
    from backend.app.services import ocr_service
    original_reader = easyocr.Reader
    import torch
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    easyocr.Reader = lambda *a, **kw: original_reader(*a, **kw, download_enabled=False)
    try:
        ocr_service.get_ocr_reader()
    finally:
        easyocr.Reader = original_reader


def isolated_engine(schema):
    import sqlalchemy as sa
    from sqlalchemy.engine import make_url
    from sqlalchemy.pool import NullPool

    url = make_url(os.environ["VERIFLOW_P11_TEST_POSTGRES_URL"])
    cluster = os.environ["VERIFLOW_P11_TEST_POSTGRES_CLUSTER_ID"]
    if (url.drivername != "postgresql+psycopg" or url.host != "127.0.0.1"
            or url.port in {None, 5432, 45434, 55432, 55433} or url.database != "veriflow_p11_test"
            or url.username != "runner" or url.password or url.query or not cluster.isdecimal()
            or cluster in {"7713975692207310828", "7717006409320213000", "7717077683738413364"}):
        raise ValueError("PostgreSQL temporaire explicitement attesté requis.")
    engine = sa.create_engine(url, poolclass=NullPool, hide_parameters=True, connect_args={
        "hostaddr": "127.0.0.1", "connect_timeout": 5,
        "options": f"-c search_path={schema},pg_catalog -c statement_timeout=10000 -c lock_timeout=5000",
    })

    @sa.event.listens_for(engine, "connect")
    def verify_cluster(raw, _record):
        try:
            with raw.cursor() as cursor:
                cursor.execute("""
                    SELECT system_identifier::text, host(inet_server_addr()), inet_server_port(),
                           current_database(), session_user
                    FROM pg_catalog.pg_control_system()
                """)
                if cursor.fetchone() != (cluster, "127.0.0.1", url.port, url.database, url.username):
                    raise RuntimeError("Identité PostgreSQL inattendue.")
            raw.rollback()
        except BaseException:
            raw.close()
            raise
    return engine


def batch_worker(schema, storage, start, ready, stop):
    from sqlalchemy.orm import sessionmaker
    from backend.app.services.ingestion_worker import run_worker

    engine = isolated_engine(schema)
    try:
        with engine.connect():
            pass
        warm_ocr()
        ready.set()
        if start.wait(90) and not stop.is_set():
            run_worker(sessionmaker(engine), worker_id=f"p17-{os.getpid()}", upload_dir=storage,
                       stop=stop, poll_seconds=.1)
    finally:
        engine.dispose()


def batch_configuration(destination, entries, count):
    from alembic.config import Config
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.script import ScriptDirectory
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import sqlalchemy as sa
    from sqlalchemy.orm import sessionmaker

    from backend.app.api.routes import batches, documents
    from backend.app.db.database import get_db
    from backend.app.models import IngestionJob, Invoice, InvoiceValidationEvent

    schema = "p17_" + uuid4().hex
    engine = isolated_engine(schema)
    sessions = sessionmaker(engine)
    app = FastAPI()
    app.include_router(batches.router, prefix="/api/v1")
    storage = destination / f"batch-{count}-stockage"
    original_storage = documents.UPLOAD_DIR
    documents.UPLOAD_DIR = storage

    def dependency():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = dependency
    processes = []
    context = mp.get_context("spawn")
    start, stop = context.Event(), context.Event()
    peak = 0
    initialized = False

    def observe():
        return sum(psutil.Process(process.pid).memory_info().rss for process in processes if process.is_alive())

    try:
        with engine.begin() as db:
            db.execute(sa.schema.CreateSchema(schema))
            if db.scalar(sa.text("SELECT current_schema()")) != schema:
                raise RuntimeError("Schéma temporaire inattendu.")
            revisions = ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini"))).walk_revisions()
            with Operations.context(MigrationContext.configure(db)):
                for revision in reversed(list(revisions)):
                    revision.module.upgrade()
        initialized = True
        warm_start = time.perf_counter()
        readiness = []
        for _ in range(count):
            ready = context.Event()
            process = context.Process(target=batch_worker, args=(schema, storage, start, ready, stop))
            process.start()
            processes.append(process)
            readiness.append(ready)
        while not all(event.is_set() for event in readiness):
            if time.perf_counter() - warm_start > 90 or not all(p.is_alive() for p in processes):
                raise RuntimeError("Démarrage des workers non confirmé.")
            peak = max(peak, observe())
            time.sleep(.05)
        warm_seconds = time.perf_counter() - warm_start
        files = [("files", (filename, data, "application/octet-stream")) for filename, data, _ in entries]
        with TestClient(app) as client:
            t0 = time.perf_counter()
            response = client.post("/api/v1/batches", files=files,
                                   data={"document_type": "invoice", "supplier": "Benchmark synthétique"})
            response.raise_for_status()
            submit_seconds = time.perf_counter() - t0
            batch = response.json()
            if batch["job_count"] != 4 or batch["counts"]["failed"] != 2:
                raise RuntimeError("Le lot doit contenir quatre jobs et deux rejets de validation.")
            start.set()
            while True:
                peak = max(peak, observe())
                with sessions() as db:
                    jobs = list(db.scalars(sa.select(IngestionJob).order_by(IngestionJob.batch_position)))
                if all(job.status in ("succeeded", "failed") for job in jobs):
                    break
                if time.perf_counter() - t0 > 180 or not all(p.is_alive() for p in processes):
                    raise RuntimeError("Traitement du lot interrompu ou délai dépassé.")
                time.sleep(.05)
        duration = time.perf_counter() - t0
        with sessions() as db:
            decisions = db.scalar(sa.select(sa.func.count()).select_from(InvoiceValidationEvent))
            invoices = db.scalars(sa.select(Invoice.validation_status)).all()
        if decisions or any(status != "pending" for status in invoices):
            raise RuntimeError("Une décision financière inattendue a été détectée.")
        rows = [dict(file=entries[job.batch_position - 1][0], format=entries[job.batch_position - 1][2],
                     status=job.status, attempts=job.attempts,
                     seconds_from_queue=(job.updated_at - job.created_at).total_seconds()) for job in jobs]
        by_format = {}
        for kind in sorted({row["format"] for row in rows}):
            latencies = sorted(row["seconds_from_queue"] for row in rows if row["format"] == kind)
            by_format[kind] = dict(documents=len(latencies), median_queue_s=statistics.median(latencies),
                                   p95_queue_s=latencies[ceil(.95 * len(latencies)) - 1],
                                   documents_per_minute_of_batch=60 * len(latencies) / duration)
        return dict(workers=count, batch_id=batch["id"], warm_seconds=warm_seconds, submit_seconds=submit_seconds,
                    duration_seconds=duration, worker_peak_rss_bytes=peak, invalid_rejected=2, decisions=decisions,
                    persisted_invoices=len(invoices), documents_per_minute=60 * len(rows) / duration,
                    technical_errors=sum(row["status"] != "succeeded" for row in rows),
                    retries=sum(row["attempts"] - 1 for row in rows), jobs=rows, formats=by_format)
    finally:
        stop.set()
        start.set()
        for process in processes:
            process.join(10)
            if process.is_alive():
                process.terminate()
                process.join(5)
        try:
            if initialized:
                with engine.begin() as db:
                    db.execute(sa.schema.DropSchema(schema, cascade=True))
        finally:
            engine.dispose()
            documents.UPLOAD_DIR = original_storage


def run_batch(destination, report):
    entries = []
    names = {"BT-01-D03.pdf", "EC-01-D03.pdf", "fr-001.png", "en-002.jpg"}
    for row in report["samples"]:
        if row["file"] in names:
            data = (destination / row["file"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != row["sha256"]:
                raise RuntimeError("Empreinte du document de benchmark modifiée.")
            entries.append((row["file"], data, row["format"]))
    if len(entries) != 4:
        raise ValueError("Le sous-lot figé est incomplet.")
    entries.extend([("invalid.pdf", b"%PDF-broken", "invalide"), ("video.mp4", b"invalid", "invalide")])
    for count in (1, 2):
        result = batch_configuration(destination, entries, count)
        report.setdefault("batch", []).append(result)
        print(json.dumps(result), flush=True)
        (destination / "evaluation-p17.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


def run_quality(destination):
    destination.mkdir(exist_ok=False)
    fixtures = [(path, gold, dict(file=path.name, language=language, format=kind, source=media, annotation=label,
                                 sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
                for path, language, kind, media, label, gold in corpus(destination)]
    start = time.perf_counter()
    with Pic() as warm_memory:
        warm_ocr()
    warm_seconds = time.perf_counter() - start
    samples = []
    for path, gold, base in fixtures:
        result = measure(path, gold, base)
        samples.append(result)
        print(f"{path.name}: {result['seconds']:.3f}s · {result['technical_error'] or 'ok'}", flush=True)
    groups = {"global": samples}
    for row in samples:
        for key in (row["format"], "images" if row["format"] != "pdf_natif" else "pdf",
                    "langue_" + row["language"], row["format"] + "_" + row["language"]):
            groups.setdefault(key, []).append(row)
    report = dict(samples=samples, groups={group: summarize(rows) for group, rows in groups.items()},
                  torch_threads=2, ocr_warmup_s=warm_seconds, ocr_warmup_max_rss_bytes=warm_memory.max)
    (destination / "evaluation-p17.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--batch", action="store_true", help="Comparer 1 et 2 workers sur PostgreSQL temporaire.")
    args = parser.parse_args()
    destination = args.destination.resolve()
    if destination.is_relative_to(ROOT) or any(part.casefold().startswith("onedrive") for part in destination.parts):
        parser.error("Dossier de résultats hors dépôt et OneDrive requis.")
    sys.path.insert(0, str(ROOT))
    if args.batch:
        # The imported application must never load the project configuration.
        if not os.environ.get("VERIFLOW_ENV_FILE") or os.environ.get("DATABASE_URL") != "sqlite://":
            parser.error("Configuration vide, SQLite par défaut et DSN PostgreSQL de test explicite requis.")
        report = json.loads((destination / "evaluation-p17.json").read_bytes())
        if "batch" in report:
            parser.error("Une campagne Batch est déjà présente dans ce rapport.")
        run_batch(destination, report)
    else:
        run_quality(destination)


if __name__ == "__main__":
    main()
