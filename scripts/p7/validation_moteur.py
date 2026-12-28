"""SM.CLOT.05 : validation du MOTEUR de rapprochement seul, sur données structurées de référence.

Aucune extraction, aucun PDF : les lignes sont fournies au moteur et le résultat attendu découle de la construction
du dossier. Usage (racine du dépôt) : python scripts/p7/validation_moteur.py [dossiers_par_scénario] [graine]
"""

import json
import random
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from backend.app.core import money  # noqa: E402
from backend.app.services.matching_service import match_documents, order_reference_from  # noqa: E402
from test_matching_b2 import dn_line, po_line  # noqa: E402

CURRENCIES = ("EUR", "USD", "MAD", "JPY", "KRW", "TND", "KWD", "BHD", "CHF", "GBP")


def random_word(rng):
    return "".join(rng.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(rng.randint(5, 9)))


class Case:
    def __init__(self, rng):
        self.rng = rng
        self.currency = rng.choice(CURRENCIES)
        # Prix unitaires : à la précision de la devise ou plus fins (jusqu'à 6 décimales).
        self.places = min(6, money.minor_units(self.currency) + rng.choice((0, 0, 1, 2)))
        self.step = Decimal(1).scaleb(-self.places)
        size = rng.randint(1, 12)
        self.items = [{"ref": f"{random_word(rng)[:3].upper()}-{i}{rng.randint(10, 999)}",
                       "desc": f"{random_word(rng)} {random_word(rng)} {random_word(rng)}",
                       "qty": Decimal(rng.randint(2, 500)) * 2,
                       "price": (self.step * rng.randint(2000, 900000)).quantize(self.step)} for i in range(size)]
        self.number = f"PO-{rng.randint(10**5, 10**6)}"

    def invoice_line(self, n, item, qty=None, price=None, total=None, ref="keep", desc=None):
        qty = item["qty"] if qty is None else qty
        price = item["price"] if price is None else price
        total = money.round_money(qty * price, self.currency) if total is None else total
        return {"line_number": n, "reference": item["ref"] if ref == "keep" else ref,
                "description": desc or item["desc"], "quantity": str(qty), "unit": None, "unit_price": str(price),
                "discount_percent": None, "line_total": str(total), "confidence": "high", "issues": [],
                "checks": {"arithmetic": {"status": "ok"}}, "source": {"page": 1, "rows": []}}

    def lines(self):
        return [self.invoice_line(i + 1, item) for i, item in enumerate(self.items)]

    def order(self, items=None, number=None, document_id=2, supplier=None, currency=None):
        items = self.items if items is None else items
        return {"document_id": document_id, "supplier": supplier,
                "extraction": {"status": "complete", "document_number": number or self.number,
                               "currency": currency or self.currency, "checks": [], "message": None,
                               "lines": [po_line(i + 1, x["ref"], x["desc"], str(x["qty"]), str(x["price"]))
                                         for i, x in enumerate(items)]}}

    def note(self, quantities=None, ref=None, document_id=3, number=None, items=None, kind="delivery"):
        items = self.items if items is None else items
        quantities = quantities or [x["qty"] for x in items]
        return {"document_id": document_id, "kind": kind,
                "extraction": {"status": "complete", "document_number": number or f"BL-{document_id}",
                               "purchase_order_reference": ref or self.number,
                               "lines": [dn_line(i + 1, x["ref"], x["desc"], str(q))
                                         for i, (x, q) in enumerate(zip(items, quantities)) if q]}}

    def invoice(self, lines, refs=None, currency=None, **extra):
        found = [(r, {}) for r in ([self.number] if refs is None else refs)]
        return {"document_id": 1, "order_reference": order_reference_from(found), **extra,
                "extraction": {"status": "complete", "currency": currency or self.currency, "lines": lines,
                               "checks": [], "message": None}}


def scenario(name, case):
    """(résultat du moteur, statut attendu, anomalie attendue ou None)."""
    rng, items = case.rng, case.items
    i = rng.randrange(len(items))
    target = items[i]
    lines, order, notes = case.lines(), case.order(), [case.note()]
    keywords, expected, code = {}, "consistent", None
    invoice_extra, refs, currency = {}, None, None

    def replace(**values):
        lines[i] = case.invoice_line(i + 1, target, **values)

    def quantities(value):
        return [value if j == i else x["qty"] for j, x in enumerate(items)]

    history = {(2, f"ref:{x['ref']}"): x["qty"] for x in items}
    if name == "nominal":
        pass
    elif name == "two_way":
        notes = []
    elif name == "split_delivery":
        notes = [case.note(quantities(target["qty"] / 2)),
                 case.note([target["qty"] / 2], items=[target], document_id=4)]
    elif name == "partial_delivery":
        replace(qty=target["qty"] - 1)
        notes = [case.note(quantities(target["qty"] - 1))]
    elif name in ("price_up", "price_down"):
        delta = max(case.step, money.quantum(case.currency)) * rng.randint(1, 50)
        replace(price=target["price"] + (delta if name == "price_up" else -min(delta, target["price"] / 2)))
        expected, code = "discrepancies", "unit_price_discrepancy"
    elif name == "fine_price_gap":
        replace(price=target["price"] + case.step)
        expected, code = "discrepancies", "unit_price_discrepancy"
    elif name == "amount_error":
        replace(total=money.round_money(target["qty"] * target["price"], case.currency)
                + money.quantum(case.currency) * rng.randint(2, 900))
        expected, code = "discrepancies", "amount_discrepancy"
    elif name == "above_delivered":
        notes = [case.note(quantities(target["qty"] - rng.randint(1, int(target["qty"]) - 1)))]
        expected, code = "discrepancies", "invoiced_vs_delivered_discrepancy"
    elif name == "above_ordered":
        replace(qty=target["qty"] + 3)
        notes = [case.note(quantities(target["qty"] + 3))]
        expected, code = "discrepancies", "invoiced_vs_ordered_discrepancy"
    elif name == "unordered_article":
        lines.append(case.invoice_line(len(items) + 1, {**target, "ref": "ZZZ-000", "desc": "article inconnu xyz"}))
        expected, code = "discrepancies", "invoiced_not_ordered"
    elif name == "freight":
        lines.append(case.invoice_line(len(items) + 1, {**target, "ref": None, "desc": "Frais de transport"},
                                       qty=Decimal(1)))
        expected, code = "review_required", "additional_charge"
    elif name == "wrong_order_invoice":
        refs, expected, code = [case.number + "9"], "blocked", "invoice_other_order"
    elif name == "wrong_order_note":
        notes.append(case.note(ref=case.number + "7", document_id=4))
        expected, code = "blocked", "delivery_note_other_order"
    elif name == "no_reference_on_invoice":
        refs, expected = [], "review_required"
    elif name == "double_invoicing":
        keywords["history"] = history
        expected, code = "discrepancies", "invoiced_vs_ordered_discrepancy"
    elif name == "second_half":
        keywords["history"] = {k: v / 2 for k, v in history.items()}
        lines = [case.invoice_line(j + 1, x, qty=x["qty"] / 2) for j, x in enumerate(items)]
    elif name == "other_currency":
        currency = rng.choice([c for c in CURRENCIES if c != case.currency])
        expected, code = "discrepancies", "currency_mismatch"
    elif name == "other_supplier":
        invoice_extra["supplier"] = "Alpha Industries"
        order = case.order(supplier="Omega Distribution")
        expected, code = "discrepancies", "supplier_mismatch"
    elif name == "legal_form_only":
        invoice_extra["supplier"] = "Alpha Industries SARL"
        order = case.order(supplier="ALPHA INDUSTRIES")
    elif name == "missing_note":
        notes, keywords["require_delivery"] = [], True
        expected, code = "review_required", "missing_delivery_note"
    elif name == "unselected_note":
        notes, keywords["unselected_deliveries"] = [], [3]
        expected, code = "review_required", "delivery_note_not_selected"
    elif name == "duplicate_note":
        notes = [case.note(number="BL-1"), case.note(number="BL-1", document_id=4)]
        expected, code = "review_required", "duplicate_delivery_note"
    elif name == "return_goods":
        notes.append(case.note([Decimal(1)], items=[target], document_id=4, kind="return"))
        expected, code = "discrepancies", "invoiced_vs_delivered_discrepancy"
    elif name in ("credit_ok", "credit_excess"):
        credited = Decimal(1) if name == "credit_ok" else target["qty"] + 1
        amount = money.round_money(credited * target["price"], case.currency)
        lines, notes = [case.invoice_line(1, target, qty=-credited, total=-amount)], []
        invoice_extra["kind"], keywords["history"] = "credit_note", history
        if name == "credit_excess":
            expected, code = "discrepancies", "invoiced_vs_ordered_discrepancy"
    elif name == "cancelled":
        invoice_extra["cancelled"], expected, code = True, "blocked", "document_cancelled"
    elif name == "duplicate_invoice":
        invoice_extra["duplicate_of"], expected, code = [99], "blocked", "duplicate_invoice"
    elif name in ("description_only", "plural_description", "other_material"):
        anonymous = [{**x, "ref": None} for x in items]
        order, notes = case.order(anonymous), [case.note(items=anonymous)]
        suffix = {"description_only": "", "plural_description": "s", "other_material": ""}[name]
        if name == "other_material":
            anonymous = [{**x, "desc": x["desc"] + " inox"} for x in anonymous]
            order, notes = case.order(anonymous), [case.note(items=anonymous)]
            anonymous = [{**x, "desc": x["desc"][:-4] + "zinc"} for x in anonymous]
            expected, code = "discrepancies", "invoiced_not_ordered"
        else:
            expected = "review_required"
        lines = [case.invoice_line(j + 1, x, desc=x["desc"] + suffix) for j, x in enumerate(anonymous)]
    elif name == "two_orders":
        extra = {**target, "ref": "SEC-" + target["ref"], "desc": "second " + target["desc"]}
        second = case.number + "-B"
        order = [case.order(), case.order([extra], number=second, document_id=5)]
        notes = [case.note(), case.note(items=[extra], ref=second, document_id=6)]
        lines.append(case.invoice_line(len(items) + 1, extra))
        refs = [case.number, second]
    elif name == "empty_row":
        lines.append({"line_number": 99, "reference": None, "description": None, "quantity": None, "unit": None,
                      "unit_price": None, "discount_percent": None, "line_total": None, "confidence": "low",
                      "issues": [], "source": {"page": 1, "rows": [{"text": "99"}]}})
    else:
        raise ValueError(name)
    source = case.invoice(lines, refs=refs, currency=currency, **invoice_extra)
    return match_documents(source, order, notes, **keywords), expected, code


SCENARIOS = ("nominal", "two_way", "split_delivery", "partial_delivery", "price_up", "price_down", "fine_price_gap",
             "amount_error", "above_delivered", "above_ordered", "unordered_article", "freight",
             "wrong_order_invoice", "wrong_order_note", "no_reference_on_invoice", "double_invoicing", "second_half",
             "other_currency", "other_supplier", "legal_form_only", "missing_note", "unselected_note",
             "duplicate_note", "return_goods", "credit_ok", "credit_excess", "cancelled", "duplicate_invoice",
             "description_only", "plural_description", "other_material", "two_orders", "empty_row")


def main(repetitions=100, seed=987654):
    rng = random.Random(seed)
    total = exact = codes = false_consistent = 0
    wrong = Counter()
    for _ in range(repetitions):
        for name in SCENARIOS:
            result, expected, code = scenario(name, Case(rng))
            found = {a["code"] for a in result["anomalies"]}
            total += 1
            exact += result["status"] == expected
            codes += code is None or code in found
            false_consistent += result["status"] == "consistent" and expected != "consistent"
            if result["status"] != expected or (code and code not in found):
                wrong[f"{name} : attendu {expected}, obtenu {result['status']} {sorted(found)}"] += 1
    print(json.dumps({"graine": seed, "scenarios": len(SCENARIOS), "dossiers": total, "statut_exact": exact,
                      "anomalie_attendue": codes, "faux_coherents": false_consistent,
                      "ecarts": dict(wrong.most_common(20))}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(*[int(v) for v in sys.argv[1:]])
