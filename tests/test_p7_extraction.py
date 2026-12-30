"""P7 — régressions structurelles du moteur d'extraction. Valeurs volontairement différentes des cas signalés :
les règles testées ne dépendent d'aucun fournisseur, identifiant, montant ou gabarit."""

from decimal import Decimal

import pymupdf
import pytest

from backend.app.core.config import settings
from backend.app.services import document_analysis_service as analysis
from backend.app.services import document_representation as representation
from backend.app.services import ocr_engine_service, ocr_table_service
from backend.app.services import structured_extraction_service as structured

BASE = "/api/v1/documents"


def page_of(rows, conf=None, method="tesseract"):
    """rows : liste de lignes ; chaque ligne = liste de (x, texte). Mots séparés par une espace typographique."""
    tokens = []
    for index, row in enumerate(rows):
        y = 40 + 30 * index
        for x, text in row:
            for word in text.split():
                width = 7 * len(word)
                tokens.append(representation.token(word, (x, y, x + width, y + 14), conf))
                x += width + 4
    return representation._page(1, 800, 1100, method, tokens)


def fields_of(rows, *, conf=None, **options):
    page = page_of(rows, conf)
    return analysis.analyze_fields([page], representation.page_text(page), ocr_used=conf is not None, **options)


TABLE = [[(40, "Fournisseur : Comptoir Essai")], [(40, "Client : Atelier Exemple")],
         [(40, "Numéro de facture : ZX-4471-B")], [(40, "Date de facture : 14/03/2026")],
         [(40, "Désignation"), (330, "Quantité"), (480, "Prix HT"), (640, "Total HT")],
         [(40, "Article de démonstration"), (330, "3"), (480, "40.00 EUR"), (640, "120.00 EUR")],
         [(40, "Total HT : 120.00 EUR")], [(40, "TVA (20 %) : 24.00 EUR")], [(40, "Total TTC : 144.00 EUR")]]


def test_table_column_header_is_not_a_summary_label():
    fields = fields_of(TABLE)
    assert (fields["subtotal_ht"], fields["vat_amount"], fields["total_ttc"]) == ("120.00", "24.00", "144.00")
    assert fields["amounts_consistent"] is True and fields["warnings"] == []


def test_quantity_column_is_not_merged_into_the_amount():
    assert not any("mal reconnu" in warning for warning in fields_of(TABLE)["warnings"])


def test_printed_inconsistency_is_reported_and_values_are_kept_as_printed():
    fields = fields_of(TABLE[:-1] + [[(40, "Total TTC : 150.00 EUR")]])
    assert fields["total_ttc"] == "150.00" and fields["amounts_consistent"] is False
    assert any("Incohérence" in warning for warning in fields["warnings"])
    assert fields["requires_review"] is True


@pytest.mark.parametrize("rows", [
    # libellés sans « : », valeurs en colonne
    [[(40, "Fournisseur"), (300, "Comptoir Essai")], [(40, "Client"), (300, "Atelier Exemple")],
     [(40, "Numéro de facture"), (300, "ZX-4471-B")], [(40, "Date de facture"), (300, "14/03/2026")]],
    # plusieurs champs sur une même ligne
    [[(40, "Fournisseur Comptoir Essai Client Atelier Exemple")],
     [(40, "Numéro de facture ZX-4471-B Date de facture 14/03/2026")]],
    # valeurs sous leurs libellés
    [[(40, "Fournisseur"), (420, "Client")], [(40, "Comptoir Essai"), (420, "Atelier Exemple")],
     [(40, "Facture n°"), (420, "Date")], [(40, "ZX-4471-B"), (420, "14/03/2026")]],
])
def test_header_fields_in_varied_layouts(rows):
    fields = fields_of(rows)
    assert (fields["supplier"], fields["customer"], fields["invoice_number"], fields["invoice_date"]) == \
        ("Comptoir Essai", "Atelier Exemple", "ZX-4471-B", "2026-03-14")


def test_purchase_order_and_customer_numbers_are_never_the_invoice_number():
    fields = fields_of([[(40, "N° client : CL-9931")], [(40, "Bon de commande : PO-1200")],
                        [(40, "Supplier Inv No: SI-77")]])
    assert fields["invoice_number"] is None and fields["supplier"] is None


def test_french_apostrophe_invoice_label_is_recognized():
    fields = fields_of([[(40, "N' facture : QA-5531")], [(40, "Date de facture : 14/03/2026")]])
    assert fields["invoice_number"] == "QA-5531"


def test_confusable_total_is_normalized_only_with_independent_printed_amounts_and_lines():
    seen = {
        "credit_note": False,
        "number_style": "fr",
        "rates": [Decimal("20")],
        "observations": [{"field": "total_ttc", "value": None, "raw": "3 00O,00 MAD",
                          "strength": 3, "label": "Total TTC", "value_confidence": 0.654}],
    }
    values = {"subtotal_ht": "2500.00", "vat_amount": "500.00"}
    evidence = {
        "subtotal_ht": {"source": "layout", "field": "subtotal_ht", "label": "Total HT",
                        "value": "2500.00", "raw": "2 500,00 MAD", "value_confidence": 0.924},
        "vat_amount": {"source": "layout", "field": "vat_amount", "label": "TVA (20 %)",
                       "value": "500.00", "raw": "500,00 MAD", "value_confidence": 0.928},
    }
    table = {"lines": [{"confidence": "high", "ocr_confidence": 0.947, "line_total": "900.00"},
                       {"confidence": "high", "ocr_confidence": 0.810, "line_total": "350.00"},
                       {"confidence": "high", "ocr_confidence": 0.858, "line_total": "1250.00"}]}
    corrected = analysis._corroborated_confusable_total(seen, values, evidence, table, "MAD")
    assert corrected[0] == "3000.00"
    assert corrected[1]["normalization"] == {"kind": "ocr_confusable_O_to_0", "raw": "3 00O,00 MAD",
                                             "normalized": "3000,00"}
    table["lines"][0]["line_total"] = "901.00"
    assert analysis._corroborated_confusable_total(seen, values, evidence, table, "MAD") is None


def test_conflicting_values_abstain():
    fields = fields_of([[(40, "Total TTC : 120.00 EUR")], [(40, "Total TTC : 125.00 EUR")]])
    assert fields["total_ttc"] is None
    assert fields["explanations"]["total_ttc"]


def test_payable_amount_is_not_the_total_when_a_deposit_is_deducted():
    fields = fields_of([[(40, "Sous-total : 100.00 EUR")], [(40, "TVA : 20.00 EUR")], [(40, "Total : 120.00 EUR")],
                        [(40, "Acompte : 50.00 EUR")], [(40, "Net à payer : 70.00 EUR")]])
    assert fields["total_ttc"] == "120.00"


def test_multiple_vat_rates_without_printed_total_abstain():
    fields = fields_of([[(40, "Total HT : 100.00 EUR")], [(40, "TVA 20 % : 10.00 EUR")],
                        [(40, "TVA 10 % : 5.00 EUR")], [(40, "Total TTC : 115.00 EUR")]])
    assert fields["vat_amount"] is None and fields["controls"]["vat_rates"] == ["10", "20"]


def test_equality_alone_does_not_validate_ocr_amounts_that_contradict_the_printed_rate():
    fields = fields_of([[(40, "Total HT : 100.00 EUR")], [(40, "TVA (20 %) : 30.00 EUR")],
                        [(40, "Total TTC : 130.00 EUR")]], conf=0.95)
    assert (fields["subtotal_ht"], fields["vat_amount"], fields["total_ttc"]) == (None, None, None)


def test_low_confidence_identifier_is_withheld_unless_confirmed_by_a_second_engine():
    rows = [[(40, "Invoice number: QA-5531")], [(40, "Invoice date: 2026-03-14")]]
    assert fields_of(rows, conf=0.62)["invoice_number"] is None
    assert fields_of(rows, conf=0.95)["invoice_number"] == "QA-5531"
    assert fields_of(rows, conf=0.62, identifier_confirmed=("QA-5531",))["invoice_number"] == "QA-5531"


def test_disagreeing_engines_abstain_and_complementary_ones_complete():
    rows = [[(40, "Invoice number: QA-5531")], [(40, "Invoice date: 2026-03-14")]]
    first = fields_of(rows, conf=0.95)
    second = fields_of([[(40, "Invoice number: QA-5537")], [(40, "Invoice date: 2026-03-14")],
                        [(40, "Customer: Atelier Exemple")]], conf=0.95)
    merged = analysis.merge_passes(first, second)
    assert merged["invoice_number"] is None
    assert merged["verification"]["fields"]["invoice_number"]["reasons"] == ["ocr_engines_disagree"]
    assert merged["customer"] == "Atelier Exemple" and merged["invoice_date"] == "2026-03-14"


def test_credit_note_does_not_take_the_original_invoice_number():
    fields = fields_of([[(40, "CREDIT NOTE")], [(40, "Credit Note No: CN-0042")], [(40, "Invoice No: FA-9001")]])
    assert fields["invoice_number"] == "CN-0042" and fields["controls"]["credit_note"] is True
    assert any("Avoir" in warning for warning in fields["warnings"])


def test_non_invoice_text_yields_no_invented_values():
    fields = fields_of([[(40, "Objet : changement d'horaires")],
                        [(40, "Un total de 12 agents assurera la permanence.")]])
    assert all(fields[name] is None for name in ("invoice_number", "invoice_date", "total_ttc", "currency"))


@pytest.mark.parametrize("text,style,expected", [
    ("1 234,50 €", "fr", "1234.50"), ("1.234,50 MAD", "fr", "1234.50"), ("USD 1,234.50", "en", "1234.50"),
    ("(20 %) 96.00 EUR", "en", "96.00"), ("(125.00)", "en", "-125.00"), ("1,234", "unknown", None),
    ("2 4S0 EUR", "fr", None), ("12 x 40.00", "en", None),
])
def test_money_parsing(text, style, expected):
    assert structured.parse_money(text, style) == expected


def test_ocr_lines_are_qualified_only_when_confident_and_reconciled():
    rows = TABLE[4:7]
    good = ocr_table_service.preview_lines([page_of(rows, conf=0.95)], "120.00")
    assert good["status"] == "qualified" and good["lines"][0]["qualified"] is True
    assert good["qualification"]["usable_for_matching"] is False and good["persisted"] is False
    for doubtful in (ocr_table_service.preview_lines([page_of(rows, conf=0.3)], "120.00"),
                     ocr_table_service.preview_lines([page_of(rows, conf=0.95)], "999.00")):
        assert doubtful["status"] == "review_required"
        assert not any(line["qualified"] for line in doubtful["lines"])


def invoice_pdf(total="144.00"):
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        for index, row in enumerate(["Fournisseur : Comptoir Essai", "Client : Atelier Exemple",
                                     "Numero de facture : ZX-4471-B", "Date de facture : 14/03/2026",
                                     "Total HT : 120.00 EUR", "TVA (20 %) : 24.00 EUR", f"Total TTC : {total} EUR"]):
            page.insert_text((50, 80 + 24 * index), row)
        return pdf.tobytes()


def upload(client, content, name="facture.pdf", mime="application/pdf"):
    response = client.post(f"{BASE}/upload", files={"file": (name, content, mime)},
                           data={"document_type": "invoice", "supplier": "Comptoir Essai"})
    assert response.status_code == 201
    return response.json()["id"]


@pytest.fixture
def p7(monkeypatch):
    monkeypatch.setattr(settings, "DOCUMENT_ENGINE", "p7")


def test_api_returns_evidence_and_does_not_reread_on_consultation(client, p7, monkeypatch, isolated_app):
    identifier = upload(client, invoice_pdf())
    first = client.get(f"{BASE}/{identifier}/fields")
    assert first.status_code == 200
    body = first.json()
    assert body["fields"]["total_ttc"] == "144.00" and body["extraction"]["pages"][0]["method"] == "pymupdf"
    assert body["fields"]["evidence"]["total_ttc"]["label"] == "Total TTC"
    assert list((isolated_app["storage"] / ".analyse").glob("*.json"))

    def forbidden(_path):
        raise AssertionError("relecture inattendue")

    monkeypatch.setattr(analysis, "analyze", forbidden)
    assert client.get(f"{BASE}/{identifier}/fields").json()["fields"] == body["fields"]
    isolated_app["getter"].assert_not_called()


def test_api_reanalysis_never_overwrites_a_human_correction(client, p7, isolated_app):
    from backend.app.models.invoice import Invoice
    from backend.app.models.invoice_correction import InvoiceCorrection

    identifier = upload(client, invoice_pdf())
    saved = client.post(f"{BASE}/{identifier}/analyze-and-save")
    assert saved.status_code == 200 and saved.json()["total_ttc"] == "144.00"
    with isolated_app["sessions"]() as db:
        invoice = db.get(Invoice, saved.json()["invoice_id"])
        invoice.total_ttc = Decimal("145.00")
        db.add(InvoiceCorrection(invoice_id=invoice.id, field_name="total_ttc", old_value="144.00",
                                 new_value="145.00", reason="vérifié sur le document"))
        db.commit()
    assert client.post(f"{BASE}/{identifier}/analyze-and-save").status_code == 409
    assert client.get(f"{BASE}/{identifier}/saved-fields").json()["total_ttc"] in ("145.00", "145")


def test_unreadable_document_returns_the_same_safe_error(client, p7):
    identifier = upload(client, invoice_pdf())
    stored = client.get(f"{BASE}/{identifier}").json()["filename"]
    from backend.app.api.routes import documents

    (documents.UPLOAD_DIR / stored).write_bytes(b"%PDF-1.7 corrompu")
    response = client.get(f"{BASE}/{identifier}/fields")
    assert response.status_code == 422 and "Traceback" not in response.text


def test_scanned_page_uses_the_primary_engine_then_records_provenance(tmp_path, monkeypatch):
    calls = []
    page = page_of(TABLE, conf=0.96)

    def fake_tesseract(image, number, **_):
        calls.append(number)
        return {**page, "number": number, "engine_version": "tesseract 5 (test)"}

    monkeypatch.setattr(representation, "tesseract_page", fake_tesseract)
    monkeypatch.setattr(ocr_engine_service, "tesseract_version", lambda: "tesseract 5 (test)")
    monkeypatch.setenv("OCR_ENGINE_POLICY", "hybrid")
    path = tmp_path / "scan.png"
    from PIL import Image

    Image.new("RGB", (400, 500), "white").save(path)
    result = analysis.analyze(path)
    assert calls == [1]  # lecture suffisante : aucun second moteur
    assert result["extraction"]["pages"][0]["ocr_engine"] == "tesseract"
    assert result["extraction"]["pages"][0]["ocr_engine_reason"] == "primary_engine"
    assert result["fields"]["total_ttc"] == "144.00" and result["table"]["status"] == "qualified"


def test_ocr_split_date_is_seen_as_a_date():
    line = [{"text": "23/09", "box": [0, 0, 50, 20], "conf": 0.9}, {"text": "/2025", "box": [55, 0, 100, 20], "conf": 0.9}]
    assert representation.line_text(line) == "23/09/2025"


def test_party_reduced_to_legal_form_is_withheld_and_single_currency_symbol_is_weak():
    seen = {"observations": [], "credit_note": False, "rates": []}
    values, _, reasons = analysis._merge_sources(seen, {"supplier": "(Pty) Ltd", "customer": None})
    assert values["supplier"] is None and reasons["supplier"] == "party_legal_form_only"
    assert analysis._single_symbol("GBP", "Total £ 12.00")
    assert not analysis._single_symbol("EUR", "12,00 €\n2,40 €")
    assert not analysis._single_symbol("EUR", "Montant 12,00 EUR")


def test_guard_labels_are_never_shown_as_printed_evidence():
    facture = page_of([[(40, "Numéro de facture : FAC-2026-004512")], [(40, "Date de facture : 14/03/2026")]], method="pymupdf")
    result = analysis.analyze_fields([facture], representation.page_text(facture), ocr_used=False)
    assert result["invoice_number"] == "FAC-2026-004512"
    assert "Invoice No" not in str(result["verification"]) + str(result["evidence"])
    assert result["evidence"]["invoice_number"]["raw"] == "FAC-2026-004512"


def test_a_qualifier_between_label_and_value_belongs_to_the_label():
    result = fields_of([[(40, "FACTURE")], [(40, "Fournisseur agréé : Comptoir Essai")], [(40, "Client facturé : Atelier Exemple")],
                        [(40, "Numéro de facture : ZX-4471-B")], [(40, "Date comptable : 14/03/2026")],
                        [(40, "Total HT : 120.00 EUR")], [(40, "TVA collectée (20 %) : 24.00 EUR")], [(40, "Total TTC : 144.00 EUR")]])
    assert (result["supplier"], result["customer"], result["invoice_date"], result["vat_amount"]) == (
        "Comptoir Essai", "Atelier Exemple", "2026-03-14", "24.00")


def test_due_date_is_still_not_the_invoice_date():
    result = fields_of([[(40, "FACTURE")], [(40, "Date limite de paiement : 30/04/2026")], [(40, "Total TTC : 144.00 EUR")]])
    assert result["invoice_date"] is None


def test_bare_number_is_used_only_under_an_invoice_title_and_without_explicit_label():
    bare = [[(40, "N° F-0042")], [(40, "Total TTC : 144.00 EUR")]]
    assert fields_of([[(40, "FACTURE")], *bare])["invoice_number"] == "F-0042"
    assert fields_of([[(40, "BON DE COMMANDE")], *bare])["invoice_number"] is None
    explicit = fields_of([[(40, "FACTURE")], [(40, "Numéro de facture : ZX-1-A")], *bare])
    assert explicit["invoice_number"] == "ZX-1-A"
    assert fields_of([[(40, "FACTURE")], [(40, "N° TVA FR123456")]])["invoice_number"] is None


def test_a_name_starting_with_a_label_word_stays_whole_and_a_lone_qualifier_is_not_a_name():
    result = fields_of([[(40, "FACTURE")], [(40, "Destinataire : Client Services Atlas")]])
    assert result["customer"] == "Client Services Atlas"
    assert structured._party("fictif") is None and structured._party("agree Comptoir Essai") is None


def test_a_letter_without_invoice_content_does_not_assert_a_supplier():
    result = fields_of([[(40, "Fournisseur : Comptoir Essai")], [(40, "Madame, Monsieur, veuillez trouver nos conditions.")]])
    assert result["supplier"] is None
    assert result["verification"]["fields"]["supplier"]["reasons"] == ["no_invoice_content"]
