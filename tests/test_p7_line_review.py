"""P7.B2.2 : revue humaine des lignes, contrôles, historique, droits, protection et rapprochement."""

from decimal import Decimal

import pymupdf

from backend.app.models.invoice import Invoice
from backend.app.security import rbac
from backend.app.services import line_review_service as reviews
from backend.app.services import matching_source_service as sources
from tests.test_p7_extraction import BASE, p7, upload  # noqa: F401

ROWS = [("Vis M8", "10", "1.50", "15.00"), ("Ecrou M8", "10", "0.50", "5.00")]


def table_pdf(amounts=("15.00", "5.00"), subtotal="20.00"):
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        for index, text in enumerate(["Fournisseur : Comptoir Essai", "Numero de facture : LG-100",
                                      "Date de facture : 14/03/2026"]):
            page.insert_text((50, 60 + 20 * index), text)
        for x, header in zip((50, 300, 380, 470), ("Designation", "Quantite", "Prix HT", "Total HT")):
            page.insert_text((x, 150), header)
        for index, (label, quantity, price, _) in enumerate(ROWS):
            for x, text in zip((50, 300, 380, 470), (label, quantity, price, amounts[index])):
                page.insert_text((x, 175 + 20 * index), text)
        for index, text in enumerate([f"Total HT : {subtotal} EUR", "TVA (20 %) : 4.00 EUR", "Total TTC : 24.00 EUR"]):
            page.insert_text((50, 260 + 20 * index), text)
        return pdf.tobytes()


def opened(client, content=None):
    identifier = upload(client, content or table_pdf())
    assert client.post(f"{BASE}/{identifier}/analyze-and-save").status_code == 200
    response = client.post(f"{BASE}/{identifier}/line-review")
    assert response.status_code == 200, response.text
    return identifier, response.json()


def url(identifier, suffix=""):
    return f"{BASE}/{identifier}/line-review{suffix}"


def correct(client, identifier, line, version, **changes):
    return client.patch(url(identifier, f"/lines/{line}"),
                        json={"changes": changes, "reason": "relu sur la pièce", "expected_version": version})


def test_review_keeps_originals_evidence_and_history(client, p7):
    identifier, review = opened(client)
    assert [line["description"] for line in review["lines"]] == ["Vis M8", "Ecrou M8"]
    cell = review["lines"][0]["cells"]["quantity"]
    assert cell["text"] == "10" and len(cell["area"]) == 4 and all(0 <= v <= 1 for v in cell["area"])
    assert review["controls"]["admissible"] and review["history"][0]["action"] == "created"
    changed = correct(client, identifier, 1, 1, quantity="12").json()
    line = changed["lines"][0]
    assert line["quantity"] == "12" and line["original"]["quantity"] == "10" and line["check"] == "mismatch"
    assert not changed["controls"]["admissible"] and changed["version"] == 2
    event = changed["history"][-1]
    assert (event["field"], event["old"], event["new"], event["reason"]) == ("quantity", "10", "12", "relu sur la pièce")


def test_stale_version_invalid_value_and_unknown_field_are_refused(client, p7):
    identifier, _ = opened(client)
    assert correct(client, identifier, 1, 1, unit="pce").status_code == 200
    assert correct(client, identifier, 1, 1, unit="kg").status_code == 409
    assert correct(client, identifier, 1, 2, quantity="-3").status_code == 422
    assert correct(client, identifier, 1, 2, line_number="9").status_code == 422
    assert correct(client, identifier, 9, 2, unit="kg").status_code == 404


def test_validation_needs_consistent_lines_then_locks_them(client, p7):
    identifier, _ = opened(client)
    correct(client, identifier, 1, 1, quantity="12")
    refused = client.post(url(identifier, "/validate"), json={"expected_version": 2})
    assert refused.status_code == 409 and "Ligne 1" in refused.json()["detail"]
    correct(client, identifier, 1, 2, quantity="10")
    validated = client.post(url(identifier, "/validate"), json={"expected_version": 3}).json()
    assert validated["status"] == "validated"
    assert correct(client, identifier, 1, 4, unit="kg").status_code == 409
    reopened = client.post(url(identifier, "/reopen"), json={"expected_version": 4, "reason": "erreur"}).json()
    assert reopened["status"] == "draft"


def test_missed_line_can_be_added_and_a_wrong_one_excluded(client, p7):
    identifier, _ = opened(client)
    added = client.post(url(identifier, "/lines"), json={
        "values": {"description": "Port", "quantity": "1", "unit_price": "0", "line_total": "0"},
        "reason": "ligne manquée", "expected_version": 1}).json()
    assert added["lines"][-1]["added"] and added["lines"][-1]["cells"] == {} and added["lines"][-1]["original"] is None
    excluded = correct(client, identifier, 3, 2, excluded=True).json()
    assert excluded["lines"][-1]["excluded"] and excluded["controls"]["admissible"]


def test_reopening_and_reanalysis_never_overwrite_corrections(client, p7):
    identifier, _ = opened(client)
    correct(client, identifier, 1, 1, description="Vis inox M8")
    assert client.post(url(identifier)).json()["lines"][0]["description"] == "Vis inox M8"
    client.post(f"{BASE}/{identifier}/analyze-and-save")
    assert client.get(url(identifier)).json()["lines"][0]["description"] == "Vis inox M8"


def test_matching_only_uses_validated_and_consistent_lines(client, p7, isolated_app):
    identifier, _ = opened(client)
    with isolated_app["sessions"]() as db:
        assert "non validées" in reviews.matching_lines(db, identifier)["blocking"]
    client.post(url(identifier, "/validate"), json={"expected_version": 1})
    with isolated_app["sessions"]() as db:
        usable = reviews.matching_lines(db, identifier)
        assert usable["blocking"] is None and len(usable["lines"]) == 2
        snapshot = sources.take_snapshot(db, identifier)
        built = sources.build_invoice_input(identifier, snapshot, None, None, stable=True, files_unchanged=True,
                                            reviewed=usable)
        assert built["source"]["provenance"] == sources.REVIEWED and not built["source"]["blocking"]
        assert built["extraction"]["lines"][0]["quantity"] is not None
        blocked = sources.build_invoice_input(identifier, snapshot, None, None, stable=True, files_unchanged=True,
                                              reviewed={"lines": None, "blocking": "bloqué"})
        assert blocked["source"]["blocking"] == ["bloqué"] and blocked["extraction"]["lines"] == []
        db.query(Invoice).filter_by(document_id=identifier).one().subtotal_ht = Decimal("99.00")
        db.commit()
        assert "incohérentes" in reviews.matching_lines(db, identifier)["blocking"]


def test_without_a_review_matching_is_unchanged(client, isolated_app):
    identifier = upload(client, table_pdf())
    with isolated_app["sessions"]() as db:
        assert reviews.matching_lines(db, identifier) is None
    assert client.get(url(identifier)).json() == {"document_id": identifier, "exists": False}


def test_line_review_permissions():
    for method, path, permission in (
            ("GET", "/documents/1/line-review", "documents:read"), ("POST", "/documents/1/line-review", "invoices:correct"),
            ("PATCH", "/documents/1/line-review/lines/2", "invoices:correct"),
            ("POST", "/documents/1/line-review/validate", "lines:validate")):
        assert rbac.classify(method, path)[1] == permission
    assert not rbac.allowed("auditor", "invoices:correct") and not rbac.allowed("operator", "lines:validate")
    assert rbac.allowed("validator", "lines:validate")


def test_totals_labels_under_the_quantity_column_are_not_line_items(tmp_path):
    from backend.app.services.line_item_extraction_service import extract_line_items

    with pymupdf.open() as pdf:
        page = pdf.new_page()
        for x, header in zip((60, 330, 420, 500), ("Designation", "Qte", "PU HT", "Montant HT")):
            page.insert_text((x, 150), header)
        for x, text in zip((60, 340, 420, 510), ("Vis M8", "10", "1.50", "15.00")):
            page.insert_text((x, 175), text)
        for y, label, value in ((215, "Total HT", "15.00 EUR"), (235, "TVA 20 %", "3.00 EUR"), (255, "Total TTC", "18.00 EUR")):
            page.insert_text((330, y), label)
            page.insert_text((500, y), value)
        path = tmp_path / "totaux.pdf"
        pdf.save(path)
    result = extract_line_items(path)
    assert [line["description"] for line in result["lines"]] == ["Vis M8"]
    assert result["totals"]["document_subtotal_ht"] == "15.00"


def test_a_human_correction_closes_the_anomaly_but_keeps_its_history(client, p7, isolated_app):
    identifier = upload(client, table_pdf(subtotal="21.00"))
    assert client.post(f"{BASE}/{identifier}/analyze-and-save").status_code == 200
    from backend.app.services.export_service import build_records

    with isolated_app["sessions"]() as db:
        before = build_records(db)[0]
    assert any("HT + TVA" in item for item in before["open_anomalies"])
    with isolated_app["sessions"]() as db:
        from backend.app.schemas.invoice_correction import InvoiceCorrectionRequest
        from backend.app.services.invoice_correction_service import correct_invoice

        correct_invoice(db, before["invoice_id"], InvoiceCorrectionRequest(
            field_name="subtotal_ht", new_value="20.00", reason="relu sur la pièce"))
    with isolated_app["sessions"]() as db:
        after = build_records(db)[0]
    assert not any("HT + TVA" in item for item in after["open_anomalies"])
    assert after["anomalies"] == before["anomalies"]
