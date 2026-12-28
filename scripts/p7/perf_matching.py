"""SM.37 : temps du moteur, de l'historique et de la recherche à volume croissant (données synthétiques).

Usage (depuis la racine du dépôt) : python scripts/p7/perf_matching.py
Aucune base réelle : SQLite en mémoire pour l'historique et la recherche.
"""

import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from backend.app.db.database import Base  # noqa: E402
from backend.app.models import Document, MatchingRun  # noqa: E402
from backend.app.services import matching_history, matching_run_service  # noqa: E402
from backend.app.services.matching_service import match_documents  # noqa: E402
from test_matching_b2 import delivery, dn_line, inv_line, invoice, order, po_line  # noqa: E402


def words(rng):
    return " ".join("".join(rng.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(rng.randint(4, 9)))
                    for _ in range(4))


def engine_case(size, with_references, matching=True):
    rng = random.Random(size)
    names = [words(rng) for _ in range(size)]
    reference = lambda i: f"R-{i}" if with_references else None  # noqa: E731
    po = [po_line(i + 1, reference(i), names[i], "10", "2.00") for i in range(size)]
    inv = [inv_line(i + 1, reference(i), names[i] if matching else words(rng), "10", "2.00") for i in range(size)]
    dn = [dn_line(i + 1, reference(i), names[i], "10") for i in range(size)]
    start = time.perf_counter()
    result = match_documents(invoice(inv), order(po), [delivery(dn)])
    return round(time.perf_counter() - start, 3), result["status"]


def database_case(runs):
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[Document.__table__, MatchingRun.__table__])
    with Session(engine) as db:
        db.add(Document(id=1, filename="a.pdf", document_type="purchase_order", supplier="S"))
        db.add_all(Document(id=i + 2, filename=f"{i}.pdf", document_type="invoice", supplier="S") for i in range(runs))
        db.commit()
        db.add_all(MatchingRun(
            invoice_document_id=i + 2, purchase_order_document_id=1, delivery_note_document_ids=[],
            purchase_order_document_ids=[1], status="consistent", lines_total=5, lines_matched=5,
            lines_discrepancy=0, requires_review=False, anomaly_codes=[], supplier="S", invoice_number=f"F-{i}",
            score=100, allocations=[{"purchase_order_document_id": 1, "article_key": "ref:A", "quantity": "1"}],
            result={"anomalies": []}, row_version=1) for i in range(runs))
        db.commit()
        timings = {}
        for name, call in (("historique_commande", lambda: matching_history.consumption(db, [1], 10**9)),
                           ("recherche_page", lambda: matching_run_service.search(db, q="F-1", page=2)),
                           ("anomalies", lambda: matching_run_service.open_anomalies(db))):
            db.expire_all()
            start = time.perf_counter()
            call()
            timings[name] = round(time.perf_counter() - start, 3)
    return timings


if __name__ == "__main__":
    report = {"moteur_secondes": {}, "base_secondes": {}}
    for size in (10, 100, 500):
        report["moteur_secondes"][f"{size} lignes, références"] = engine_case(size, True)
        report["moteur_secondes"][f"{size} lignes, sans référence, désignations identiques"] = engine_case(size, False)
        report["moteur_secondes"][f"{size} lignes, sans référence, aucune correspondance"] = \
            engine_case(size, False, matching=False)
    for runs in (1000, 10000):
        report["base_secondes"][f"{runs} rapprochements"] = database_case(runs)
    print(json.dumps(report, ensure_ascii=False, indent=1))
