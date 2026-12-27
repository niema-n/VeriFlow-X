"""DOC.15 — ventilation de la TVA par taux : valeurs imprimées comparées en Decimal, aucune correction."""

from backend.app.services.vat_breakdown_service import breakdown

TOTALS = {"subtotal_ht": "1500.00", "vat_amount": "250.00", "total_ttc": "1750.00"}
TWO = ["Base HT 20 % : 1 000,00 EUR", "TVA 20 % : 200,00 EUR", "Base HT 10 % : 500,00 EUR", "TVA 10 % : 50,00 EUR"]


def test_two_rates_with_bases_and_with_a_summary_table():
    for lines in (TWO, ["Taux   Base HT   Montant TVA", "20 %   1 000,00   200,00", "10 %   500,00   50,00"],
                  ["TVA 20 % sur 1 000,00 : 200,00", "VAT 10% on 500.00: 50.00"]):
        result = breakdown(lines, **TOTALS)
        assert result["status"] == "ok" and result["computed_vat_total"] == "250.00"
        assert [(r["rate"], r["base"], r["vat"], r["base_source"]) for r in result["rates"]] == [
            ("10", "500.00", "50.00", "printed"), ("20", "1000.00", "200.00", "printed")]
        assert [c["ok"] for c in result["checks"]] == [True, True, True]


def test_a_wrong_rate_and_a_wrong_total_are_reported_with_their_gap():
    wrong = breakdown([*TWO[:3], "TVA 10 % : 60,00 EUR"], subtotal_ht="1500.00", vat_amount="260.00", total_ttc="1760.00")
    assert wrong["status"] == "mismatch" and wrong["rates"][0] == {
        "rate": "10", "base": "500.00", "base_source": "printed", "vat": "60.00", "expected_vat": "50.00", "gap": "10.00",
        "status": "mismatch"}
    total = breakdown(TWO, subtotal_ht="1500.00", vat_amount="250.00", total_ttc="1800.00")
    assert total["status"] == "mismatch" and total["checks"][-1] == {
        "label": "HT − remise + TVA + frais = TTC", "printed": "1800.00", "computed": "1750.00", "gap": "50.00", "ok": False}


def test_exemption_discount_fees_and_rounding():
    exempt = breakdown(["TVA 20 % sur 1 000,00 : 200,00", "Montant exonéré : 200,00"], subtotal_ht="1200.00",
                       vat_amount="200.00", total_ttc="1400.00")
    assert exempt["status"] == "ok" and exempt["exempt_base"] == "200.00"
    discount = breakdown(["Remise : -100,00", "TVA 20 % : 180,00", "Frais de port : 10,00"], subtotal_ht="1000.00",
                         vat_amount="180.00", total_ttc="1090.00")
    assert discount["status"] == "ok" and discount["rates"][0]["base"] == "900.00"
    assert discount["rates"][0]["base_source"] == "computed"  # calculée, jamais présentée comme imprimée
    assert breakdown(["TVA 20 % : 6,69"], subtotal_ht="33.43", vat_amount="6.69", total_ttc="40.12")["status"] == "ok"
    assert breakdown(["TVA 20 % : 6,80"], subtotal_ht="33.43", vat_amount="6.80", total_ttc="40.23")["status"] == "mismatch"


def test_nothing_is_concluded_from_ambiguous_or_missing_lines():
    two_values = breakdown(["TVA 20 % : 200,00", "TVA 20 % : 210,00"], **TOTALS)
    assert two_values["status"] == "partial" and two_values["rates"][0]["status"] == "incomplete"
    assert two_values["computed_vat_total"] is None and two_values["checks"] == []
    assert breakdown(["TVA 20 % : 200,00", "TVA 10 % : 50,00"], **TOTALS)["status"] == "partial"  # bases absentes
    assert breakdown(["Total TTC : 1 750,00", "Vis 10 1,50 15,00"], **TOTALS) is None


def test_side_by_side_columns_are_read_in_either_order():
    for lines in (["Base HT 20 % : 1 000,00 EUR   TVA 20 % : 200,00 EUR", "Base HT 10 % : 500,00 EUR   TVA 10 % : 50,00 EUR"],
                  ["TVA 20 % : 200,00   Base HT 20 % : 1 000,00", "TVA 10 % : 50,00   Base HT 10 % : 500,00"]):
        result = breakdown(lines, **TOTALS)
        assert result["status"] == "ok", lines
        assert [(r["base"], r["vat"]) for r in result["rates"]] == [("500.00", "50.00"), ("1000.00", "200.00")]
