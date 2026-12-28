"""Centre des anomalies (ANO.02 à ANO.33). Données synthétiques, SQLite isolé."""

import importlib.util
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select

from backend.app.api.routes import anomalies as anomaly_routes
from backend.app.core import anomaly_rules
from backend.app.models import (
    Anomaly, AnomalyAcceptance, AnomalyEvent, Document, ExtractionResult, IngestionJob, Invoice, InvoiceCorrection,
    InvoiceItem, MatchingRun, User,
)
from backend.app.security import rbac
from backend.app.services import anomaly_center_service as center
from backend.app.schemas.invoice_correction import InvoiceCorrectionRequest
from backend.app.services import anomaly_detection as detection
from backend.app.services.invoice_correction_service import correct_invoice
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.api.routes import dashboard as dashboard_routes
from backend.app.api.routes import documents as document_routes
from backend.app.api.routes import exports as export_routes
from test_matching_b2 import upload
from test_procurement_extraction import DN_FR, PO_FR, document
from backend.app.core.config import settings
from backend.app.db.database import get_db
from backend.app.main import app


@pytest.fixture
def local(isolated_app, monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "local")
    monkeypatch.setattr(settings, "ENABLE_LOCAL_INVOICE_CORRECTIONS", True)
    application = FastAPI()
    for router in (anomaly_routes.router, dashboard_routes.router, document_routes.router, export_routes.router):
        application.include_router(router, prefix="/api/v1")
    application.dependency_overrides[get_db] = app.dependency_overrides[get_db]
    with TestClient(application, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as client:
        yield client


def add_invoice(db, number="F-1001", supplier="Atelier Nord", total="120.00", subtotal="100.00", vat="20.00",
                currency="EUR", day=date(2026, 11, 3), status="pending", warnings=(), fields=None, entered=None,
                items=()):
    document = Document(filename="f.pdf", document_type="invoice", supplier=entered or supplier or "?")
    db.add(document)
    db.flush()
    number_of = lambda v: None if v is None else Decimal(v)  # noqa: E731
    invoice = Invoice(document_id=document.id, invoice_number=number, invoice_date=day, supplier_name=supplier,
                      customer_name="Client", subtotal_ht=number_of(subtotal), vat_amount=number_of(vat),
                      total_ttc=number_of(total), currency=currency, validation_status=status,
                      requires_review=bool(warnings))
    db.add(invoice)
    db.flush()
    db.add(ExtractionResult(document_id=document.id, extraction_method="native", warnings=list(warnings),
                            extracted_fields=fields or {}))
    for position, (quantity, price, line_total) in enumerate(items, 1):
        db.add(InvoiceItem(invoice_id=invoice.id, line_number=position, quantity=Decimal(quantity),
                           unit_price=Decimal(price), line_total=Decimal(line_total), description="Article",
                           confidence="high", extraction_version="essai", source={}))
    db.flush()
    return document.id, invoice.id


@pytest.fixture
def db(isolated_app):
    with isolated_app["sessions"]() as session:
        yield session


def register(db):
    db.commit()
    center.synchronise(db)
    return db.scalars(select(Anomaly).order_by(Anomaly.id).execution_options(populate_existing=True)).all()


def rules_of(anomalies, document_id=None, status=("open", "in_progress")):
    return sorted(a.rule for a in anomalies
                  if a.status in status and (document_id is None or a.document_id == document_id))


# --- ANO.32 : dossiers sains, aucune alerte -----------------------------------------------------------------------

def test_healthy_dossiers_raise_nothing(db):
    add_invoice(db, items=[("10", "4.00", "40.00"), ("6", "10.00", "60.00")])
    add_invoice(db, number="F-1002")                                    # même montant, autre numéro, même date
    add_invoice(db, number="F-1001", supplier="Comptoir Sud")           # même numéro, autre fournisseur
    add_invoice(db, number="ABN-11", day=date(2026, 10, 1))             # abonnement : même montant, autres dates
    add_invoice(db, number="ABN-12", day=date(2026, 11, 1))
    add_invoice(db, number="F-1003")                                    # numéros qui se suivent
    add_invoice(db, number="Z-1", supplier="Dupont AB", total="6.00", subtotal="5.00", vat="1.00")
    add_invoice(db, number="Z-1", supplier="Dupont AS", total="6.00", subtotal="5.00", vat="1.00")  # autre société
    add_invoice(db, number="12-3", total="6.00", subtotal="5.00", vat="1.00")
    add_invoice(db, number="1-23", total="6.00", subtotal="5.00", vat="1.00", day=date(2026, 9, 1))
    add_invoice(db, number="0007", total="12.00", subtotal="10.00", vat="2.00", day=date(2025, 1, 5))
    add_invoice(db, number="0007", total="18.00", subtotal="15.00", vat="3.00", day=date(2026, 1, 5))  # nouvel exercice
    add_invoice(db, number="L-3", total="12.00", subtotal="10.00", vat="2.00",
                items=[("1", "3.33", "3.33"), ("1", "3.33", "3.33"), ("1", "3.33", "3.33")])   # arrondi de 0,01
    add_invoice(db, number="AV-7", total="-120.00", subtotal="-100.00", vat="-20.00")       # avoir
    add_invoice(db, number="J-1", currency="JPY", total="1200", subtotal="1000", vat="200")
    add_invoice(db, number="T-1", currency="TND", total="119.000", subtotal="100.000", vat="19.000")
    add_invoice(db, number="E-1", supplier="ATELIER NORD SARL", entered="Atelier Nord", total="6.00",
                subtotal="5.00", vat="1.00")
    assert [(a.rule, a.document_id, a.message) for a in register(db)] == []


# --- ANO.05 / ANO.06 ---------------------------------------------------------------------------------------------

def test_totals_mismatch_states_expected_observed_and_severity(db):
    big, _ = add_invoice(db, number="M-1", total="150.00")
    small, _ = add_invoice(db, number="M-2", total="120.50")
    found = register(db)
    by_document = {a.document_id: a for a in found}
    assert by_document[big].severity == "critical" and by_document[small].severity == "high"
    assert by_document[big].qualification == "confirmed" and by_document[big].origin == "finance"
    assert (by_document[big].details["expected"], by_document[big].details["observed"],
            by_document[big].details["difference"]) == ("120.00", "150.00", "30.00")


@pytest.mark.parametrize("values,rule", [
    ({"currency": "ZZZ"}, "invalid_currency"),
    ({"vat": "500.00", "total": "600.00"}, "vat_exceeds_subtotal"),
    ({"total": "-120.00"}, "inconsistent_sign"),
    ({"day": date.today() + timedelta(days=30)}, "future_date"),
    ({"items": [("10", "4.00", "45.00"), ("6", "10.00", "60.00")], "subtotal": "105.00", "vat": "15.00"},
     "line_arithmetic"),
    ({"items": [("10", "4.00", "40.00")]}, "lines_subtotal_gap"),
])
def test_each_financial_or_field_rule(db, values, rule):
    document_id, _ = add_invoice(db, **values)
    assert rule in rules_of(register(db), document_id)


def test_missing_and_ambiguous_fields_are_one_anomaly_per_invoice_in_french(db):
    document_id, _ = add_invoice(db, number=None, total=None, warnings=[
        "Champs non détectés ou non fiables : invoice_number, total_ttc.",
        "Champ ambigu ou invalide : total_ttc."])
    found = register(db)
    (fields,) = [a for a in found if a.category == "field"]
    assert fields.details["field"] == "numéro de facture, total TTC" and fields.severity == "high"
    assert fields.qualification == "insufficient" and "(non lu)" in fields.message
    text = " ".join(f"{a.title} {a.message}" for a in found)
    assert "invoice_number" not in text and "total_ttc" not in text


def test_accepted_anomaly_stays_accepted(db):
    message = "Incohérence : HT + TVA différent du TTC."
    document_id, invoice_id = add_invoice(db, total="150.00", warnings=[message])
    assert rules_of(register(db), document_id) == ["totals_mismatch"]
    extraction = db.scalar(select(ExtractionResult.id).where(ExtractionResult.document_id == document_id))
    db.add(AnomalyAcceptance(invoice_id=invoice_id, extraction_id=extraction, message=message,
                             reason="Écart expliqué", accepted_by="valideur"))
    found = register(db)
    assert rules_of(found, document_id) == [] and found[0].status == "resolved" and found[0].resolution == "auto"


# --- ANO.03 / ANO.04 : doublons -----------------------------------------------------------------------------------

def duplicates(anomalies):
    return [a for a in anomalies if a.category == "duplicate" and a.status in ("open", "in_progress")]


def test_three_copies_are_one_group(db):
    ids = [add_invoice(db, number="D-500")[0] for _ in range(3)]
    (group,) = duplicates(register(db))
    assert group.related_document_ids == ids and group.rule == "duplicate_exact"
    assert group.qualification == "confirmed" and group.severity == "critical"


@pytest.mark.parametrize("first,second,rule", [
    ({"number": "FA-00042"}, {"number": "FA 42"}, "duplicate_probable"),
    ({"number": "R-9"}, {"number": "R-9", "total": "240.00", "subtotal": "200.00", "vat": "40.00"},
     "duplicate_probable"),
    ({"number": "INV-12O45"}, {"number": "INV-12045"}, "duplicate_possible"),
    ({"number": "K-1"}, {"number": None}, "duplicate_possible"),
    ({"number": "M-77"}, {"number": "M-77", "day": date(2026, 12, 3)}, "duplicate_probable"),
])
def test_probable_and_possible_duplicates(db, first, second, rule):
    add_invoice(db, **first)
    add_invoice(db, **second)
    (group,) = duplicates(register(db))
    assert group.rule == rule and group.qualification == "suspicion"


def test_rejected_and_unconfirmed_suppliers_are_not_grouped(db):
    add_invoice(db, number="X-1")
    add_invoice(db, number="X-1", status="rejected")
    add_invoice(db, number="Y-1", supplier=center.UNCONFIRMED_SUPPLIER, total="6.00", subtotal="5.00", vat="1.00")
    add_invoice(db, number="Y-1", supplier=center.UNCONFIRMED_SUPPLIER, total="6.00", subtotal="5.00", vat="1.00")
    assert duplicates(register(db)) == []


def test_identical_files_are_reported_once(db):
    documents = [Document(filename=f"{i}.pdf", document_type="purchase_order", supplier="S") for i in range(2)]
    db.add_all(documents)
    db.flush()
    from datetime import datetime, timezone
    moment = datetime.now(timezone.utc)
    for index, document in enumerate(documents):
        db.add(IngestionJob(idempotency_key=f"k{index}", source="essai", document_type="purchase_order",
                            document_id=document.id, content_sha256="a" * 64, status="succeeded", attempts=1,
                            max_attempts=3, created_at=moment, updated_at=moment))
    (group,) = duplicates(register(db))
    assert group.related_document_ids == [d.id for d in documents] and group.origin == "documents"


# --- ANO.07 : Smart Matching --------------------------------------------------------------------------------------

def matching_run(db, invoice_document, codes, decision=None):
    order = Document(filename="bc.pdf", document_type="purchase_order", supplier="Atelier Nord")
    db.add(order)
    db.flush()
    line = {"invoice_line": {"line_number": 1, "source": {"page": 2}}, "quantities": {
        "invoiced": "12", "ordered": "10", "delivered": "10"}, "checks": {
        "unit_price": {"status": "discrepancy", "invoice_net_unit_price": "4.5000",
                       "order_net_unit_price": "4.0000", "difference": "0.5000"}}}
    result = {"lines": [line], "anomalies": [{"code": code, "kind": "discrepancy", "message": f"Constat {code}.",
                                              "invoice_line": 1} for code in codes]}
    run = MatchingRun(invoice_document_id=invoice_document, purchase_order_document_id=order.id,
                      delivery_note_document_ids=[], purchase_order_document_ids=[order.id],
                      status="discrepancies", lines_total=1, lines_matched=0, lines_discrepancy=1,
                      requires_review=True, anomaly_codes=codes, result=result, allocations=[], row_version=1,
                      decision=decision)
    db.add(run)
    db.flush()
    return run


def test_matching_findings_are_merged_per_line_and_follow_the_decision(db):
    document_id, _ = add_invoice(db)
    run = matching_run(db, document_id, ["unit_price_discrepancy", "amount_discrepancy",
                                         "invoiced_vs_delivered_discrepancy", "invoiced_vs_ordered_discrepancy"])
    found = register(db)
    assert rules_of(found, document_id) == ["matching_price", "matching_quantity"]
    price = next(a for a in found if a.rule == "matching_price")
    assert (price.details["expected"], price.details["observed"], price.details["difference"]) == \
        ("4.0000", "4.5000", "0.5000")
    assert price.run_id == run.id and "page 2" in price.details["evidence"]
    run.decision, run.row_version = "approved", 2
    assert rules_of(register(db), document_id) == []


def test_matching_duplicate_is_not_reported_twice(db):
    document_id, _ = add_invoice(db, number="S-1")
    add_invoice(db, number="S-1")
    matching_run(db, document_id, ["duplicate_invoice"])
    assert rules_of(register(db)) == ["duplicate_exact"]


# --- ANO.10 à ANO.17 : cycle de vie --------------------------------------------------------------------------------

def one_anomaly(db, **values):
    add_invoice(db, **{"total": "150.00", **values})
    (anomaly,) = register(db)
    return anomaly


def test_synchronisation_is_idempotent(db):
    one_anomaly(db)
    for _ in range(3):
        center.synchronise(db, force=True)
    assert db.query(Anomaly).count() == 1 and db.query(AnomalyEvent).count() == 1


def test_correction_resolves_and_a_new_error_reopens(db):
    anomaly = one_anomaly(db)
    invoice = db.scalar(select(Invoice))
    def correct(old, new):
        invoice.total_ttc = Decimal(new)
        db.add(InvoiceCorrection(invoice_id=invoice.id, field_name="total_ttc", old_value=old, new_value=new,
                                 reason="relu sur l'original"))
        return register(db)[0]
    fixed = correct("150.00", "120.00")
    assert (fixed.status, fixed.resolution) == ("resolved", "auto") and fixed.closed_at
    again = correct("120.00", "130.00")
    assert again.id == anomaly.id and again.status == "open"
    assert [e.action for e in db.scalars(select(AnomalyEvent).order_by(AnomalyEvent.id))] == \
        ["detected", "auto_resolved", "reopened"]


def test_real_correction_service_resolves_the_anomaly(db):
    """ANO.15 / ANO.16 : la correction humaine du module Documents suffit ; son historique est conservé."""
    anomaly = one_anomaly(db)
    invoice_id = db.scalar(select(Invoice.id))
    db.rollback()
    correct_invoice(db, invoice_id, InvoiceCorrectionRequest(field_name="total_ttc", new_value="120.00",
                                                             reason="Relu sur l'original"))
    db.rollback()
    center.synchronise(db)
    found = db.get(Anomaly, anomaly.id, populate_existing=True)
    assert (found.status, found.resolution) == ("resolved", "auto")
    assert db.query(InvoiceCorrection).count() == 1


def test_manual_decision_survives_resynchronisation_until_values_change(db):
    anomaly = one_anomaly(db)
    with pytest.raises(center.Refused) as short:
        center.act(db, anomaly.id, "reject", actor="v", reason="court")
    assert short.value.status == 422
    center.act(db, anomaly.id, "reject", actor="v", reason="Autre taxe prévue au contrat")
    center.synchronise(db, force=True)
    assert db.get(Anomaly, anomaly.id, populate_existing=True).status == "rejected"
    db.scalar(select(Invoice)).total_ttc = Decimal("175.00")
    db.commit()
    center.synchronise(db, force=True)
    assert db.get(Anomaly, anomaly.id, populate_existing=True).status == "open"
    assert any(e.actor == "v" and e.action == "rejected" for e in db.scalars(select(AnomalyEvent)))


def test_identical_error_coming_back_after_a_manual_closing_is_reported_again(db):
    anomaly = one_anomaly(db)
    center.act(db, anomaly.id, "resolve", actor="v", reason="Correction demandée au fournisseur")
    invoice = db.scalar(select(Invoice))
    def set_total(old, new):
        invoice.total_ttc = Decimal(new)
        db.add(InvoiceCorrection(invoice_id=invoice.id, field_name="total_ttc", old_value=old, new_value=new,
                                 reason="relu"))
        return register(db)[0]
    assert set_total("150.00", "120.00").status == "resolved"
    assert set_total("120.00", "150.00").status == "open"


def test_lifecycle_assignment_version_and_permissions(db):
    anomaly = one_anomaly(db)
    db.add_all([User(username="op", role="operator", password_hash="x", is_active=True),
                User(username="audit", role="auditor", password_hash="x", is_active=True),
                User(username="parti", role="validator", password_hash="x", is_active=False)])
    db.commit()
    assert center.assignees(db) == ["op"]
    for who in ("audit", "parti", "inconnu"):
        with pytest.raises(center.Refused):
            center.act(db, anomaly.id, "assign", actor="v", assignee=who)
    assigned = center.act(db, anomaly.id, "assign", actor="v", assignee="op", expected_version=1)
    with pytest.raises(center.Refused) as stale:
        center.act(db, anomaly.id, "start", actor="op", expected_version=1)
    assert stale.value.status == 409 and assigned["assignee"] == "op"
    assert center.act(db, anomaly.id, "start", actor="op")["status"] == "in_progress"
    with pytest.raises(center.Refused) as forbidden:
        center.act(db, anomaly.id, "resolve", actor="op", reason="Vérifié avec le fournisseur",
                   may_decide_sensitive=False)
    assert forbidden.value.status == 403
    closed = center.act(db, anomaly.id, "resolve", actor="v", reason="Avoir reçu du fournisseur")
    assert closed["status"] == "resolved" and closed["resolution"] == "manual"
    with pytest.raises(center.Refused):
        center.act(db, anomaly.id, "start", actor="op")
    assert center.act(db, anomaly.id, "reopen", actor="v", reason="Avoir finalement non reçu")["status"] == "open"
    assert [e["action"] for e in center.detail(db, anomaly.id)["events"]] == \
        ["detected", "assigned", "started", "resolved", "reopened"]
    assert db.scalar(select(Invoice)).total_ttc == Decimal("150.00")  # aucune valeur modifiée


def test_bulk_reports_refusals_and_never_closes_critical_in_bulk(db):
    add_invoice(db, number="B-1", total="200.00")   # critique
    add_invoice(db, number="B-2", day=date.today() + timedelta(days=30), total="6.00", subtotal="5.00", vat="1.00")
    ids = [a.id for a in register(db)]
    outcome = center.act_many(db, [*ids, 999999], "resolve", actor="v", reason="Contrôle groupé effectué")
    assert (outcome["done"], outcome["refused"]) == (1, 2)
    assert "une par une" in next(r["message"] for r in outcome["results"] if not r["ok"])


def test_invalid_rules_are_refused():
    import json
    document = json.loads(anomaly_rules.DEFAULT_FILE.read_text(encoding="utf-8"))
    for change in ({"severities": {}}, {"required_fields": {"inconnu": "high"}}, {"critical_amount_gap_ratio": "3"}):
        with pytest.raises(anomaly_rules.InvalidAnomalyRules):
            anomaly_rules.parse({**document, **change})


# --- API, tableau de bord, proxy ----------------------------------------------------------------------------------

def test_api_filters_sort_pagination_and_dashboard_agree(local, db):
    add_invoice(db, number="A-1", total="200.00")
    add_invoice(db, number="A-2", day=date.today() + timedelta(days=30), total="6.00", subtotal="5.00", vat="1.00")
    add_invoice(db, number="A-3", supplier="Comptoir Sud")
    add_invoice(db, number="A-3", supplier="Comptoir Sud")
    db.commit()
    base = "/api/v1/anomalies"
    first_response = local.get(base)
    assert first_response.status_code == 200, first_response.text
    everything = first_response.json()
    assert everything["total"] == 3 and everything["stats"]["open"] == 3
    assert everything["stats"]["critical"] == 2 and everything["stats"]["duplicate_groups"] == 1
    assert [i["severity"] for i in everything["items"]] == ["critical", "critical", "medium"]
    page = local.get(base, params={"size": 1, "page": 2, "sort": "document"}).json()
    assert page["total"] == 3 and len(page["items"]) == 1
    assert local.get(base, params={"kind": "duplicate"}).json()["total"] == 1
    assert local.get(base, params={"severity": "urgent", "origin": "finance"}).json()["total"] == 2
    assert local.get(base, params={"q": "comptoir"}).json()["total"] == 1
    assert local.get(base, params={"supplier": "Atelier Nord"}).json()["total"] == 2
    assert local.get(base, params={"from": "2000-01-01", "to": "2000-01-02"}).json()["total"] == 0
    assert local.get(base, params={"state": "resolved"}).json()["total"] == 0
    assert local.get(base, params={"sort": "drop"}).status_code == 422
    dashboard = local.get("/api/v1/dashboard/summary").json()["anomalies"]
    assert dashboard["total"] == everything["total"] and dashboard["duplicates"] == 1
    assert dashboard["high"] == local.get(base, params={"severity": "urgent"}).json()["total"]
    first = everything["items"][0]
    detail = local.get(f"{base}/{first['id']}").json()
    assert detail["events"][0]["action"] == "detected" and detail["details"]
    done = local.post(f"{base}/{first['id']}/action",
                      json={"action": "start", "expected_version": detail["version"]})
    assert done.status_code == 200 and done.json()["status"] == "in_progress"
    assert local.get(base, params={"state": "in_progress"}).json()["total"] == 1
    assert local.get(f"{base}/999999").status_code == 404


def test_permissions_of_anomaly_routes():
    expected = {("GET", "/anomalies"): ["admin", "operator", "validator", "auditor"],
                ("GET", "/anomalies/7"): ["admin", "operator", "validator", "auditor"],
                ("GET", "/anomalies/assignees"): ["operator", "validator"],
                ("POST", "/anomalies/7/action"): ["operator", "validator"],
                ("POST", "/anomalies/bulk"): ["operator", "validator"]}
    for (method, path), roles in expected.items():
        permission = rbac.classify(method, path)[1]
        assert [r for r in rbac.ROLES if rbac.allowed(r, permission)] == roles, path


def test_every_anomaly_route_is_relayed_by_the_interface_proxy():
    path = Path(__file__).resolve().parents[1] / "frontend" / "serveur_local.py"
    spec = importlib.util.spec_from_file_location("serveur_local_anomalies", path)
    proxy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(proxy)
    declared = [(m, r.path) for r in anomaly_routes.router.routes for m in r.methods]
    assert len(declared) == 5
    for method, template in declared:
        url = "/api/v1" + template.replace("{anomaly_id}", "12")
        assert any(rule.match(url) for rule in proxy.ROUTES.get(method, [])), (method, url)


# --- ANO.FIN.04 : doublons de commandes et de livraisons ------------------------------------------------------------

ORDER_ROWS = [["A-100", "Vis inox M6 x 20", "250", "0,12", "30,00"]]


def order_pdf(number="BC-2026-0142", rows=ORDER_ROWS):
    return document([f"BON DE COMMANDE N° {number}", "Fournisseur : Atelier Nord"], PO_FR, rows,
                    totals=[("Total HT", "30,00 EUR")])


def note_pdf(number, quantity="100", footer="Nombre de colis : 1"):
    return document([f"BON DE LIVRAISON N° {number}", "Votre commande : BC-2026-0142", "Fournisseur : Atelier Nord"],
                    DN_FR, [["A-100", "Vis inox M6 x 20", "250", quantity, "150"]], footer=[footer])


def documents_register(local, db, *files):
    ids = [upload(local, content, kind) for content, kind in files]
    center.synchronise(db)
    return ids, db.scalars(select(Anomaly).execution_options(populate_existing=True)).all()


def test_partial_and_successive_deliveries_are_not_duplicates(local, db):
    _, found = documents_register(local, db, (order_pdf(), "purchase_order"), (note_pdf("BL-1"), "delivery_note"),
                                  (note_pdf("BL-2"), "delivery_note"),                  # mêmes quantités, autre numéro
                                  (note_pdf("BL-3", "50"), "delivery_note"), (order_pdf("BC-2026-0200"), "purchase_order"))
    assert [a.rule for a in found if a.category == "duplicate"] == []


def test_same_reference_orders_and_notes_are_grouped(local, db):
    ids, found = documents_register(
        local, db, (order_pdf(), "purchase_order"), (order_pdf("BC-2026-142"), "purchase_order"),
        (note_pdf("BL-7"), "delivery_note"), (note_pdf("BL-7", footer="Copie du transporteur"), "delivery_note"),
        (note_pdf("BL-8"), "delivery_note"), (note_pdf("BL-8", "40"), "delivery_note"))
    by_rule = {a.rule: a for a in found if a.category == "duplicate"}
    assert sorted(by_rule) == ["duplicate_delivery_exact", "duplicate_order_exact", "duplicate_reference_conflict"], \
        [(a.rule, a.related_document_ids, a.message) for a in found]
    assert by_rule["duplicate_order_exact"].related_document_ids == ids[:2]
    assert by_rule["duplicate_delivery_exact"].qualification == "confirmed"
    assert by_rule["duplicate_reference_conflict"].qualification == "suspicion"
    assert by_rule["duplicate_reference_conflict"].related_document_ids == ids[4:]


# --- ANO.FIN.01 à 05 : une seule vérité, de la détection à l'export --------------------------------------------------

def test_full_cycle_is_identical_in_center_document_dashboard_and_export(local, db):
    document_id, invoice_id = add_invoice(db, total="150.00",
                                          warnings=["Incohérence : HT + TVA différent du TTC."])
    db.add(User(username="op", role="operator", password_hash="x", is_active=True))
    db.commit()

    def state():
        register = local.get("/api/v1/anomalies", params={"state": "all", "q": f"#{document_id}"}).json()["items"]
        listed = local.get("/api/v1/documents/search", params={"size": 5}).json()
        export = local.get("/api/v1/exports/invoices.json").json()["invoices"][0]
        dashboard = local.get("/api/v1/dashboard/summary").json()["anomalies"]["total"]
        return register, listed, export, dashboard

    register, listed, export, dashboard = state()
    assert [a["status"] for a in register] == ["open"] and dashboard == 1
    assert listed["items"][0]["open_anomaly_count"] == 1 == listed["summary"]["with_anomaly"]
    assert [a["status"] for a in export["register"]] == ["open"] and export["open_anomalies"]
    target = register[0]
    center.act(db, target["id"], "assign", actor="v", assignee="op")
    center.act(db, target["id"], "resolve", actor="v", reason="Autre taxe prévue au contrat")
    register, listed, export, dashboard = state()
    assert register[0]["status"] == "resolved" and dashboard == 0
    assert (register[0]["assignee"], register[0]["decision"]["actor"], register[0]["decision"]["reason"]) == \
        ("op", "v", "Autre taxe prévue au contrat")
    assert listed["items"][0]["open_anomaly_count"] == 0 == listed["summary"]["with_anomaly"]
    assert local.get("/api/v1/documents/search", params={"anomalies": "1"}).json()["total"] == 0
    assert export["register"][0]["decision"]["reason"] == "Autre taxe prévue au contrat"
    assert export["open_anomalies"] == [] and export["resolved_anomalies"]
    text = local.get("/api/v1/exports/invoices.csv").text
    header, row = text.lstrip("\ufeff").splitlines()[:2]
    assert header.endswith("register_open,register_closed") and "v : Autre taxe prévue au contrat" in row
    # Les contrôles d'approbation restent appliqués : une anomalie fermée ne modifie aucune valeur.
    assert db.scalar(select(Invoice.total_ttc)) == Decimal("150.00")


def test_export_permission_is_unchanged():
    permission = rbac.classify("GET", "/exports/invoices.json")[1]
    assert [r for r in rbac.ROLES if rbac.allowed(r, permission)] == ["admin", "validator", "auditor"]
