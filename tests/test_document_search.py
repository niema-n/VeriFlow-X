"""DOC.03 — liste paginée côté serveur : filtres, tri et pagination ; sous PostgreSQL, parité avec la référence."""

import random
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from backend.app.models import AnomalyAcceptance, Document, ExtractionResult, Invoice
from backend.app.services import document_search_service as search_service
from scripts.p7.bench_dashboard import seed
from tests.test_ingestion_jobs import postgres_sessions  # noqa: F401


def _seed_small(sessions):
    with sessions.begin() as db:
        for index, (supplier, currency, warnings) in enumerate(
                [("Atlas", "MAD", []), ("Borealis", "EUR", ["Champ ambigu ou invalide : supplier."]),
                 ("Atlas", "EUR", [])], start=1):
            document = Document(filename=f"f{index}.pdf", supplier=supplier, document_type="invoice", status="registered")
            db.add(document)
            db.flush()
            db.add(ExtractionResult(document_id=document.id, run_kind="analysis", extraction_method="hybrid",
                                    extracted_text="x", extracted_fields={"verification": {"text_source": "native"}},
                                    warnings=warnings))
            db.add(Invoice(document_id=document.id, invoice_number=f"N-{index}", supplier_name=supplier,
                           currency=currency, total_ttc=index * 10, validation_status="pending",
                           requires_review=bool(warnings)))


def test_api_filters_sorts_and_paginates(client, isolated_app):
    _seed_small(isolated_app["sessions"])
    get = lambda **params: client.get("/api/v1/documents/search", params=params)
    everything = get(size=10).json()
    assert everything["total"] == 3 and everything["summary"] == {"documents": 3, "to_correct": 1, "to_approve": 2,
                                                                 "with_anomaly": 3}
    # ANO.FIN.01 : compteurs du registre, comme le centre (aucune de ces factures ne porte de date obligatoire).
    assert everything["options"]["suppliers"] == ["Atlas", "Borealis"]
    numbers = lambda body: [item["invoice"]["fields"]["invoice_number"] for item in body["items"]]
    assert numbers(get(currency="EUR", sort="total").json()) == ["N-3", "N-2"]
    assert sorted(numbers(get(anomalies="1").json())) == ["N-1", "N-2", "N-3"]  # les trois ont un champ obligatoire absent
    assert numbers(get(q="n-1").json()) == ["N-1"] and get(q="%").json()["total"] == 0
    page = get(sort="oldest", size=2, page=2).json()
    assert page["total"] == 3 and numbers(page) == ["N-3"]
    assert get(page=99, size=2).json()["page"] == 2  # page hors bornes : dernière page
    for bad in ({"size": 500}, {"sort": "x"}, {"currency": "eur"}, {"from": "hier"}):
        assert get(**bad).status_code == 422, bad


def _comparable(result):
    for item in result["items"]:
        item["document"]["created_at"] = item["document"]["created_at"].timestamp()
    return result


def test_sql_and_python_agree(postgres_sessions):  # noqa: F811
    with postgres_sessions() as db:
        seed(db, 400, random.Random(5))
        rng = random.Random(9)  # anomalies acceptées : la liste et les compteurs suivent la référence
        for invoice_id, extraction_id, warnings in db.execute(
                select(Invoice.id, ExtractionResult.id, ExtractionResult.warnings)
                .join(ExtractionResult, ExtractionResult.document_id == Invoice.document_id)).all():
            if warnings and rng.random() < 0.7:
                for message in warnings if rng.random() < 0.5 else [rng.choice(warnings)]:
                    db.add(AnomalyAcceptance(invoice_id=invoice_id, extraction_id=extraction_id, message=message,
                                             reason="vérifié"))
        db.commit()
    today = date.today()
    recent = {"date_from": today - timedelta(days=30), "date_to": today}
    cases = [{}, recent, {"q": "bench-1"}, {"q": "atlas"}, {"type": "invoice"}, {"supplier": "Société Atlas"},
             {"currency": "MAD"}, {"status": "pending", "review": "1"}, {"review": "0"}, {"source": "ocr"},
             {"engine": "tesseract"}, {"anomalies": "1"}, {"anomalies": "0"}, {**recent, "currency": "EUR", "anomalies": "1"}]
    with postgres_sessions() as db:
        for index, filters in enumerate(cases):
            sort = search_service.SORTS[index % len(search_service.SORTS)]
            for page in (1, 3):
                expected = _comparable(search_service.search_python(db, filters, sort, page, 25))
                actual = _comparable(search_service.search_sql(db, filters, sort, page, 25))
                assert actual == expected, (filters, sort, page)
