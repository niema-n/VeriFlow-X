"""B2 : rapprochement facture / commande / livraisons. Données 100 % synthétiques, SQLite isolé, aucune écriture."""

import copy
import io
import json
import random
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.api.routes import documents, line_items, matching
from backend.app.core.config import settings
from backend.app.db.database import get_db
from backend.app.main import app
from backend.app.models import Document, ExtractionResult, Invoice, InvoiceCorrection, InvoiceItem
from backend.app.services import matching_service as service
from backend.app.services.matching_service import match_documents, order_reference_from
from test_line_item_extraction import Builder
from test_procurement_extraction import DN_FR, PO_FR, document


CENT = Decimal("0.01")


# --- Sorties A1 / B1 simulées (mêmes clés que les extractions réelles) -----------------------------------------

def amount(qty, price, disc=None):
    if qty is None or price is None:
        return None
    value = Decimal(qty) * Decimal(price) * (100 - Decimal(disc or 0)) / 100
    return str(value.quantize(CENT, ROUND_HALF_UP))


def inv_line(n, ref, desc, qty, price, total="auto", unit=None, disc=None, conf="high", issues=()):
    return {"line_number": n, "reference": ref, "description": desc, "quantity": qty, "unit": unit,
            "unit_price": price, "discount_percent": disc,
            "line_total": amount(qty, price, disc) if total == "auto" else total, "confidence": conf,
            "issues": list(issues), "checks": {"arithmetic": {"status": "ok"}}, "source": {"page": 1, "rows": []}}


def po_line(n, ref, desc, qty, price, unit=None, disc=None, conf="high", issues=()):
    return {"line_number": n, "reference": ref, "description": desc, "ordered_quantity": qty, "unit": unit,
            "unit_price": price, "discount_percent": disc, "line_total": amount(qty, price, disc),
            "confidence": conf, "issues": list(issues), "source": {"page": 1, "rows": []}}


def dn_line(n, ref, desc, delivered, ordered=None, backorder=None, unit=None, conf="high"):
    return {"line_number": n, "reference": ref, "description": desc, "delivered_quantity": delivered,
            "ordered_quantity": ordered, "backorder_quantity": backorder, "unit": unit, "confidence": conf,
            "issues": [], "source": {"page": 1, "rows": []}}


def invoice(lines, ref="BC-1", status="complete", currency="EUR", refs=None):
    found = [(r, {}) for r in (refs if refs is not None else [ref] if ref else [])]
    return {"document_id": 1, "order_reference": order_reference_from(found),
            "extraction": {"status": status, "currency": currency, "lines": lines, "checks": [{"status": "ok"}],
                           "message": None}}


def order(lines, number="BC-1", status="complete", currency="EUR"):
    return {"document_id": 2, "extraction": {"status": status, "document_number": number, "currency": currency,
                                             "lines": lines, "checks": [{"status": "ok"}], "message": None}}


def delivery(lines, ref="BC-1", number="BL-1", status="complete", document_id=3):
    return {"document_id": document_id, "extraction": {"status": status, "document_number": number,
                                                       "purchase_order_reference": ref, "lines": lines}}


A = ("A-100", "Vis inox M6 x 20")
B = ("B-220", "Rondelle plate")


def base_case(**changes):
    values = {"inv": [inv_line(1, *A, "100", "0.12"), inv_line(2, *B, "50", "0.04")],
              "po": [po_line(1, *A, "100", "0.12"), po_line(2, *B, "50", "0.04")],
              "dn": [[dn_line(1, *A, "100"), dn_line(2, *B, "50")]]}
    values.update(changes)
    return match_documents(invoice(values["inv"]), order(values["po"]),
                           [delivery(lines, number=f"BL-{i}", document_id=3 + i) for i, lines in enumerate(values["dn"])])


def statuses(result):
    return [line["status"] for line in result["lines"]]


def no_approval(result):
    assert result["financial_approval"] is False and result["automatic_decision"] is None
    assert result["persisted"] is False


# --- Scénarios ----------------------------------------------------------------------------------------------

def test_exact_match_is_consistent_but_never_approved():
    result = base_case()
    assert result["status"] == "consistent" and result["requires_review"] is False
    assert statuses(result) == ["matched", "matched"]
    line = result["lines"][0]
    assert line["match_method"] == "reference" and line["order_lines"][0]["reference"] == "A-100"
    assert line["quantities"] == {"invoiced": "100", "invoiced_cumulative": "100", "ordered": "100", "delivered": "100"}
    assert line["delivery_lines"][0]["document_number"] == "BL-0"
    assert all(c["status"] == "ok" for c in line["checks"].values())
    assert result["summary"]["document_link"]["quality"] == "verified"
    assert result["summary"]["quantity_consistency"] == "ok" == result["summary"]["price_consistency"]
    no_approval(result)


def test_different_price_is_a_demonstrated_discrepancy():
    result = base_case(inv=[inv_line(1, *A, "100", "0.15"), inv_line(2, *B, "50", "0.04")])
    first = result["lines"][0]
    assert first["status"] == "discrepancy" and first["checks"]["unit_price"]["status"] == "discrepancy"
    assert first["differences"]["unit_price"] == "0.0300"
    assert first["checks"]["amount"]["expected_at_order_price"] == "12.00"
    assert result["status"] == "discrepancies" and result["requires_review"] is True
    no_approval(result)


def test_explicit_discount_gives_same_net_price():
    result = base_case(inv=[inv_line(1, *A, "100", "0.15", disc="20"), inv_line(2, *B, "50", "0.04")])
    assert result["lines"][0]["checks"]["unit_price"]["status"] == "ok"
    assert result["lines"][0]["status"] == "matched"


def test_unknown_discount_is_not_interpreted():
    line = inv_line(1, *A, "100", "0.12", conf="medium", issues=["discount_kind_unknown"])
    result = base_case(inv=[line, inv_line(2, *B, "50", "0.04")])
    assert result["lines"][0]["checks"]["unit_price"]["status"] == "not_checkable"
    assert result["lines"][0]["status"] == "review"


def test_invoiced_more_than_delivered():
    result = base_case(dn=[[dn_line(1, *A, "80"), dn_line(2, *B, "50")]])
    first = result["lines"][0]
    assert first["status"] == "discrepancy" and first["differences"]["invoiced_minus_delivered"] == "20"
    assert first["checks"]["delivered_vs_ordered"]["status"] == "partial"
    assert any(a["code"] == "invoiced_vs_delivered_discrepancy" for a in result["anomalies"])


def test_partial_delivery_invoiced_as_delivered_is_not_fraud():
    result = base_case(inv=[inv_line(1, *A, "60", "0.12"), inv_line(2, *B, "50", "0.04")],
                       dn=[[dn_line(1, *A, "60", "100", "40"), dn_line(2, *B, "50")]])
    first = result["lines"][0]
    assert first["status"] == "matched" and first["checks"]["delivered_vs_ordered"]["status"] == "partial"
    assert first["checks"]["backorder"]["status"] == "ok"
    assert result["status"] == "consistent"


def test_several_deliveries_are_cumulated():
    result = base_case(dn=[[dn_line(1, *A, "60"), dn_line(2, *B, "50")], [dn_line(1, *A, "40")]])
    first = result["lines"][0]
    assert first["quantities"]["delivered"] == "100" and first["status"] == "matched"
    assert [d["document_number"] for d in first["delivery_lines"]] == ["BL-0", "BL-1"]


def test_over_delivery():
    result = base_case(inv=[inv_line(1, *A, "100", "0.12"), inv_line(2, *B, "50", "0.04")],
                       dn=[[dn_line(1, *A, "120"), dn_line(2, *B, "50")]])
    first = result["lines"][0]
    assert first["checks"]["delivered_vs_ordered"]["status"] == "discrepancy"
    assert first["status"] == "discrepancy" and first["differences"]["delivered_minus_ordered"] == "20"


def test_invoiced_more_than_ordered():
    result = base_case(inv=[inv_line(1, *A, "120", "0.12"), inv_line(2, *B, "50", "0.04")],
                       dn=[[dn_line(1, *A, "120"), dn_line(2, *B, "50")]])
    assert result["lines"][0]["checks"]["invoiced_vs_ordered"]["status"] == "discrepancy"


def test_invoice_without_order_reference_is_manual_unverified_selection():
    result = match_documents(invoice(base_lines()["inv"], ref=None), order(base_lines()["po"]),
                             [delivery(base_lines()["dn"])])
    assert result["documents"][0]["link"] == "unverified"
    assert result["summary"]["document_link"]["quality"] == "unverified"
    assert statuses(result) == ["review", "review"] and result["status"] == "review_required"


def base_lines():
    return {"inv": [inv_line(1, *A, "100", "0.12"), inv_line(2, *B, "50", "0.04")],
            "po": [po_line(1, *A, "100", "0.12"), po_line(2, *B, "50", "0.04")],
            "dn": [dn_line(1, *A, "100"), dn_line(2, *B, "50")]}


def test_contradictory_invoice_reference_blocks_any_confirmation():
    lines = base_lines()
    result = match_documents(invoice(lines["inv"], ref="BC-2"), order(lines["po"]), [delivery(lines["dn"])])
    assert result["status"] == "blocked" and "matched" not in statuses(result)
    assert any(a["code"] == "invoice_other_order" for a in result["anomalies"])


def test_ambiguous_invoice_reference_is_not_verified():
    lines = base_lines()
    result = match_documents(invoice(lines["inv"], refs=["BC-1", "BC-9"]), order(lines["po"]), [delivery(lines["dn"])])
    assert result["documents"][0]["link"] == "ambiguous" and "matched" not in statuses(result)


def test_reference_normalisation_is_conservative():
    lines = base_lines()
    accepted = match_documents(invoice(lines["inv"], ref="bc - 1"), order(lines["po"]), [delivery(lines["dn"])])
    assert accepted["documents"][0]["link"] == "verified"
    for lookalike in ("BC1", "BC-01", "8C-1", "BC-I"):
        result = match_documents(invoice(lines["inv"], ref=lookalike), order(lines["po"]), [delivery(lines["dn"])])
        assert result["documents"][0]["link"] == "contradictory" and result["status"] == "blocked"


def test_delivery_notes_of_other_orders_are_excluded():
    lines = base_lines()
    result = match_documents(invoice(lines["inv"]), order(lines["po"]),
                             [delivery(lines["dn"]), delivery([dn_line(1, *A, "100")], ref="BC-7", number="BL-X",
                                                              document_id=9)])
    assert result["status"] == "blocked" and "matched" not in statuses(result)
    assert result["summary"]["document_link"]["excluded_delivery_notes"] == ["document 9"]
    assert result["lines"][0]["quantities"]["delivered"] == "100"  # le bon d'une autre commande n'est pas compté


def test_duplicate_reference_on_invoice_is_cumulated_and_reviewed():
    inv = [inv_line(1, *A, "100", "0.12"), inv_line(2, *A, "100", "0.12"), inv_line(3, *B, "50", "0.04")]
    result = base_case(inv=inv)
    first, second = result["lines"][:2]
    assert first["quantities"]["invoiced_cumulative"] == "200"
    assert first["status"] == second["status"] == "discrepancy"  # 200 facturés pour 100 livrés : double facturation
    assert result["status"] == "discrepancies"


def test_duplicate_reference_on_order_is_aggregated_never_silently():
    po = [po_line(1, *A, "60", "0.12"), po_line(2, *A, "40", "0.12"), po_line(3, *B, "50", "0.04")]
    result = base_case(po=po)
    first = result["lines"][0]
    assert first["quantities"]["ordered"] == "100" and len(first["order_lines"]) == 2
    assert first["status"] == "review" and any("plusieurs lignes de commande" in j for j in first["justification"])
    po[1] = po_line(2, *A, "40", "0.10")
    assert base_case(po=po)["lines"][0]["checks"]["unit_price"]["status"] == "not_checkable"


def test_unknown_article():
    result = base_case(inv=[inv_line(1, *A, "100", "0.12"), inv_line(2, *B, "50", "0.04"),
                            inv_line(3, "Z-999", "Frais de dossier", "1", "25.00")])
    assert result["lines"][2]["status"] == "unmatched" and result["lines"][2]["order_lines"] == []
    assert any(a["code"] == "invoiced_not_ordered" for a in result["anomalies"])


def test_similar_description_different_product_never_matches():
    po = [po_line(1, None, "Vis inox M6 x 20", "100", "0.12"), po_line(2, None, "Rondelle plate", "50", "0.04")]
    inv = [inv_line(1, None, "Vis inox M8 x 20", "100", "0.12"), inv_line(2, None, "Rondelle plate", "50", "0.04")]
    dn = [[dn_line(1, None, "Vis inox M6 x 20", "100"), dn_line(2, None, "Rondelle plate", "50")]]
    result = base_case(po=po, inv=inv, dn=dn)
    assert statuses(result) == ["unmatched", "suggested"]
    assert result["lines"][1]["suggested_order_lines"][0]["description"] == "Rondelle plate"
    assert result["lines"][1]["order_lines"] == [] and result["lines"][1]["requires_review"] is True


def test_same_description_under_another_reference_is_a_different_product():
    result = base_case(inv=[inv_line(1, "A-999", "Vis inox M6 x 20", "100", "0.12"), inv_line(2, *B, "50", "0.04")])
    first = result["lines"][0]
    assert first["status"] == "unmatched" and any("autre référence" in j for j in first["justification"])


def test_description_matching_two_order_lines_is_ambiguous():
    po = [po_line(1, None, "Vis", "10", "1.00"), po_line(2, None, "Vis", "20", "1.00")]
    result = base_case(po=po, inv=[inv_line(1, None, "Vis", "10", "1.00")], dn=[[dn_line(1, None, "Vis", "10")]])
    assert statuses(result) == ["ambiguous"] and len(result["lines"][0]["suggested_order_lines"]) == 2
    assert result["summary"]["product_matching"]["delivery_lines_not_matched"]


def test_incompatible_currencies():
    lines = base_lines()
    result = match_documents(invoice(lines["inv"], currency="USD"), order(lines["po"]), [delivery(lines["dn"])])
    assert all(l["checks"]["unit_price"]["status"] == "not_checkable" for l in result["lines"])
    assert all(l["checks"]["currency"]["status"] == "discrepancy" for l in result["lines"])
    assert result["status"] == "discrepancies"
    unknown = match_documents(invoice(lines["inv"], currency=None), order(lines["po"]), [delivery(lines["dn"])])
    assert "matched" not in statuses(unknown)


def test_different_units_are_never_converted():
    result = base_case(inv=[inv_line(1, *A, "100", "0.12", unit="kg"), inv_line(2, *B, "50", "0.04")],
                       po=[po_line(1, *A, "100", "0.12", unit="pcs"), po_line(2, *B, "50", "0.04")])
    first = result["lines"][0]
    assert first["checks"]["unit"]["status"] == "discrepancy"
    assert first["checks"]["invoiced_vs_delivered"]["status"] == "not_checkable"
    assert first["status"] == "discrepancy"
    spelled = base_case(inv=[inv_line(1, *A, "100", "0.12", unit="pce"), inv_line(2, *B, "50", "0.04")],
                        po=[po_line(1, *A, "100", "0.12", unit="Pièces"), po_line(2, *B, "50", "0.04")],
                        dn=[[dn_line(1, *A, "100", unit="pcs"), dn_line(2, *B, "50")]])
    assert spelled["lines"][0]["checks"]["unit"]["status"] == "ok" and spelled["lines"][0]["status"] == "matched"


def test_missing_price_on_order():
    result = base_case(po=[po_line(1, *A, "100", None), po_line(2, *B, "50", "0.04")])
    assert result["lines"][0]["checks"]["unit_price"]["status"] == "not_checkable"
    assert result["lines"][0]["status"] == "review"
    assert any(c["check"] == "unit_price" for c in result["impossible_checks"])


def test_partial_invoice_extraction_forces_review():
    lines = base_lines()
    result = match_documents(invoice(lines["inv"], status="partial"), order(lines["po"]), [delivery(lines["dn"])])
    assert "matched" not in statuses(result) and result["status"] == "review_required"


def test_low_confidence_source_line_forces_review():
    result = base_case(dn=[[dn_line(1, *A, "100", conf="low"), dn_line(2, *B, "50")]])
    assert result["lines"][0]["checks"]["extraction"]["status"] == "review"
    assert result["lines"][0]["status"] == "review"


@pytest.mark.parametrize("role", ["invoice", "order"])
def test_abstained_invoice_or_order_is_not_matchable(role):
    lines = base_lines()
    inv = invoice([] if role == "invoice" else lines["inv"], status="abstained" if role == "invoice" else "complete")
    po = order([] if role == "order" else lines["po"], status="abstained" if role == "order" else "complete")
    result = match_documents(inv, po, [delivery(lines["dn"])])
    assert result["status"] == "not_matchable" and result["lines"] == [] and result["reasons"]
    no_approval(result)


def test_unreadable_delivery_note_is_excluded():
    lines = base_lines()
    result = match_documents(invoice(lines["inv"]), order(lines["po"]),
                             [delivery([], status="abstained", ref=None)])
    assert result["summary"]["document_link"]["excluded_delivery_notes"] == ["document 3"]
    assert all(l["checks"]["invoiced_vs_delivered"]["status"] == "review" for l in result["lines"])
    assert "matched" not in statuses(result)


def test_article_absent_from_deliveries_is_not_assumed_zero():
    result = base_case(dn=[[dn_line(1, *A, "100")]])
    second = result["lines"][1]
    assert second["quantities"]["delivered"] is None and second["status"] == "review"
    assert second["checks"]["invoiced_vs_delivered"]["status"] == "review"


def test_delivered_article_not_ordered_is_reported():
    result = base_case(dn=[[dn_line(1, *A, "100"), dn_line(2, *B, "50"), dn_line(3, "X-1", "Article inconnu", "5")]])
    assert any(a["code"] == "delivered_not_ordered" for a in result["anomalies"])
    assert result["status"] == "review_required"


def test_declared_backorder_is_not_proof_of_history():
    result = base_case(inv=[inv_line(1, *A, "60", "0.12"), inv_line(2, *B, "50", "0.04")],
                       dn=[[dn_line(1, *A, "60", "100", "10"), dn_line(2, *B, "50")]])
    first = result["lines"][0]
    assert first["checks"]["backorder"]["status"] == "review" and first["quantities"]["delivered"] == "60"
    assert first["status"] == "review"


def test_delivery_line_matched_by_description_only_cannot_confirm():
    result = base_case(dn=[[dn_line(1, None, "Vis inox M6 x 20", "100"), dn_line(2, *B, "50")]])
    first = result["lines"][0]
    assert first["delivery_lines"][0]["method"] == "description_suggestion"
    assert first["checks"]["invoiced_vs_delivered"]["status"] == "review" and first["status"] == "review"


def test_missing_invoice_quantity_is_never_fabricated():
    result = base_case(inv=[inv_line(1, *A, None, "0.12", total="12.00", conf="low"), inv_line(2, *B, "50", "0.04")])
    first = result["lines"][0]
    assert first["quantities"]["invoiced"] is None and first["status"] == "review"


def test_service_uses_decimal_only():
    source = Path(service.__file__).read_text(encoding="utf-8")
    assert "float(" not in source and "import fastapi" not in source and "sqlalchemy" not in source


# --- Invariant adversarial : aucune situation incertaine n'est confirmée ----------------------------------------

PERTURBATIONS = ["none", "price", "over_invoice", "under_delivery", "over_delivery", "missing_ref", "lookalike_ref",
                 "contradictory_invoice", "contradictory_dn", "no_invoice_ref", "currency", "unit", "unit_partial",
                 "duplicate_invoice", "duplicate_order", "low_confidence", "partial_status", "missing_price",
                 "desc_only_dn", "missing_dn_line", "extra_discount", "bad_backorder"]


def random_case(seed):
    rnd = random.Random(seed)
    count = rnd.randint(1, 4)
    arts = [(f"R-{100 + i}", f"Article {i}", str(rnd.choice([1, 2, 5, 10, 12])), f"{rnd.randint(1, 9999) / 100:.2f}")
            for i in range(count)]
    inv = [inv_line(i + 1, r, d, q, p) for i, (r, d, q, p) in enumerate(arts)]
    po = [po_line(i + 1, r, d, q, p) for i, (r, d, q, p) in enumerate(arts)]
    dn = [dn_line(i + 1, r, d, q) for i, (r, d, q, p) in enumerate(arts)]
    kind = rnd.choice(PERTURBATIONS)
    k = rnd.randrange(count)
    inv_ref, dn_ref, inv_currency = "BC-1", "BC-1", "EUR"
    status = "complete"
    if kind == "price":
        inv[k] = inv_line(k + 1, arts[k][0], arts[k][1], arts[k][2], str(Decimal(arts[k][3]) + CENT))
    elif kind == "over_invoice":
        inv[k] = inv_line(k + 1, arts[k][0], arts[k][1], str(Decimal(arts[k][2]) + 1), arts[k][3])
    elif kind == "under_delivery":
        dn[k] = dn_line(k + 1, arts[k][0], arts[k][1], str(Decimal(arts[k][2]) - Decimal("0.5")))
    elif kind == "over_delivery":
        dn[k] = dn_line(k + 1, arts[k][0], arts[k][1], str(Decimal(arts[k][2]) + 1))
    elif kind == "missing_ref":
        inv[k]["reference"] = None
    elif kind == "lookalike_ref":
        inv[k]["reference"] = arts[k][0].replace("-", "")
    elif kind == "contradictory_invoice":
        inv_ref = "BC-2"
    elif kind == "contradictory_dn":
        dn_ref = "BC-2"
    elif kind == "no_invoice_ref":
        inv_ref = None
    elif kind == "currency":
        inv_currency = rnd.choice(["USD", None])
    elif kind == "unit":
        inv[k]["unit"], po[k]["unit"] = "kg", "m"
    elif kind == "unit_partial":
        po[k]["unit"] = "kg"
    elif kind == "duplicate_invoice":
        inv.append(copy.deepcopy(inv[k]))
    elif kind == "duplicate_order":
        po.append(copy.deepcopy(po[k]))
    elif kind == "low_confidence":
        rnd.choice([inv, po, dn])[k]["confidence"] = rnd.choice(["medium", "low"])
    elif kind == "partial_status":
        status = "partial"
    elif kind == "missing_price":
        rnd.choice([inv, po])[k]["unit_price"] = None
    elif kind == "desc_only_dn":
        dn[k]["reference"] = None
    elif kind == "missing_dn_line":
        dn.pop(k)
    elif kind == "extra_discount":
        inv[k]["discount_percent"] = "5"
    elif kind == "bad_backorder":  # reliquat 0 alors qu'il reste à livrer ; confiance laissée « high » exprès
        inv[k] = inv_line(k + 1, arts[k][0], arts[k][1], str(Decimal(arts[k][2]) - Decimal("0.5")), arts[k][3])
        dn[k] = dn_line(k + 1, arts[k][0], arts[k][1], str(Decimal(arts[k][2]) - Decimal("0.5")), arts[k][2], "0")
    result = match_documents(invoice(inv, ref=inv_ref, currency=inv_currency, status=status),
                             order(po), [delivery(dn, ref=dn_ref)])
    return kind, k, result


@pytest.mark.parametrize("seed_block", range(4))
def test_no_uncertain_situation_is_ever_confirmed(seed_block):
    matched_by_kind = {}
    for seed in range(seed_block * 150, seed_block * 150 + 150):
        kind, k, result = random_case(seed)
        no_approval(result)
        matched = [i for i, line in enumerate(result["lines"]) if line["status"] == "matched"]
        if kind in ("contradictory_invoice", "contradictory_dn", "no_invoice_ref", "currency", "partial_status"):
            assert not matched, (seed, kind)
            assert result["status"] != "consistent"
        elif kind == "duplicate_invoice":
            assert k not in matched and len(result["lines"]) - 1 not in matched
        elif kind != "none" and kind != "under_delivery":
            assert k not in matched, (seed, kind, result["lines"][k]["status"])
        if kind == "none":
            assert result["status"] == "consistent", seed
        for i in matched:  # vérification indépendante de chaque confirmation
            line = result["lines"][i]
            assert line["match_method"] == "reference" and line["invoice_line"]["reference"]
            assert all(c["status"] in ("ok", "partial") for c in line["checks"].values())
            q = {name: Decimal(v) for name, v in line["quantities"].items() if v is not None}
            assert q["invoiced_cumulative"] <= q["delivered"] <= q["ordered"]
        matched_by_kind[kind] = matched_by_kind.get(kind, 0) + len(matched)
    assert matched_by_kind.get("none", 0) > 0  # le jeu contient bien des cas sains confirmés


# --- Bout en bout : vrais PDF synthétiques, vraies extractions A1 / B1 -----------------------------------------

INVOICE_COLUMNS = [("Réf.", 40, 90, "l"), ("Désignation", 96, 260, "l"), ("Qté", 266, 310, "r"),
                   ("P.U. HT", 316, 380, "r"), ("Montant HT", 386, 470, "r")]


def invoice_pdf(rows, total, order_line="Votre commande N° BC-2026-0142", x_label=320, label="Total HT"):
    builder = Builder()
    builder.text("FACTURE N° F-2026-0310")
    if order_line:
        builder.text(order_line)
    builder.y += 10
    builder.table(INVOICE_COLUMNS, rows)
    builder.totals([(label, total)], x_label=x_label, x_right=470)
    return builder.bytes()


PO_PDF_ROWS = [["A-100", "Vis inox M6 x 20", "250", "0,12", "30,00"], ["B-220", "Rondelle plate", "250", "0,04", "10,00"]]
DN_HEADER = ["BON DE LIVRAISON N° BL-2026-0077", "Votre commande : BC-2026-0142"]


def po_pdf():
    return document(["BON DE COMMANDE N° BC-2026-0142"], PO_FR, PO_PDF_ROWS, totals=[("Total HT", "40,00 EUR")])


def dn_pdf(rows, header=DN_HEADER):
    return document(header, DN_FR, rows, footer=["Nombre de colis : 2"])


GOOD_INVOICE = [["A-100", "Vis inox M6 x 20", "250", "0,12", "30,00"], ["B-220", "Rondelle plate", "200", "0,04", "8,00"]]
GOOD_DN = [["A-100", "Vis inox M6 x 20", "250", "250", "0"], ["B-220", "Rondelle plate", "250", "200", "50"]]


def run_files(tmp_path, inv, po, dns):
    paths = []
    for name, data in [("f.pdf", inv), ("bc.pdf", po)] + [(f"bl{i}.pdf", d) for i, d in enumerate(dns)]:
        (tmp_path / name).write_bytes(data)
        paths.append(tmp_path / name)
    return service.preview_matching((1, paths[0]), (2, paths[1]), [(3 + i, p) for i, p in enumerate(paths[2:])])


def test_end_to_end_pdf_consistent(tmp_path):
    result = run_files(tmp_path, invoice_pdf(GOOD_INVOICE, "38,00 EUR"), po_pdf(), [dn_pdf(GOOD_DN)])
    assert result["status"] == "consistent", json.dumps(result, ensure_ascii=False)[:3000]
    assert statuses(result) == ["matched", "matched"]
    assert result["documents"][0]["order_reference"] == "BC-2026-0142"
    assert result["lines"][1]["checks"]["delivered_vs_ordered"]["status"] == "partial"
    no_approval(result)


def test_a1_spurious_total_line_never_leads_to_confirmation(tmp_path):
    # Limite A1 : un libellé de total NON reconnu (« Somme due ») placé sous la colonne Qté devient une ligne de faible
    # confiance et la facture passe « partial ». B2 ne doit alors rien confirmer.
    result = run_files(tmp_path, invoice_pdf(GOOD_INVOICE, "38,00 EUR", x_label=300, label="Somme due"), po_pdf(),
                       [dn_pdf(GOOD_DN)])
    assert result["documents"][0]["extraction_status"] == "partial"
    assert "matched" not in statuses(result) and result["status"] != "consistent"
    assert result["lines"][-1]["status"] == "unmatched"


def test_recognised_total_label_under_the_quantity_column_is_no_longer_a_line(tmp_path):
    result = run_files(tmp_path, invoice_pdf(GOOD_INVOICE, "38,00 EUR", x_label=300), po_pdf(), [dn_pdf(GOOD_DN)])
    assert result["documents"][0]["extraction_status"] == "complete"
    assert statuses(result) == ["matched", "matched"]


def test_end_to_end_pdf_overbilling_and_missing_reference(tmp_path):
    rows = [["A-100", "Vis inox M6 x 20", "250", "0,12", "30,00"], ["B-220", "Rondelle plate", "250", "0,04", "10,00"]]
    result = run_files(tmp_path, invoice_pdf(rows, "40,00 EUR"), po_pdf(), [dn_pdf(GOOD_DN)])
    assert result["status"] == "discrepancies" and statuses(result) == ["matched", "discrepancy"]
    unreferenced = run_files(tmp_path, invoice_pdf(GOOD_INVOICE, "38,00 EUR", order_line=None), po_pdf(),
                             [dn_pdf(GOOD_DN)])
    assert unreferenced["documents"][0]["link"] == "unverified" and "matched" not in statuses(unreferenced)


def test_end_to_end_two_deliveries_and_foreign_note(tmp_path):
    first = [["A-100", "Vis inox M6 x 20", "250", "150", "100"], ["B-220", "Rondelle plate", "250", "200", "50"]]
    second = [["A-100", "Vis inox M6 x 20", "250", "100", "0"]]
    header2 = ["BON DE LIVRAISON N° BL-2026-0081", "Votre commande : BC-2026-0142"]
    result = run_files(tmp_path, invoice_pdf(GOOD_INVOICE, "38,00 EUR"), po_pdf(), [dn_pdf(first), dn_pdf(second, header2)])
    # Le second bon déclare un reliquat 0 qui suppose la livraison antérieure : cumul calculé, mais pas de confirmation.
    assert result["lines"][0]["quantities"]["delivered"] == "250" and result["lines"][0]["status"] == "review"
    simple = document(header2, [("Réf.", 40, 90, "l"), ("Désignation", 96, 260, "l"), ("Qté livrée", 266, 330, "r")],
                      [["A-100", "Vis inox M6 x 20", "100"]], footer=["Nombre de colis : 1"])
    result = run_files(tmp_path, invoice_pdf(GOOD_INVOICE, "38,00 EUR"), po_pdf(), [dn_pdf(first), simple])
    assert result["lines"][0]["quantities"]["delivered"] == "250" and result["lines"][0]["status"] == "matched"
    foreign = ["BON DE LIVRAISON N° BL-2026-0099", "Votre commande : BC-2026-0999"]
    blocked = run_files(tmp_path, invoice_pdf(GOOD_INVOICE, "38,00 EUR"), po_pdf(), [dn_pdf(GOOD_DN), dn_pdf(second, foreign)])
    assert blocked["status"] == "blocked" and "matched" not in statuses(blocked)


# --- API locale -----------------------------------------------------------------------------------------------

@pytest.fixture
def local_app(isolated_app, monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "local")
    monkeypatch.setattr(settings, "ENABLE_LOCAL_INVOICE_CORRECTIONS", True)
    test_app = FastAPI()
    for router in (documents.router, line_items.router, matching.router):
        test_app.include_router(router, prefix="/api/v1")
    test_app.dependency_overrides[get_db] = app.dependency_overrides[get_db]
    return test_app


@pytest.fixture
def local(local_app):
    with TestClient(local_app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as client:
        yield client


def upload(client, content, document_type, name="doc.pdf"):
    response = client.post("/api/v1/documents/upload", files={"file": (name, content, "application/octet-stream")},
                           data={"document_type": document_type, "supplier": "Fournisseur synthétique"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def snapshot(sessions):
    with sessions() as db:
        return {table.name: copy.deepcopy(db.execute(select(table).order_by(table.c.id)).mappings().all())
                for table in (Document.__table__, Invoice.__table__, InvoiceItem.__table__,
                              ExtractionResult.__table__, InvoiceCorrection.__table__)}


@pytest.fixture
def selection(local):
    return {"invoice_document_id": upload(local, invoice_pdf(GOOD_INVOICE, "38,00 EUR"), "invoice"),
            "purchase_order_document_id": upload(local, po_pdf(), "purchase_order"),
            "delivery_note_document_ids": [upload(local, dn_pdf(GOOD_DN), "delivery_note")]}


def test_http_preview_is_read_only(local, isolated_app, selection, capsys):
    before = snapshot(isolated_app["sessions"])
    response = local.post("/api/v1/matching/preview", json=selection)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "consistent" and body["financial_approval"] is False
    assert [l["status"] for l in body["lines"]] == ["matched", "matched"]
    assert snapshot(isolated_app["sessions"]) == before
    isolated_app["getter"].assert_not_called()
    with capsys.disabled():
        excerpt = {k: body[k] for k in ("status", "requires_review", "financial_approval", "automatic_decision",
                                         "summary", "anomalies", "impossible_checks")}
        print("\nREPONSE HTTP B2", json.dumps({**excerpt, "lines[1]": body["lines"][1]}, ensure_ascii=False, indent=1))


def test_http_refuses_wrong_types_and_bad_bodies(local, selection):
    url = "/api/v1/matching/preview"
    swapped = {**selection, "invoice_document_id": selection["purchase_order_document_id"],
               "purchase_order_document_id": selection["invoice_document_id"]}
    response = local.post(url, json=swapped)
    assert response.status_code == 422 and "n'est pas une facture" in response.json()["detail"]
    assert local.post(url, json={**selection, "unit_price": "0.01"}).status_code == 422  # aucune valeur financière
    # Lot de finalisation (SM.03) : sans bon de livraison, le rapprochement à deux documents est accepté.
    two_way = local.post(url, json={**selection, "delivery_note_document_ids": []})
    assert two_way.status_code == 200 and two_way.json()["mode"] == "two_way"
    # Un bon cite pourtant la commande : la réception n'est pas tenue pour vérifiée.
    assert two_way.json()["status"] == "review_required"
    assert "delivery_note_not_selected" in {a["code"] for a in two_way.json()["anomalies"]}
    duplicate = {**selection, "delivery_note_document_ids": [selection["invoice_document_id"]]}
    assert local.post(url, json=duplicate).status_code == 422
    assert local.post(url, json={**selection, "delivery_note_document_ids": [99999]}).status_code == 404


def test_http_refuses_images(local, selection):
    from PIL import Image
    with Image.new("RGB", (60, 30), "white") as image:
        stream = io.BytesIO()
        image.save(stream, format="PNG")
    image_id = upload(local, stream.getvalue(), "delivery_note", "bl.png")
    response = local.post("/api/v1/matching/preview", json={**selection, "delivery_note_document_ids": [image_id]})
    assert response.status_code == 415


def test_http_failure_is_sanitized(local, selection, monkeypatch):
    def fail(*_args):
        raise RuntimeError("chemin interne privé")
    monkeypatch.setattr(matching.matching_source_service, "preview_matching_from_sources", fail)  # point d'entrée C1
    response = local.post("/api/v1/matching/preview", json=selection)
    assert response.status_code == 422 and response.json() == {"detail": "Impossible de calculer le rapprochement."}


def test_http_guard_refuses_non_local_requests(local_app, selection):
    url = "/api/v1/matching/preview"
    with TestClient(local_app, base_url="http://127.0.0.1", client=("10.0.0.5", 50000)) as remote:
        assert remote.post(url, json=selection).status_code == 404
    with TestClient(local_app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as proxied:
        assert proxied.post(url, json=selection, headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 404
        assert proxied.post(url, json=selection, headers={"Origin": "http://evil.example"}).status_code == 404


def test_http_guard_refuses_when_flag_disabled(local, selection, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_LOCAL_INVOICE_CORRECTIONS", False)
    assert local.post("/api/v1/matching/preview", json=selection).status_code == 404


def test_route_absent_from_default_application(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert "/api/v1/matching/preview" not in paths
    assert "/api/v1/documents/{document_id}/procurement-lines" in paths
