"""ANO.31 à ANO.33 : détection sur un corpus structuré générique (sain + anomalies injectées) et temps de calcul.

Usage (racine du dépôt) : python scripts/anomalies/validation.py [volumes…]
Le résultat attendu découle de la construction. SQLite en mémoire : aucune base réelle.
"""

import json
import random
import sys
import time
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT)]

from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from backend.app.core import money  # noqa: E402
from backend.app.db.database import Base  # noqa: E402
from backend.app.models import Anomaly, Document, ExtractionResult, Invoice, InvoiceItem  # noqa: E402
from backend.app.services import anomaly_center_service as center  # noqa: E402

CURRENCIES = ("EUR", "MAD", "USD", "JPY", "TND", "KWD", "CHF", "GBP")
INJECTED = ("exact", "probable", "totals", "missing", "future", "currency", "line", "sign")


class Corpus:
    def __init__(self, size, seed):
        self.rng, self.size = random.Random(seed), size
        self.documents, self.invoices, self.extractions, self.items = [], [], [], []
        self.expected: dict[int, str] = {}
        self.healthy: set[int] = set()
        self.counters: dict = {}

    def amounts(self, currency):
        step = money.quantum(currency)
        subtotal = step * self.rng.randint(1000, 10 ** 7)
        vat = money.round_money(subtotal * self.rng.choice((Decimal("0"), Decimal("0.07"), Decimal("0.2"))), currency)
        return subtotal, vat, subtotal + vat

    def add(self, supplier, number, day, currency, subtotal, vat, total):
        identifier = len(self.documents) + 1
        self.documents.append({"id": identifier, "filename": f"{identifier}.pdf", "document_type": "invoice",
                               "supplier": supplier})
        self.invoices.append({"id": identifier, "document_id": identifier, "invoice_number": number,
                              "invoice_date": day, "supplier_name": supplier, "customer_name": "Client",
                              "subtotal_ht": subtotal, "vat_amount": vat, "total_ttc": total, "currency": currency,
                              "validation_status": "pending", "requires_review": False})
        self.extractions.append({"id": identifier, "document_id": identifier, "extraction_method": "native",
                                 "warnings": [], "extracted_fields": {}})
        return identifier

    def healthy_invoice(self):
        rng = self.rng
        supplier = f"Fournisseur {chr(65 + rng.randrange(26))}{chr(65 + rng.randrange(26))}"
        year = rng.choice((2025, 2026))
        self.counters[supplier, year] = self.counters.get((supplier, year), 0) + 1
        sequence = self.counters[supplier, year]
        day = date(year, 1, 1) + timedelta(days=min(330, sequence * 3 + rng.randrange(3)))
        currency = rng.choice(CURRENCIES)
        number = f"F-{sequence:04d}"  # repart à 1 chaque année : numérotation courante
        values = self.amounts(currency)
        if rng.random() < 0.05:  # avoir
            values = tuple(-v for v in values)
        self.healthy.add(self.add(supplier, number, day, currency, *values))

    def inject(self, kind, index):
        rng = self.rng
        supplier, currency = f"Injecté {kind} {index}", rng.choice(CURRENCIES)
        number, day = f"X{index}-{rng.randint(10000, 99999)}", date(2026, 3, 1) + timedelta(days=index % 200)
        subtotal, vat, total = self.amounts(currency)
        step = money.quantum(currency)
        if kind in ("exact", "probable"):
            first = self.add(supplier, number, day, currency, subtotal, vat, total)
            self.add(supplier, number if kind == "exact" else number.replace("-", " "), day, currency, subtotal,
                     vat, total if kind == "exact" else total)
            self.expected[first] = "duplicate_exact" if kind == "exact" else "duplicate_probable"
            return
        if kind == "totals":
            total += step * rng.randint(5, 500)
            rule = "totals_mismatch"
        elif kind == "missing":
            number, rule = None, "fields_incomplete"
        elif kind == "future":
            day, rule = date.today() + timedelta(days=rng.randint(10, 300)), "future_date"
        elif kind == "currency":
            currency, rule = "QQQ", "invalid_currency"
        elif kind == "sign":
            total, rule = -total, "inconsistent_sign"
        else:
            rule = "line_arithmetic"
        identifier = self.add(supplier, number, day, currency, subtotal, vat, total)
        self.expected[identifier] = rule
        if kind == "line":
            self.items.append({"id": identifier, "invoice_id": identifier, "line_number": 1, "quantity": Decimal(3),
                               "unit_price": step * 1000, "line_total": step * 3100, "description": "Article",
                               "confidence": "high", "extraction_version": "essai", "source": {}})

    def build(self):
        for _ in range(self.size):
            self.healthy_invoice()
        for index in range(max(5, self.size // 100)):
            for kind in INJECTED:
                self.inject(kind, index)


def run(size, seed=424242):
    corpus = Corpus(size, seed)
    corpus.build()
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[t for t in Base.metadata.sorted_tables
                                             if t.name not in ("ingestion_jobs",)] if False else None)
    with Session(engine) as db:
        for model, rows in ((Document, corpus.documents), (Invoice, corpus.invoices),
                            (ExtractionResult, corpus.extractions), (InvoiceItem, corpus.items)):
            for row in rows:
                db.add(model(**row))
            db.flush()
        db.commit()
        timings = {}
        for name, call in (("premiere_synchronisation", lambda: center.synchronise(db)),
                           ("synchronisation_sans_changement", lambda: center.synchronise(db)),
                           ("resynchronisation_forcee", lambda: center.synchronise(db, force=True)),
                           ("page_de_liste", lambda: center.search(db, size=20)),
                           ("tableau_de_bord", lambda: center.dashboard_block(db, {}))):
            start = time.perf_counter()
            call()
            timings[name] = round(time.perf_counter() - start, 3)
        found = db.scalars(select(Anomaly)).all()
        flagged: dict[int, set] = {}
        for anomaly in found:
            for document_id in anomaly.related_document_ids or [anomaly.document_id]:
                flagged.setdefault(document_id, set()).add(anomaly.rule)
        false_alerts = sorted({(d, r) for d in corpus.healthy for r in flagged.get(d, ())})
        missed = sorted((d, r) for d, r in corpus.expected.items() if r not in flagged.get(d, set()))
        return {"factures": len(corpus.invoices), "saines": len(corpus.healthy), "injectees": len(corpus.expected),
                "anomalies_enregistrees": len(found), "fausses_alertes_sur_saines": len(false_alerts),
                "detections_manquees": len(missed), "exemples": [*false_alerts[:3], *missed[:3]],
                "secondes": timings}


if __name__ == "__main__":
    volumes = [int(v) for v in sys.argv[1:]] or [500, 2000, 10000]
    print(json.dumps([run(v) for v in volumes], ensure_ascii=False, indent=1))
