"""ANO.FIN.06 : qualification sur un corpus écrit après le gel (voir docs/v3/ANO-gel-qualification.md).

Usage (racine du dépôt) : python scripts/anomalies/qualification.py
SQLite en mémoire et PDF temporaires : aucune base ni aucun document réel.
"""

import json
import random
import sys
import tempfile
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from backend.app.core import money  # noqa: E402
from backend.app.db.database import Base  # noqa: E402
from backend.app.models import Anomaly, Document, ExtractionResult, Invoice, InvoiceItem  # noqa: E402
from backend.app.services import anomaly_center_service as center  # noqa: E402
from backend.app.services import anomaly_detection  # noqa: E402
from test_procurement_extraction import DN_FR, PO_FR, document  # noqa: E402

SEED = 30250117
SUPPLIERS = ["Verreries du Cap", "Oakridge Hydraulics Ltd", "Menuiserie Lagrange SARL", "Pallas Imaging GmbH",
             "Coopérative Argan d'Or", "Northfield Couriers", "Imprimerie Saint-Roch", "Delta Cryogenics Inc",
             "Fonderie Marchetti SpA", "Quartz Analytics BV", "Teintures Belkacem", "Harbour Timber Co"]
CURRENCIES = ["EUR", "USD", "MAD", "JPY", "TND", "KWD", "CHF", "SEK", "AED", "KRW"]


class Build:
    def __init__(self, folder: Path):
        self.rng, self.folder = random.Random(SEED), folder
        self.rows, self.files, self.next = [], {}, 0
        self.healthy: set[int] = set()
        self.expected: list[tuple[set[int], str]] = []

    def new_id(self):
        self.next += 1
        return self.next

    def amounts(self, currency):
        step = money.quantum(currency)
        base = step * self.rng.randint(5000, 4_000_000)
        tax = money.round_money(base * self.rng.choice((Decimal("0"), Decimal("0.055"), Decimal("0.19"))), currency)
        return base, tax, base + tax

    def invoice(self, supplier, number, day, currency=None, values=None, entered=None, items=()):
        currency = currency or self.rng.choice(CURRENCIES)
        base, tax, total = values or self.amounts(currency)
        identifier = self.new_id()
        self.rows.append(Document(id=identifier, filename=f"{identifier}.pdf", document_type="invoice",
                                  supplier=entered or supplier or "?"))
        self.rows.append(Invoice(id=identifier, document_id=identifier, invoice_number=number, invoice_date=day,
                                 supplier_name=supplier, customer_name="Acheteur", subtotal_ht=base, vat_amount=tax,
                                 total_ttc=total, currency=currency, validation_status="pending",
                                 requires_review=False))
        self.rows.append(ExtractionResult(id=identifier, document_id=identifier, extraction_method="native",
                                          warnings=[], extracted_fields={}))
        for position, (quantity, price, line) in enumerate(items, 1):
            self.rows.append(InvoiceItem(id=identifier * 100 + position, invoice_id=identifier, line_number=position,
                                         quantity=quantity, unit_price=price, line_total=line, description="Article",
                                         confidence="high", extraction_version="q", source={}))
        return identifier

    def pdf(self, kind, content):
        identifier = self.new_id()
        name = f"{identifier}.pdf"
        (self.folder / name).write_bytes(content)
        self.rows.append(Document(id=identifier, filename=name, document_type=kind, supplier="Saisi à l'import"))
        return identifier

    def order(self, supplier, number, quantity="40", price="7,50", total="300,00"):
        return self.pdf("purchase_order", document(
            [f"BON DE COMMANDE N° {number}", f"Fournisseur : {supplier}"], PO_FR,
            [["QZ-7", "Flacon ambre 250 ml", quantity, price, total]], totals=[("Total HT", f"{total} EUR")]))

    def note(self, supplier, number, order_number, quantity="20", footer="Nombre de colis : 2"):
        return self.pdf("delivery_note", document(
            [f"BON DE LIVRAISON N° {number}", f"Votre commande : {order_number}", f"Fournisseur : {supplier}"], DN_FR,
            [["QZ-7", "Flacon ambre 250 ml", "40", quantity, "20"]], footer=[footer]))

    def healthy_cases(self):
        rng = self.rng
        for index, supplier in enumerate(SUPPLIERS):
            for month in range(1, 13):  # abonnement : même montant chaque mois, numéros annualisés
                self.healthy.add(self.invoice(supplier, f"{2025}/{month:04d}", date(2025, month, 3), "EUR",
                                              (Decimal("80.00"), Decimal("15.20"), Decimal("95.20"))))
            for sequence in range(1, 16):
                day = date(2026, 1, 1) + timedelta(days=sequence * 7)
                self.healthy.add(self.invoice(supplier, f"INV{2026}-{sequence}", day))
            base = self.amounts("MAD")
            day = date(2026, 6, 10)
            self.healthy.add(self.invoice(supplier, f"C{index}-500-A", day, "MAD", base))   # facture en deux parties
            self.healthy.add(self.invoice(supplier, f"C{index}-500-B", day, "MAD", base))
            self.healthy.add(self.invoice(supplier, f"AV-{index}-77", day, "EUR",             # avoir
                                          (Decimal("-50.00"), Decimal("-9.50"), Decimal("-59.50"))))
            self.healthy.add(self.invoice(supplier, f"K{index}-9", day, "KWD", items=()))
            self.healthy.add(self.invoice(supplier, f"L{index}-10", day, "EUR",
                                          (Decimal("99.99"), Decimal("0.00"), Decimal("99.99")),
                                          items=[(Decimal(3), Decimal("33.33"), Decimal("99.99"))]))
            self.healthy.add(self.invoice(supplier.upper(), f"M{index}-11", day, entered=supplier))
        for index, supplier in enumerate(SUPPLIERS[:6]):
            number = f"CMD-2026-{300 + index}"
            self.healthy.add(self.order(supplier, number))
            self.healthy.add(self.order(supplier, f"CMD-2026-{400 + index}"))       # même contenu, autre numéro
            for part in (1, 2, 3):                                                   # livraisons successives
                self.healthy.add(self.note(supplier, f"LIV-{index}{part}00", number))
            self.healthy.add(self.note(SUPPLIERS[11 - index], f"LIV-{index}100", number))  # même n°, autre société

    def injected(self):
        rng = self.rng
        for k in range(10):
            supplier, day = f"Société Témoin {k} SA", date(2026, 4, 2 + k)
            values = self.amounts("EUR")
            first = self.invoice(supplier, f"DUP-{k}-88", day, "EUR", values)
            second = self.invoice(supplier.replace(" SA", ""), f"DUP-{k}-88", day, "EUR", values)
            self.expected.append(({first, second}, "duplicate_exact"))
            first = self.invoice(supplier, f"REF {k}/0042", day, "EUR", values)
            second = self.invoice(supplier, f"REF-{k}-42", day, "EUR",
                                  (values[0] + 1, values[1], values[2] + 1))
            self.expected.append(({first, second}, "duplicate_probable"))
            base, tax, total = self.amounts("CHF")
            wrong = self.invoice(f"Écart {k}", f"E-{k}", day, "CHF", (base, tax, total + Decimal(rng.randint(1, 90))))
            self.expected.append(({wrong}, "totals_mismatch"))
            empty = self.invoice(f"Incomplet {k}", None, day)
            self.expected.append(({empty}, "fields_incomplete"))
            future = self.invoice(f"Futur {k}", f"F-{k}", date.today() + timedelta(days=45 + k))
            self.expected.append(({future}, "future_date"))
            unknown = self.invoice(f"Devise {k}", f"D-{k}", day, "XQZ")
            self.expected.append(({unknown}, "invalid_currency"))
            line = self.invoice(f"Ligne {k}", f"LG-{k}", day, "EUR",
                                (Decimal("70.00"), Decimal("0.00"), Decimal("70.00")),
                                items=[(Decimal(4), Decimal("12.50"), Decimal("70.00"))])
            self.expected.append(({line}, "line_arithmetic"))
        for k, supplier in enumerate(SUPPLIERS[6:11]):
            number = f"CMD-DBL-{700 + k}"
            self.expected.append(({self.order(supplier, number), self.order(supplier, number)},
                                  "duplicate_order_exact"))
            self.expected.append(({self.note(supplier, f"LIV-DBL-{k}", number),
                                   self.note(supplier, f"LIV-DBL-{k}", number, footer="Nombre de colis : 3")},
                                  "duplicate_delivery_exact"))
            self.expected.append(({self.note(supplier, f"LIV-REV-{k}", number, "20"),
                                   self.note(supplier, f"LIV-REV-{k}", number, "35")},
                                  "duplicate_reference_conflict"))


def main():
    with tempfile.TemporaryDirectory() as temporary:
        folder = Path(temporary)
        build = Build(folder)
        build.healthy_cases()
        build.injected()
        center.document_path = lambda name: folder / name if (folder / name).is_file() else None
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            for model in (Document, Invoice, ExtractionResult, InvoiceItem):
                db.add_all(row for row in build.rows if type(row) is model)
                db.flush()
            db.commit()
            center.synchronise(db)
            again = center.synchronise(db, force=True)
            found = db.scalars(select(Anomaly)).all()
            flagged: dict[int, set] = {}
            for anomaly in found:
                for document_id in anomaly.related_document_ids or [anomaly.document_id]:
                    flagged.setdefault(document_id, set()).add(anomaly.rule)
            false = sorted((d, sorted(flagged[d])) for d in build.healthy if d in flagged)
            detected = [(ids, rule) for ids, rule in build.expected if all(rule in flagged.get(d, ()) for d in ids)]
            critical_rules = {r for r, s in anomaly_detection.anomaly_rules.load()["severities"].items() if s == "critical"}
            critical = [e for e in build.expected if e[1] in critical_rules]
            print(json.dumps({
                "documents": build.next, "sains": len(build.healthy), "injectees": len(build.expected),
                "Q1_fausses_alertes": len(false), "Q2_detectees": f"{len(detected)}/{len(build.expected)}",
                "Q3_critiques": f"{sum(e in detected for e in critical)}/{len(critical)}",
                "Q4_seconde_synchro": again or "aucun changement",
                "exemples_fausses_alertes": false[:6],
                "manquees": [(sorted(ids), rule, [sorted(flagged.get(d, ())) for d in ids])
                             for ids, rule in build.expected if (ids, rule) not in detected][:6]},
                ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
