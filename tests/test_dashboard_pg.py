"""DASH.47 : sur PostgreSQL, les agrégations SQL donnent exactement les résultats de la référence Python.

Exige le PostgreSQL temporaire déclaré (mêmes garde-fous que les autres tests PostgreSQL).
"""

import random
from datetime import date, timedelta

from sqlalchemy import select

from backend.app.models import AnomalyAcceptance, ExtractionResult, Invoice
from backend.app.models.matching_run import MatchingRun
from backend.app.services import dashboard_service, dashboard_summary
from scripts.p7.bench_dashboard import seed
from tests.test_ingestion_jobs import postgres_sessions  # noqa: F401


def comparable(result: dict) -> dict:
    result = {key: value for key, value in result.items() if key != "generated_at"}
    for batch in result.get("batches", []):
        batch["created_at"] = batch["created_at"].timestamp()
        batch["id"] = str(batch["id"])
    for event in result.get("events", []):
        event["at"] = event["at"].timestamp()
    if "events" in result:  # deux événements au même instant peuvent sortir dans un ordre différent
        result["events"].sort(key=lambda item: (-item["at"], item["kind"], item["document_id"]))
    return result


def test_sql_and_python_agree_for_many_filter_combinations(postgres_sessions):  # noqa: F811
    with postgres_sessions() as db:
        seed(db, 600, random.Random(7))
        rng = random.Random(11)
        for _ in range(250):  # plusieurs enregistrements par facture : seul le dernier compte
            matched, discrepancy = rng.randrange(4), rng.randrange(3)
            db.add(MatchingRun(invoice_document_id=rng.randrange(1, 121), purchase_order_document_id=1,
                               delivery_note_document_ids=[2], lines_total=matched + discrepancy + 1,
                               lines_matched=matched, lines_discrepancy=discrepancy, requires_review=True,
                               anomaly_codes=[], status=rng.choice(["consistent", "review_required", "discrepancies",
                                                                    "blocked", "not_matchable"])))
        db.commit()
        # acceptations : en vigueur, caduques (analyse remplacée) et recherche alignée sur la référence
        rows = db.execute(select(Invoice.id, ExtractionResult.id, ExtractionResult.warnings)
                          .join(ExtractionResult, ExtractionResult.document_id == Invoice.document_id)).all()
        for invoice_id, extraction_id, warnings in rows:
            if warnings and rng.random() < 0.5:
                db.add(AnomalyAcceptance(invoice_id=invoice_id, message=rng.choice(warnings), reason="vérifié",
                                         extraction_id=extraction_id if rng.random() < 0.8 else 0))
        db.commit()
    today = date.today()
    recent = {"date_from": today - timedelta(days=20), "date_to": today}
    combinations = [{}, recent, {"supplier": "Société Atlas"}, {"document_type": "delivery_note"}, {"currency": "MAD"},
                    {"status": "approved"}, {"source": "ocr"}, {**recent, "currency": "EUR", "status": "pending"},
                    {"date_from": today - timedelta(days=200), "date_to": today, "offset_minutes": -60},
                    {"date_from": date(2000, 1, 1), "date_to": date(2000, 1, 31)}]
    with postgres_sessions() as db:
        for chosen in combinations:
            filters = dashboard_summary.Filters(**chosen)
            expected = comparable(dashboard_summary.summary_python(db, filters))
            actual = comparable(dashboard_summary.summary_sql(db, filters))
            assert actual == expected, chosen
            expected = comparable(dashboard_service.processing_python(db, **chosen))
            actual = comparable(dashboard_service.processing_sql(db, **chosen))
            expected.pop("events"), actual.pop("events")  # la référence limite les imports aux 200 plus récents
            assert actual == expected, chosen
        everything = dashboard_summary.summary_sql(db, dashboard_summary.Filters())
    kinds = {item["name"]: item["value"] for item in everything["anomalies"]["by_kind"]}
    assert everything["matching"]["invoices"] > 50 and len(everything["matching"]["by_status"]) == 5
    assert everything["documents"] == 600 and all(kinds.get(k, 0) > 0 for k in ("field", "financial", "duplicate", "unanalysed"))
