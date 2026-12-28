"""Finalisation de Smart Matching (SM.02 à SM.33). Données synthétiques, SQLite isolé, aucune valeur de document réel."""

import importlib.util
from decimal import Decimal
from pathlib import Path

import pytest

from backend.app.api.routes import matching as matching_routes
from backend.app.core import matching_rules, money
from backend.app.models import AuditEvent
from backend.app.models.matching_run import MatchingRun
from backend.app.security import rbac
from backend.app.services import matching_history, matching_run_service
from backend.app.services.matching_service import match_documents, similarity, supplier_key
from test_matching_b2 import (  # noqa: F401  (local_app, local : fixtures)
    GOOD_DN, GOOD_INVOICE, delivery, dn_line, dn_pdf, inv_line, invoice, invoice_pdf, local, local_app, order,
    po_line, po_pdf, upload, PO_FR, document, run_files,
)


A = ("K-77", "Cartouche filtrante 10 microns")
B = ("M-12", "Joint torique nitrile")


def run(inv_lines, po_lines, dn_lines=None, *, history=None, require_delivery=False, inv=None, po=None):
    source = {**invoice(inv_lines), **(inv or {})}
    notes = [] if dn_lines is None else [delivery(dn_lines)]
    return match_documents(source, {**order(po_lines), **(po or {})}, notes, history=history,
                           require_delivery=require_delivery)


def codes(result):
    return {a["code"] for a in result["anomalies"]}


def simple(**kwargs):
    return run([inv_line(1, *A, "10", "4.00")], [po_line(1, *A, "10", "4.00")], [dn_line(1, *A, "10")], **kwargs)


# --- SM.03 : deux documents -------------------------------------------------------------------------------------

def test_two_way_compares_order_only_and_says_so():
    result = run([inv_line(1, *A, "10", "4.00")], [po_line(1, *A, "10", "4.00")])
    assert (result["mode"], result["status"], result["missing_documents"]) == ("two_way", "consistent", [])
    assert "invoiced_vs_delivered" not in result["lines"][0]["checks"]


def test_automatic_two_way_reports_the_missing_delivery_note():
    result = run([inv_line(1, *A, "10", "4.00")], [po_line(1, *A, "10", "4.00")], require_delivery=True)
    assert result["status"] == "review_required" and result["missing_documents"] == ["delivery_note"]
    assert "missing_delivery_note" in codes(result)


# --- SM.05 / SM.19 : plusieurs factures et plusieurs commandes --------------------------------------------------

def test_quantities_already_invoiced_are_deducted_from_the_order():
    first = run([inv_line(1, *A, "6", "4.00")], [po_line(1, *A, "10", "4.00")], [dn_line(1, *A, "10")])
    assert first["allocations"] == [{"purchase_order_document_id": 2, "article_key": "ref:K-77", "quantity": "6"}]
    second = run([inv_line(1, *A, "6", "4.00")], [po_line(1, *A, "10", "4.00")], [dn_line(1, *A, "10")],
                 history={(2, "ref:K-77"): Decimal("6")})
    line = second["lines"][0]
    assert line["status"] == "discrepancy" and line["quantities"]["previously_invoiced"] == "6"
    assert "double facturation" in line["checks"]["invoiced_vs_ordered"]["reason"]
    remainder = run([inv_line(1, *A, "4", "4.00")], [po_line(1, *A, "10", "4.00")], [dn_line(1, *A, "10")],
                    history={(2, "ref:K-77"): Decimal("6")})
    assert remainder["status"] == "consistent"


def test_one_invoice_over_two_orders():
    orders = [{**order([po_line(1, *A, "10", "4.00")], number="BC-1"), "document_id": 2},
              {**order([po_line(1, *B, "5", "2.00")], number="BC-2"), "document_id": 5}]
    notes = [delivery([dn_line(1, *A, "10")], ref="BC-1", number="BL-A"),
             delivery([dn_line(1, *B, "5")], ref="BC-2", number="BL-B", document_id=6)]
    result = match_documents(invoice([inv_line(1, *A, "10", "4.00"), inv_line(2, *B, "5", "2.00")],
                                     refs=["BC-1", "BC-2"]), orders, notes)
    assert result["status"] == "consistent", result["anomalies"]
    assert {a["purchase_order_document_id"] for a in result["allocations"]} == {2, 5}


def test_second_order_not_cited_on_the_invoice_is_never_confirmed():
    orders = [order([po_line(1, *A, "10", "4.00")]),
              {**order([po_line(1, *B, "5", "2.00")], number="BC-9"), "document_id": 5}]
    result = match_documents(invoice([inv_line(1, *A, "10", "4.00")]), orders, [])
    assert result["summary"]["document_link"]["quality"] == "unverified" and result["status"] != "consistent"


# --- SM.07 / SM.08 : ressemblance, score, abstention ------------------------------------------------------------

def test_similar_description_is_only_suggested():
    result = run([inv_line(1, None, "Cartouche filtrante 10 microns inox", "10", "4.00")],
                 [po_line(1, None, "Cartouches filtrantes 10 microns inox", "10", "4.00")],
                 [dn_line(1, None, "Cartouches filtrantes 10 microns inox", "10")])
    line = result["lines"][0]
    assert line["match_method"] == "description_similarity" and line["status"] == "suggested"
    assert 0 < line["score"] < 70 and result["status"] == "review_required"


def test_different_dimension_is_never_similar():
    assert similarity("vis inox m6 x 20", "vis inox m6 x 30") == 0
    result = run([inv_line(1, None, "Cartouche filtrante 20 microns", "10", "4.00")],
                 [po_line(1, None, "Cartouche filtrante 10 microns", "10", "4.00")])
    assert result["lines"][0]["status"] == "unmatched"


def test_two_close_descriptions_are_ambiguous():
    result = run([inv_line(1, None, "Gants de protection taille L", "1", "3.00")],
                 [po_line(1, None, "Gant de protection taille L", "1", "3.00"),
                  po_line(2, None, "Gants de protections taille L", "1", "3.00")])
    assert result["lines"][0]["status"] == "ambiguous" and result["lines"][0]["score"] == 0


def test_score_is_full_only_when_everything_is_proven():
    assert simple()["score"] == 100
    weaker = run([inv_line(1, *A, "10", "4.00")], [po_line(1, *A, "10", "4.00")], [dn_line(1, *A, "10")],
                 inv={"order_reference": {"status": "absent", "value": None, "candidates": [], "sources": []}})
    assert weaker["score"] < 100 and weaker["lines"][0]["score_factors"]


# --- SM.10 à SM.15 : quantités, frais, tolérances ---------------------------------------------------------------

def test_freight_line_is_an_additional_charge_to_justify():
    result = run([inv_line(1, *A, "10", "4.00"), inv_line(2, None, "Frais de transport", "1", "15.00")],
                 [po_line(1, *A, "10", "4.00")], [dn_line(1, *A, "10")])
    assert result["lines"][1]["match_method"] == "charge" and result["lines"][1]["status"] == "review"
    assert "additional_charge" in codes(result) and "invoiced_not_ordered" not in codes(result)
    assert result["status"] == "review_required"


def test_global_discount_line_is_recognised():
    result = run([inv_line(1, *A, "10", "4.00"), inv_line(2, None, "Remise commerciale", "1", "-2.00")],
                 [po_line(1, *A, "10", "4.00")], [dn_line(1, *A, "10")])
    assert result["lines"][1]["match_method"] == "charge" and result["status"] == "review_required"


def test_configured_quantity_tolerance(tmp_path, monkeypatch):
    rules = {**{k: str(v) for k, v in matching_rules.load().items() if k in matching_rules.RATIOS},
             **{k: list(matching_rules.load()[k]) for k in matching_rules.WORD_LISTS}, "version": "essai",
             "quantity_tolerance": "0.05", "over_delivery_tolerance": "0.05"}
    path = tmp_path / "regles.json"
    path.write_text(__import__("json").dumps(rules), encoding="utf-8")
    args = ([inv_line(1, *A, "104", "4.00")], [po_line(1, *A, "100", "4.00")], [dn_line(1, *A, "104")])
    assert run(*args)["status"] == "discrepancies"
    monkeypatch.setenv("MATCHING_RULES_FILE", str(path))
    matching_rules.load.cache_clear()
    try:
        assert run(*args)["status"] == "consistent" and run(*args)["rules_version"] == "essai"
    finally:
        matching_rules.load.cache_clear()


@pytest.mark.parametrize("change", [{"quantity_tolerance": "2"}, {"similarity_suggest": "0.1"},
                                    {"charge_words": "port"}, {"inconnu": 1}])
def test_invalid_rules_are_refused(change):
    document = {**{name: "0.9" for name in matching_rules.RATIOS}, "version": "x",
                **{name: ["mot"] for name in matching_rules.WORD_LISTS}, **change}
    with pytest.raises(matching_rules.InvalidMatchingRules):
        matching_rules.parse(document)


def test_amounts_at_order_price_are_summed():
    result = run([inv_line(1, *A, "10", "4.50")], [po_line(1, *A, "10", "4.00")], [dn_line(1, *A, "10")])
    assert result["summary"]["amounts"] == {"currency": "EUR", "lines_amount": "45.00",
                                            "amount_at_order_price": "40.00", "difference": "5.00"}


# --- SM.16 : avoirs, retours, annulations -----------------------------------------------------------------------

def credit(quantity, history):
    line = inv_line(1, *A, f"-{quantity}", "4.00", total=f"-{Decimal(quantity) * 4}.00", conf="medium",
                    issues=["out_of_range"])
    return run([line], [po_line(1, *A, "10", "4.00")], history=history, inv={"kind": "credit_note"})


def test_credit_note_is_checked_against_what_was_invoiced():
    history = {(2, "ref:K-77"): Decimal("10")}
    ok = credit("3", history)
    assert ok["kind"] == "credit_note" and ok["status"] == "consistent", ok["anomalies"]
    assert ok["allocations"][0]["quantity"] == "-3"
    assert credit("12", history)["status"] == "discrepancies"
    assert credit("3", {})["status"] == "review_required"


def test_return_note_reduces_the_delivered_quantity():
    notes = [delivery([dn_line(1, *A, "10")]),
             {**delivery([dn_line(1, *A, "2")], number="BR-1", document_id=4), "kind": "return"}]
    result = match_documents(invoice([inv_line(1, *A, "10", "4.00")]), order([po_line(1, *A, "10", "4.00")]), notes)
    assert result["lines"][0]["quantities"]["delivered"] == "8" and result["status"] == "discrepancies"


@pytest.mark.parametrize("line,expected", [("AVOIR", "credit_note"), ("Avoir n° 2031", "credit_note"),
                                           ("Credit note", "credit_note"), ("BON DE RETOUR 12", "return"),
                                           ("Facture annulée", "cancelled"), ("CANCELLED", "cancelled")])
def test_title_marks(line, expected):
    assert matching_history.marks_from_lines([line])[expected] is True


@pytest.mark.parametrize("line", ["Avoir soin de joindre ce bon à votre règlement.",
                                  "Toute commande annulée après expédition reste due.", "Frais de retour : 5 %",
                                  "Vous pouvez avoir un escompte"])
def test_ordinary_sentences_are_not_marks(line):
    assert not any(matching_history.marks_from_lines([line]).values())


def test_cancelled_invoice_is_blocked():
    assert simple(inv={"cancelled": True})["status"] == "blocked"


# --- SM.09 / SM.18 / SM.19 : doublons et fournisseurs -----------------------------------------------------------

def test_same_delivery_note_twice_is_counted_once():
    notes = [delivery([dn_line(1, *A, "10")]), delivery([dn_line(1, *A, "10")], document_id=4)]
    result = match_documents(invoice([inv_line(1, *A, "10", "4.00")]), order([po_line(1, *A, "10", "4.00")]), notes)
    assert result["lines"][0]["quantities"]["delivered"] == "10" and "duplicate_delivery_note" in codes(result)


def test_duplicate_invoice_is_blocked():
    result = simple(inv={"duplicate_of": [99]})
    assert result["status"] == "blocked" and "duplicate_invoice" in codes(result)


def test_supplier_mismatch_and_legal_forms():
    assert supplier_key("Ateliers Borée S.A.R.L.") == supplier_key("ATELIERS BOREE") == "ateliers boree"
    same = simple(inv={"supplier": "Ateliers Borée SARL"}, po={"supplier": "ATELIERS BOREE"})
    assert same["status"] == "consistent"
    other = simple(inv={"supplier": "Ateliers Borée"}, po={"supplier": "Comptoir du Littoral"})
    assert other["status"] == "discrepancies" and "supplier_mismatch" in codes(other)
    assert other["lines"][0]["status"] == "discrepancy"
    # Le libellé saisi à l'import ne prouve rien.
    assert simple(inv={"supplier": "Ateliers Borée"}, po={"declared_supplier": "Divers"})["status"] == "consistent"


def test_explanations_are_in_french_without_technical_keys():
    result = run([inv_line(1, *A, "12", "4.50")], [po_line(1, *A, "10", "4.00")], [dn_line(1, *A, "10")])
    text = " ".join(result["lines"][0]["justification"])
    assert "Prix unitaire :" in text and "Quantité facturée / commandée :" in text
    for key in ("unit_price", "invoiced_vs", "delivered_vs", "not_checkable"):
        assert key not in text


# --- API : sélection automatique, lot, historique, décisions ----------------------------------------------------

def docs(local, reference="BC-1", notes=(GOOD_DN,), total="38,00 EUR"):
    return {"invoice_document_id": upload(local, invoice_pdf(GOOD_INVOICE, total), "invoice"),
            "purchase_order_document_id": upload(local, po_pdf(), "purchase_order"),
            "delivery_note_document_ids": [upload(local, dn_pdf(n), "delivery_note") for n in notes]}


def record(local, selection, status=201):
    response = local.post("/api/v1/matching/runs", json=selection)
    assert response.status_code == status, response.text
    return response.json()


def decide(local, run_id, action, reason="", version=1):
    return local.post(f"/api/v1/matching/runs/{run_id}/decision",
                      json={"action": action, "reason": reason, "expected_version": version})


def test_suggestion_selects_documents_from_the_order_number(local):
    d = docs(local)
    body = local.post("/api/v1/matching/suggest", json={"invoice_document_id": d["invoice_document_id"]}).json()
    assert body["status"] == "selected", body
    assert body["purchase_order_document_ids"] == [d["purchase_order_document_id"]]
    assert body["delivery_note_document_ids"] == d["delivery_note_document_ids"]


def test_suggestion_abstains_when_two_orders_share_the_number(local):
    d = docs(local)
    upload(local, po_pdf(), "purchase_order")
    body = local.post("/api/v1/matching/suggest", json={"invoice_document_id": d["invoice_document_id"]}).json()
    assert body["status"] == "ambiguous" and len(body["candidates"]) == 2
    assert body["purchase_order_document_ids"] == []


def test_suggestion_reports_a_missing_order(local):
    invoice_id = upload(local, invoice_pdf(GOOD_INVOICE, "38,00 EUR"), "invoice")
    body = local.post("/api/v1/matching/suggest", json={"invoice_document_id": invoice_id}).json()
    assert body["status"] == "missing_order" and body["missing_documents"] == ["purchase_order"]


def test_batch_records_once_and_never_decides(local, isolated_app):
    d = docs(local)
    orphan = upload(local, invoice_pdf(GOOD_INVOICE, "38,00 EUR"), "invoice")
    ids = [d["invoice_document_id"], orphan]
    first = local.post("/api/v1/matching/batch", json={"invoice_document_ids": ids}).json()
    assert [i["outcome"] for i in first["items"]] == ["recorded", "recorded"], first
    again = local.post("/api/v1/matching/batch", json={"invoice_document_ids": [ids[0]]}).json()
    assert again["counts"]["unchanged"] == 1
    with isolated_app["sessions"]() as db:
        runs = db.query(MatchingRun).order_by(MatchingRun.id).all()
        assert len(runs) == 2 and all(r.decision is None and r.origin == "batch" for r in runs)
    # La seconde facture porte sur la même commande : les quantités sont déjà prises.
    assert first["items"][1]["status"] == "discrepancies"
    # Lot sans liste : seulement les factures jamais traitées.
    assert local.post("/api/v1/matching/batch", json={}).json()["items"] == []


def test_history_search_sort_and_pagination(local):
    d = docs(local)
    record(local, d)
    record(local, {**d, "delivery_note_document_ids": []})
    listing = local.get("/api/v1/matching/runs").json()
    assert listing["total"] == 1 and listing["items"][0]["mode"] == "two_way"
    everything = local.get("/api/v1/matching/runs", params={"history": True, "size": 1, "page": 2,
                                                            "sort": "oldest"}).json()
    assert everything["total"] == 2 and everything["items"][0]["latest"] is True
    assert local.get("/api/v1/matching/runs", params={"q": f"#{d['invoice_document_id']}"}).json()["total"] == 1
    assert local.get("/api/v1/matching/runs", params={"q": "%"}).json()["total"] == 0
    assert local.get("/api/v1/matching/runs", params={"status": "blocked"}).json()["total"] == 0
    assert local.get("/api/v1/matching/runs", params={"sort": "drop"}).status_code == 422
    detail = local.get(f"/api/v1/matching/runs/{listing['items'][0]['run_id']}").json()
    assert detail["result"]["lines"] and len(detail["history"]) == 2
    assert local.get("/api/v1/matching/runs/999999").status_code == 404


def test_decisions_require_justification_and_are_versioned(local):
    d = docs(local, total="38,00 EUR")
    body = record(local, d)
    assert body["status"] == "consistent"
    consistent = decide(local, body["run_id"], "approve")
    assert consistent.status_code == 200 and consistent.json()["decision"] == "approved"
    assert decide(local, body["run_id"], "approve", version=2).status_code == 409
    assert decide(local, body["run_id"], "cancel", "trop court"[:5], version=2).status_code == 422
    assert decide(local, body["run_id"], "cancel", "Validation faite par erreur", version=1).status_code == 409
    cancelled = decide(local, body["run_id"], "cancel", "Validation faite par erreur", version=2)
    assert cancelled.status_code == 200 and cancelled.json()["decision"] == "cancelled"
    events = local.get(f"/api/v1/matching/runs/{body['run_id']}").json()["events"]
    assert [e["action"] for e in events] == ["approved", "cancelled"]


def test_derogation_needs_a_reason_and_blocked_cannot_be_forced(local):
    d = docs(local, notes=([["A-100", "Vis inox M6 x 20", "200", "200"], ["B-220", "Rondelle plate", "200", "200"]],))
    body = record(local, d)
    assert body["status"] == "discrepancies"
    assert decide(local, body["run_id"], "approve").status_code == 422
    accepted = decide(local, body["run_id"], "approve", "Accord écrit du fournisseur sur cet écart")
    assert accepted.status_code == 200
    events = local.get(f"/api/v1/matching/runs/{body['run_id']}").json()["events"]
    assert events[-1]["derogation"] is True
    assert local.get("/api/v1/matching/anomalies").json()["items"] == []


def test_anomalies_and_statistics_follow_the_decision(local, isolated_app):
    d = docs(local)
    body = record(local, {**d, "delivery_note_document_ids": []})
    with isolated_app["sessions"]() as db:
        assert matching_run_service.statistics(db, [d["invoice_document_id"]])["invoices"] == 1
    assert decide(local, body["run_id"], "cancel", "Mauvaise commande choisie").status_code == 200
    with isolated_app["sessions"]() as db:
        assert matching_run_service.statistics(db, [d["invoice_document_id"]])["invoices"] == 0
    # Annulé : le même dossier peut être de nouveau enregistré.
    record(local, {**d, "delivery_note_document_ids": []})


def test_approval_is_refused_when_consumption_changed(local):
    d = docs(local)
    second = upload(local, invoice_pdf(GOOD_INVOICE, "38,00 EUR"), "invoice")
    first_run = record(local, d)
    later = record(local, {**d, "invoice_document_id": second})
    assert later["status"] == "discrepancies"
    assert decide(local, first_run["run_id"], "reject", "Facture annulée par le fournisseur").status_code == 200
    stale = decide(local, later["run_id"], "approve", "Accord écrit du fournisseur")
    assert stale.status_code == 409 and "relancez" in stale.json()["detail"]
    fresh = record(local, {**d, "invoice_document_id": second})
    assert fresh["status"] == "consistent" and decide(local, fresh["run_id"], "approve").status_code == 200


def test_approved_matching_cannot_be_silently_replaced(local, isolated_app):
    d = docs(local)
    body = record(local, d)
    assert decide(local, body["run_id"], "approve").status_code == 200
    record(local, d, status=200)  # même dossier : rien de nouveau
    refused = local.post("/api/v1/matching/runs", json={**d, "delivery_note_document_ids": []})
    assert refused.status_code == 409 and "annulez" in refused.json()["detail"]
    with isolated_app["sessions"]() as db:
        actions = [e.action for e in db.query(AuditEvent).order_by(AuditEvent.id)]
    assert actions.count("matching.record") == 1 and "matching.approve" in actions


@pytest.mark.parametrize("left,right", [("Vis tête hexagonale zinc", "Vis tête hexagonale inox"),
                                        ("Gants de protection taille XL", "Gants de protection taille L")])
def test_one_different_word_means_a_different_product(left, right):
    result = run([inv_line(1, None, left, "10", "4.00")], [po_line(1, None, right, "10", "4.00")])
    assert result["lines"][0]["status"] == "unmatched" and result["status"] == "discrepancies"


@pytest.mark.parametrize("description,quantity", [("Port USB industriel", "1"), ("Film d'emballage", "500"),
                                                  ("Assurance qualité module 3", "4")])
def test_a_product_is_not_mistaken_for_a_fee(description, quantity):
    result = run([inv_line(1, *A, "10", "4.00"), inv_line(2, None, description, quantity, "2.00")],
                 [po_line(1, *A, "10", "4.00")], [dn_line(1, *A, "10")])
    assert result["lines"][1]["status"] == "unmatched" and result["status"] == "discrepancies"


# --- SM.CLOT.02 : lignes vides ---------------------------------------------------------------------------------

def blank(number=9, text="", **values):
    return {**inv_line(number, None, None, None, None, total=None, conf="low"),
            "source": {"page": 1, "rows": [{"page": 1, "y": 1, "text": text}]}, **values}


@pytest.mark.parametrize("text", ["", "9", "9.", "----- | -----", "3 ."])
def test_demonstrably_empty_line_is_set_aside_with_its_proof(text):
    number = 3 if text == "3 ." else 9
    result = run([inv_line(1, *A, "10", "4.00"), blank(number, text)], [po_line(1, *A, "10", "4.00")],
                 [dn_line(1, *A, "10")])
    assert result["status"] == "consistent" and len(result["lines"]) == 1
    (ignored,) = result["ignored_empty_lines"]
    assert ignored["line_number"] == number and ignored["source"]["rows"][0]["text"] == text


@pytest.mark.parametrize("changes", [{"line_total": "40.00"}, {"quantity": "0"}, {"description": "Article"},
                                     {"reference": "Z-1"}, {"unit_price": "2.00"}])
def test_incomplete_article_is_never_dropped(changes):
    result = run([inv_line(1, *A, "10", "4.00"), blank(**changes)], [po_line(1, *A, "10", "4.00")],
                 [dn_line(1, *A, "10")])
    assert len(result["lines"]) == 2 and result["ignored_empty_lines"] == [] and result["status"] != "consistent"


@pytest.mark.parametrize("text", ["Net total 40,00", "illisible", "9 12"])
def test_printed_but_uninterpreted_text_is_kept(text):
    result = run([inv_line(1, *A, "10", "4.00"), blank(text=text)], [po_line(1, *A, "10", "4.00")],
                 [dn_line(1, *A, "10")])
    assert len(result["lines"]) == 2 and result["status"] != "consistent"


# --- SM.CLOT.03 : prix unitaires fins et avoirs ----------------------------------------------------------------

def fine(invoiced, ordered, currency="EUR", quantity="10000"):
    total = str(money.round_money(Decimal(quantity) * Decimal(invoiced), currency))  # arrondi de LA devise
    source = invoice([inv_line(1, *A, quantity, invoiced, total=total)], currency=currency)
    return match_documents(source, order([po_line(1, *A, quantity, ordered)], currency=currency),
                           [delivery([dn_line(1, *A, quantity)])])


def test_unit_price_precision_is_not_the_currency_precision():
    assert fine("1.2345", "1.2345")["status"] == "consistent"
    result = fine("1.2390", "1.2345")  # 0,0045 : sous le demi-centime, mais 45,00 d'écart sur la ligne
    line = result["lines"][0]
    assert line["checks"]["unit_price"]["status"] == "discrepancy" and line["differences"]["unit_price"] == "0.0045"
    assert line["checks"]["amount"]["expected_at_order_price"] == "12345.00"
    assert fine("0.000125", "0.000124")["lines"][0]["checks"]["unit_price"]["status"] == "discrepancy"


def test_three_decimal_currency_amounts_and_prices():
    result = fine("12.345", "12.345", currency="TND", quantity="3")
    assert result["status"] == "consistent"
    assert result["summary"]["amounts"]["lines_amount"] == "37.035"
    assert fine("12.346", "12.345", currency="TND", quantity="3")["status"] == "discrepancies"
    assert fine("0.12", "0.12", currency="JPY", quantity="1000")["status"] == "consistent"


def test_three_decimal_credit_note():
    line = inv_line(1, *A, "-2", "12.345", total="-24.690", conf="low", issues=["out_of_range", "negative_amount"])
    source = {**invoice([line], currency="OMR"), "kind": "credit_note"}
    source["extraction"].update(status="partial",
                                warnings=["Ligne 1 : confiance low (out_of_range, negative_amount)."])
    result = match_documents(source, order([po_line(1, *A, "10", "12.345")], currency="OMR"), [],
                             history={(2, "ref:K-77"): Decimal("10")})
    assert result["status"] == "consistent", result["anomalies"]


def test_ambiguous_credit_price_is_never_guessed():
    line = inv_line(1, *A, "-2", None, total="-24.690", conf="low", issues=["ambiguous_number", "negative_amount"])
    source = {**invoice([line], currency="OMR"), "kind": "credit_note"}
    source["extraction"].update(status="partial",
                                warnings=["Ligne 1 : confiance low (ambiguous_number, negative_amount)."])
    result = match_documents(source, order([po_line(1, *A, "10", "12.345")], currency="OMR"), [],
                             history={(2, "ref:K-77"): Decimal("10")})
    assert result["status"] == "review_required"
    assert result["lines"][0]["checks"]["unit_price"]["status"] == "not_checkable"


def test_permissions_of_every_new_route():
    expected = {("POST", "/matching/suggest"): ["operator", "validator"],
                ("POST", "/matching/batch"): ["operator", "validator"],
                ("GET", "/matching/runs"): ["admin", "operator", "validator", "auditor"],
                ("GET", "/matching/runs/7"): ["admin", "operator", "validator", "auditor"],
                ("GET", "/matching/anomalies"): ["admin", "operator", "validator", "auditor"],
                ("POST", "/matching/runs/7/decision"): ["validator"]}
    for (method, path), roles in expected.items():
        permission = rbac.classify(method, path)[1]
        assert [r for r in rbac.ROLES if rbac.allowed(r, permission)] == roles, path


def test_invalid_selections_are_refused(local):
    d = docs(local)
    order_id = d["purchase_order_document_id"]
    for body in ({**d, "additional_purchase_order_document_ids": [order_id]},
                 {**d, "additional_purchase_order_document_ids": [d["invoice_document_id"]]}):
        assert local.post("/api/v1/matching/preview", json=body).status_code == 422
    assert local.post("/api/v1/matching/batch", json={"invoice_document_ids": list(range(1, 52))}).status_code == 422
    skipped = local.post("/api/v1/matching/batch", json={"invoice_document_ids": [999999, order_id]}).json()
    assert [i["outcome"] for i in skipped["items"]] == ["error", "error"]


def test_every_matching_route_is_relayed_by_the_interface_proxy():
    path = Path(__file__).resolve().parents[1] / "frontend" / "serveur_local.py"
    spec = importlib.util.spec_from_file_location("serveur_local_matching", path)
    proxy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(proxy)
    declared = [(method, route.path) for route in matching_routes.router.routes for method in route.methods]
    assert len(declared) >= 8
    for method, template in declared:
        url = "/api/v1" + template.replace("{run_id}", "12")
        assert any(rule.match(url) for rule in proxy.ROUTES.get(method, [])), (method, url)


def test_four_decimal_unit_price_is_read_from_the_pdf(tmp_path):
    rows = [["A-100", "Gazole non routier", "10000", "1,2345", "12345,00"]]
    po = document(["BON DE COMMANDE N° BC-2026-0142"], PO_FR, rows, totals=[("Total HT", "12345,00 EUR")])
    note = dn_pdf([["A-100", "Gazole non routier", "10000", "10000", "0"]])
    result = run_files(tmp_path, invoice_pdf(rows, "12345,00 EUR"), po, [note])
    assert result["status"] == "consistent", result["lines"][0]["justification"]
    assert result["lines"][0]["checks"]["unit_price"]["order_net_unit_price"] == "1.2345"
