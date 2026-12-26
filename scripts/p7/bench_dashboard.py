"""DASH.47 : jeu synthétique ISOLÉ et mesures (PostgreSQL temporaire uniquement, jamais la base de démonstration).

    python -m scripts.p7.bench_dashboard <volume> [volume ...]

`seed` crée des documents, factures, extractions, corrections, travaux et lots variés (anomalies, doublons,
fournisseurs divergents, devises, statuts) dans le schéma courant. Aucune de ces données n'est réelle.
"""

import json
import random
import sys
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import insert, text

from backend.app.models.document import Document
from backend.app.models.extraction_result import ExtractionResult
from backend.app.models.ingestion_job import IngestionBatch, IngestionJob
from backend.app.models.invoice import Invoice
from backend.app.models.invoice_correction import InvoiceCorrection

SUPPLIERS = ["Société Atlas", "Atlas SARL", "Menara Équipement", "Rivage Distribution", "Kestrel Office Co",
             "Qualitex Industrie"]
FIELD_WARNINGS = ["Champ ambigu ou invalide : supplier.", "Champ ambigu ou invalide : invoice_number.",
                  "Champs non détectés ou non fiables : customer, invoice_date.",
                  "Incohérence : HT + TVA différent du TTC.", "Avertissement libre sur le montant"]


def seed(db, volume: int, rng: random.Random) -> None:
    now = datetime.now(timezone.utc)
    documents, invoices, extractions, corrections = [], [], [], []
    for index in range(1, volume + 1):
        kind = rng.choices(["invoice", "purchase_order", "delivery_note"], [90, 5, 5])[0]
        created = now - timedelta(days=rng.randrange(0, 120), seconds=rng.randrange(0, 80000))
        supplier = rng.choice(SUPPLIERS)
        documents.append({"id": index, "filename": f"bench-{index}.pdf", "document_type": kind, "supplier": supplier,
                          "status": "registered", "created_at": created})
        if kind != "invoice" or rng.random() < 0.05:
            continue
        warnings = rng.sample(FIELD_WARNINGS, rng.choice([0, 0, 0, 1, 2]))
        read = supplier if rng.random() > 0.1 else rng.choice(SUPPLIERS)
        subtotal = Decimal(rng.randrange(100, 500000)) / 100
        vat = (subtotal / 5).quantize(Decimal("0.01"))
        total = None if rng.random() < 0.04 else subtotal + vat + (Decimal("1.00") if rng.random() < 0.05 else 0)
        number = f"F-{rng.randrange(1, max(2, volume // 2))}" if rng.random() > 0.03 else None
        currency = rng.choice(["EUR", "MAD", "USD"]) if rng.random() > 0.03 else None
        invoice_date = None if rng.random() < 0.05 else date(2026, 1, 1) + timedelta(days=rng.randrange(300))
        invoice_id = len(invoices) + 1
        invoices.append({"id": invoice_id, "document_id": index, "invoice_number": number, "invoice_date": invoice_date,
                         "supplier_name": read if rng.random() > 0.03 else None, "customer_name": "Client",
                         "subtotal_ht": subtotal, "vat_amount": vat, "total_ttc": total, "currency": currency,
                         "validation_status": rng.choices(["pending", "approved", "rejected"], [8, 1, 1])[0],
                         "requires_review": bool(warnings) or rng.random() < 0.1, "created_at": created,
                         "updated_at": created})
        if invoices[:-1] and rng.random() < 0.06:  # même facture importée deux fois : doublon probable
            twin = rng.choice(invoices[-60:-1] or invoices[:-1])
            invoices[-1].update({key: twin[key] for key in ("invoice_number", "supplier_name", "total_ttc", "currency")})
        native = rng.random() < 0.6
        fields = {"warnings": warnings, "requires_review": bool(warnings), "amounts_consistent": rng.random() > 0.05,
                  "invoice_number": number, "supplier": read, "total_ttc": None if total is None else str(total),
                  "verification": {"text_source": "native" if native else "ocr",
                                   "withheld": ["total_ttc"] if total is None and rng.random() < 0.5 else []},
                  "provenance": {"pages": [{"page_number": 1, "method": "pymupdf"} if native else
                                           {"page_number": 1, "method": "tesseract", "ocr_engine": "tesseract"}]}}
        run = {"status": "succeeded", "duration_ms": rng.randrange(20, 90000),
               "pages": [{"engine": None if native else "tesseract", "mean_score": None if native else 0.9}]}
        extractions.append({"document_id": index, "run_kind": "analysis", "extraction_method": "hybrid",
                            "extracted_text": "x", "extracted_fields": fields, "warnings": warnings, "ocr_run": run,
                            "created_at": created})
        if not native and rng.random() < 0.05:
            extractions.append({"document_id": index, "run_kind": "reextraction", "extraction_method": "easyocr",
                                "extracted_text": "x", "extracted_fields": {}, "warnings": [], "created_at": now,
                                "ocr_run": {"status": "succeeded", "duration_ms": rng.randrange(9000, 90000),
                                            "pages": [{"engine": "easyocr", "mean_score": 0.7}]}})
        if rng.random() < 0.03:  # facture corrigée par un humain, parfois avec un champ qui lève un avertissement
            field = rng.choice(["supplier_name", "invoice_number", "customer_name"])
            value = invoices[-1][field] if rng.random() < 0.8 else "autre"
            corrections.append({"invoice_id": invoice_id, "field_name": field, "old_value": "ancien", "new_value": value,
                                "reason": "essai", "corrected_at": now - timedelta(seconds=rng.randrange(50))})
    batches, jobs = [], []
    for position in range(0, volume, 50):
        batch = uuid.UUID(int=rng.getrandbits(128))
        entries = [{"name": f"bench-{position + i + 1}.pdf"} for i in range(min(50, volume - position))]
        if rng.random() < 0.3:
            entries.append({"name": "refus.pdf", "error": "refusé"})
        created = now - timedelta(days=rng.randrange(0, 120), seconds=position)
        batches.append({"id": batch, "idempotency_key": f"bench-{position}", "request_sha256": "0" * 64,
                        "created_at": created, "manifest": entries})
        for i in range(min(50, volume - position)):
            failed = rng.random() < 0.02
            jobs.append({"idempotency_key": f"bench-job-{position + i}", "source": "batch", "document_type": "invoice",
                         "document_id": position + i + 1, "batch_id": batch, "batch_position": i + 1,
                         "status": "failed" if failed else "succeeded", "attempts": 1, "max_attempts": 3,
                         "created_at": created, "updated_at": created, "error": "panne" if failed else None,
                         "result": None if failed else {"ok": True}})
    for model, rows in ((Document, documents), (Invoice, invoices), (ExtractionResult, extractions),
                        (InvoiceCorrection, corrections), (IngestionBatch, batches), (IngestionJob, jobs)):
        for start in range(0, len(rows), 2000):
            db.execute(insert(model), rows[start:start + 2000])
    db.commit()


def main(volumes: list[int]) -> None:
    import sqlalchemy as sa
    from alembic.config import Config
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.script import ScriptDirectory
    from sqlalchemy.orm import sessionmaker

    from backend.app.core.config import settings
    from backend.app.services import dashboard_service, dashboard_sql, dashboard_summary

    url = settings.DATABASE_URL
    if "veriflow_p11_test" not in url:
        raise SystemExit("Refusé : base temporaire « veriflow_p11_test » exigée.")
    report = []
    for volume in volumes:
        engine = sa.create_engine(url, connect_args={"options": f"-c search_path=bench_{volume}"})
        with engine.begin() as connection:
            connection.execute(text(f"drop schema if exists bench_{volume} cascade; create schema bench_{volume}"))
            revisions = ScriptDirectory.from_config(Config("alembic.ini")).walk_revisions()
            with Operations.context(MigrationContext.configure(connection)):
                for revision in reversed(list(revisions)):
                    revision.module.upgrade()
        sessions = sessionmaker(engine)
        with sessions() as db:
            seed(db, volume, random.Random(11))
            db.execute(text("analyze"))
            db.commit()
        row = {"documents": volume}
        with sessions() as db:
            filters = dashboard_summary.Filters(date_from=date.today() - timedelta(days=29), date_to=date.today())
            for name, call in (("summary_sql", lambda: dashboard_summary.summary_sql(db, filters)),
                               ("summary_python", lambda: dashboard_summary.summary_python(db, filters)),
                               ("processing_sql", lambda: dashboard_service.processing_sql(db)),
                               ("processing_python", lambda: dashboard_service.processing_python(db))):
                times = []
                for _ in range(3):
                    started = time.perf_counter()
                    call()
                    times.append((time.perf_counter() - started) * 1000)
                    db.rollback()
                    db.expunge_all()
                row[name + "_ms"] = round(sorted(times)[1])
            db.execute(dashboard_sql.SETTINGS)
            plan = db.execute(text("explain (analyze, buffers, format json) " + dashboard_sql.SUMMARY.text), {
                **dashboard_sql.SUMMARY_PARAMETERS, "offset": 0, "supplier": None, "document_type": None,
                "currency": None, "status": None, "source": None, "date_from": None, "date_to": None,
                "previous_from": None, "previous_to": None}).scalar_one()[0]
            row["summary_execution_ms"] = round(plan["Execution Time"])
            nodes = []

            def walk(node):
                nodes.append((node.get("Node Type"), node.get("Relation Name"), node.get("Index Name"),
                              round(node.get("Actual Total Time", 0) * node.get("Actual Loops", 1))))
                for child in node.get("Plans", []):
                    walk(child)

            walk(plan["Plan"])
            row["plan_heaviest"] = sorted({n for n in nodes if n[1]}, key=lambda n: -n[3])[:6]
        with engine.begin() as connection:
            connection.execute(text(f"drop schema bench_{volume} cascade"))
        engine.dispose()
        report.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main([int(value) for value in sys.argv[1:]] or [1000, 10000])
