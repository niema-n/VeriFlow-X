"""ANO.02 à ANO.07 : détection centralisée des anomalies (lecture seule des sources existantes).

Sources : avertissements d'extraction (Documents, OCR), valeurs enregistrées (contrôles financiers centralisés),
identité des factures (doublons), dernier rapprochement Smart Matching, traitements en échec. Aucun moteur n'est
modifié : ce module ne fait que lire leurs résultats. Chaque constat porte une empreinte STABLE (une même anomalie
n'est jamais créée deux fois) et une signature des valeurs observées.
"""

import hashlib
import json
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core import anomaly_rules, matching_rules, money
from backend.app.models import (
    AnomalyAcceptance, Document, ExtractionResult, IngestionJob, Invoice, InvoiceCorrection, InvoiceItem, MatchingRun,
)
from backend.app.schemas.invoice_correction import EDITABLE_FIELDS
from backend.app.services import line_item_extraction_service as a1
from backend.app.services import matching_history
from backend.app.services.export_service import (
    INCONSISTENT_TOTALS, UNCONFIRMED_SUPPLIER, _open_anomalies, merge_root_causes, supplier_confirmed,
)
from backend.app.services.invoice_correction_service import check_invoice_values
from backend.app.services.matching_service import supplier_key


LABELS = {"invoice_number": "numéro de facture", "invoice_date": "date de facture", "supplier": "fournisseur",
          "supplier_name": "fournisseur", "customer": "client", "customer_name": "client",
          "subtotal_ht": "total HT", "vat_amount": "montant de TVA", "total_ttc": "total TTC", "currency": "devise"}
COLUMN = {"supplier": "supplier_name", "customer": "customer_name"}
AMBIGUOUS, MISSING = "Champ ambigu ou invalide : ", "Champs non détectés ou non fiables : "
FINANCIAL = re.compile(r"montant|total|tva|incoh", re.IGNORECASE)


def french(message: str) -> str:
    """Les messages sources gardent les codes de champ : l'affichage ne doit montrer que des mots."""
    return re.sub(r"\b(" + "|".join(LABELS) + r")\b", lambda m: LABELS[m.group(1)], message)


def digest(*values) -> str:
    return hashlib.sha256(json.dumps(values, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def text(value):
    return None if value is None else str(value)


def finding(fingerprint, rule, origin, category, qualification, severity, title, message, *, document_id=None,
            related=(), run_id=None, supplier=None, expected=None, observed=None, difference=None, evidence=None,
            field=None, signature=None, sources=None):
    details = {k: v for k, v in (("expected", expected), ("observed", observed), ("difference", difference),
                                 ("evidence", evidence), ("field", field), ("sources", sources or None))
               if v is not None}
    return {"fingerprint": fingerprint, "rule": rule, "origin": origin, "category": category,
            "qualification": qualification, "severity": severity, "title": title, "message": message,
            "document_id": document_id, "related_document_ids": list(related), "run_id": run_id,
            "supplier": supplier[:200] if supplier else None, "details": details,
            "signature": signature or digest(rule, qualification, severity, message, details, sorted(related))}


# --- Doublons (ANO.03, ANO.04) ----------------------------------------------------------------------------------

PERIOD_DAYS = 180  # au-delà, un même numéro peut être une numérotation qui recommence


def number_key(number):
    """(écriture, forme normalisée : groupes de lettres et de chiffres, sans zéros de tête ; les frontières entre
    groupes sont conservées, « 12-3 » n'est pas « 1-23 »)."""
    if not number or not str(number).strip():
        return None, None
    written = str(number).strip().casefold()
    normal = "-".join(part.lstrip("0") or "0" if part.isdigit() else part
                      for part in re.findall(r"[a-z]+|\d+", written))
    return written, normal or None


CONFUSABLE = {frozenset(pair) for pair in ("0o", "1i", "1l", "5s", "8b", "2z", "6g")}


def one_typo(left: str, right: str) -> bool:
    """Un seul caractère différent, et c'est une confusion de lecture chiffre/lettre (0/O, 1/I, 5/S…). Deux
    numéros qui se suivent (F-1001, F-1002) sont une numérotation normale, jamais un doublon."""
    if len(left) != len(right) or len(left) < 5:
        return False
    different = [frozenset((a, b)) for a, b in zip(left, right) if a != b]
    return len(different) == 1 and different[0] in CONFUSABLE


def identity(name):
    """(nom sans forme juridique FINALE, forme) : « Dupont SARL » = « Dupont » ; « Dupont AB » ≠ « Dupont AS »."""
    words = a1.normalize(str(name).replace(".", "")).split() if name else []
    forms = set(matching_rules.load()["legal_suffixes"])
    if len(words) > 1 and words[-1] in forms:
        return " ".join(words[:-1]), words[-1]
    return " ".join(words) or None, None


def relation(a, b):
    """Lien entre deux factures d'un même fournisseur : exact, probable, possible ou aucun."""
    if a.get("form") and b.get("form") and a["form"] != b["form"]:
        return None
    same_total = None not in (a["total"], b["total"]) and a["total"] == b["total"] and a["currency"] == b["currency"]
    same_date = a["date"] is not None and a["date"] == b["date"]
    (written_a, normal_a), (written_b, normal_b) = a["number"], b["number"]
    if normal_a and normal_b:
        if normal_a == normal_b:
            if a["date"] and b["date"] and abs((a["date"] - b["date"]).days) > PERIOD_DAYS:
                return "possible" if same_total else None
            dates_agree = a["date"] is None or b["date"] is None or same_date
            if written_a == written_b and same_total and dates_agree:
                return "exact"
            if a["currency"] != b["currency"]:
                return "possible"
            return "probable"
        # Numéros différents : deux achats identiques sont courants ; seule une faute de lecture possible alerte.
        compact = [re.sub(r"[^0-9a-z]", "", written) for written in (written_a, written_b)]  # « 12O45 » reste d'un bloc
        return "possible" if same_total and same_date and one_typo(*compact) else None
    return "possible" if same_total and same_date else None


def duplicate_groups(invoices: list[dict]) -> list[tuple[list[dict], str]]:
    """Groupes (composantes connexes) ; un ensemble documentaire = UNE anomalie, avec le lien le plus fort."""
    parent = {i["document_id"]: i["document_id"] for i in invoices}

    def root(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    strength, by_supplier = {"exact": 3, "probable": 2, "possible": 1}, defaultdict(list)
    links = []
    for invoice in invoices:
        if invoice["supplier_key"]:
            by_supplier[invoice["supplier_key"]].append(invoice)
    for members in by_supplier.values():
        buckets = defaultdict(list)  # seules les factures partageant un numéro, un montant ou une date sont comparées
        for invoice in members:
            if invoice["number"][1]:
                buckets[("n", invoice["number"][1])].append(invoice)
            if invoice["total"] is not None:
                buckets[("t", invoice["total"], invoice["currency"])].append(invoice)
        seen = set()
        for bucket in buckets.values():
            for position, first in enumerate(bucket):
                for second in bucket[position + 1:]:
                    pair = tuple(sorted((first["document_id"], second["document_id"])))
                    if pair in seen or root(pair[0]) == root(pair[1]) and len(bucket) > 50:
                        continue
                    seen.add(pair)
                    kind = relation(first, second)
                    if kind:
                        links.append((pair, kind))
                        parent[root(pair[0])] = root(pair[1])
    groups, best = defaultdict(list), {}
    for invoice in invoices:
        groups[root(invoice["document_id"])].append(invoice)
    for pair, kind in links:
        key = root(pair[0])
        if strength[kind] > strength.get(best.get(key), 0):
            best[key] = kind
    return [(sorted(groups[key], key=lambda i: i["document_id"]), kind) for key, kind in best.items()]


# --- Détection ---------------------------------------------------------------------------------------------------

def _latest_extractions(db):
    latest = select(func.max(ExtractionResult.id)).where(ExtractionResult.run_kind == "analysis") \
        .group_by(ExtractionResult.document_id)
    return {row.document_id: row for row in db.execute(select(
        ExtractionResult.id, ExtractionResult.document_id, ExtractionResult.warnings,
        ExtractionResult.extracted_fields, ExtractionResult.created_at).where(ExtractionResult.id.in_(latest)))}


def _grouped(db, model, key):
    found = defaultdict(list)
    for row in db.scalars(select(model).order_by(model.id)):
        found[getattr(row, key)].append(row)
    return found


class Detector:
    def __init__(self, db: Session, today: date | None = None, path_of=None):
        self.db, self.rules, self.today = db, anomaly_rules.load(), today or date.today()
        self.path_of = path_of
        self.found: dict[str, dict] = {}

    def add(self, item):
        self.found.setdefault(item["fingerprint"], item)

    def severity(self, name):
        return self.rules["severities"][name]

    def run(self) -> list[dict]:
        db = self.db
        documents = {row.id: row for row in db.execute(select(Document.id, Document.supplier, Document.document_type,
                                                              Document.filename))}
        invoices = {i.document_id: i for i in db.scalars(select(Invoice).execution_options(populate_existing=True))}
        extractions = _latest_extractions(db)
        corrections = _grouped(db, InvoiceCorrection, "invoice_id")
        acceptances = _grouped(db, AnomalyAcceptance, "invoice_id")
        items = _grouped(db, InvoiceItem, "invoice_id")
        identities = []
        for document_id, document in documents.items():
            invoice = invoices.get(document_id)
            if invoice is None:
                if document.document_type == "invoice":
                    self.add(finding(f"doc:{document_id}:unanalysed", "unanalysed", "documents", "unanalysed",
                                     "technical", self.severity("unanalysed"), "Facture non analysée",
                                     "Facture importée sans données structurées enregistrées (traitement en attente "
                                     "ou non lancé).", document_id=document_id, supplier=document.supplier))
                continue
            history = corrections.get(invoice.id, [])
            self.invoice(document, invoice, extractions.get(document_id), history, acceptances.get(invoice.id, []),
                         items.get(invoice.id, []))
            if invoice.validation_status != "rejected":
                name = invoice.supplier_name
                base, form = identity(None if name == UNCONFIRMED_SUPPLIER else name)
                identities.append({"document_id": document_id, "supplier": name, "number": number_key(invoice.invoice_number),
                                   "supplier_key": base, "form": form,
                                   "shown_number": invoice.invoice_number, "currency": invoice.currency,
                                   "total": None if invoice.total_ttc is None else Decimal(invoice.total_ttc),
                                   "date": invoice.invoice_date})
        duplicated = self.duplicates(identities)
        self.identical_files(documents, duplicated)
        self.procurement_duplicates(documents, duplicated)
        self.matching(documents, duplicated)
        self.failures(documents)
        return list(self.found.values())

    # --- Une facture : avertissements, champs, contrôles financiers ---
    def invoice(self, document, invoice, extraction, history, accepted_rows, items):
        document_id, supplier = document.id, invoice.supplier_name or document.supplier
        fields = (extraction.extracted_fields if extraction else None) or {}
        verification = fields.get("verification") or {}
        origin = "documents" if verification.get("text_source", "native") == "native" else "ocr"
        accepted_rows = [a for a in accepted_rows if extraction and a.extraction_id == extraction.id]
        if history:  # règles de levée après correction : celles de l'approbation, déjà centralisées
            messages = _open_anomalies(self.db, invoice, extraction, True)
        else:
            accepted = {a.message for a in accepted_rows}
            messages = [m for m in merge_root_causes(list((extraction.warnings if extraction else None) or []))
                        if m not in accepted]
        accepted_text = [a.message for a in accepted_rows]
        accepted_fields = {n.strip() for m in accepted_text for prefix in (AMBIGUOUS, MISSING) if m.startswith(prefix)
                           for n in m[len(prefix):].rstrip(".").split(",")}
        values = {name: getattr(invoice, name) for name in EDITABLE_FIELDS}
        common = {"document_id": document_id, "supplier": supplier}
        evidence = self.evidence(verification)

        incomplete: dict[str, tuple[str, str]] = {}  # champ -> (état, gravité) : UNE anomalie par facture

        def field_problem(name, state, severity):
            if name not in accepted_fields:
                incomplete.setdefault(name, (state, severity))

        for message in messages:
            if message == INCONSISTENT_TOTALS:
                continue  # jugé sur les valeurs enregistrées, ci-dessous (ou signalé comme lu)
            if message.startswith(AMBIGUOUS):
                name = message[len(AMBIGUOUS):].rstrip(".")
                if FINANCIAL.search(name) or name == "currency" or name in LABELS:
                    field_problem(name, "ambigu ou invalide", self.rules["required_fields"].get(name)
                                  or self.severity("field_invalid"))
                    continue
            if message.startswith(MISSING):
                for name in (n.strip() for n in message[len(MISSING):].rstrip(".").split(",")):
                    required = self.rules["required_fields"].get(name)
                    if name and getattr(invoice, COLUMN.get(name, name), None) is None:
                        field_problem(name, "non lu", required or self.severity("field_missing_optional"))
                continue
            rule, qualification = "extraction_warning", "suspicion"
            title, category = "Avertissement de lecture", "field"
            if message.startswith("Total TTC nul"):
                rule, title, category = "zero_total", "Total TTC nul", "financial"
            elif message.startswith("Montant potentiellement mal reconnu"):
                rule, title, category = "ocr_amount", "Montant peut-être mal reconnu", "financial"
            elif "sans détail des anomalies" in message:
                rule, qualification, title = "review_without_detail", "insufficient", "Revue demandée"
            self.add(finding(f"doc:{document_id}:warn:{digest(message)[:16]}", rule, origin, category, qualification,
                             self.severity(rule), title, french(message), sources=[message], **common))

        for name, severity in self.rules["required_fields"].items():
            column = COLUMN.get(name, name)
            if values.get(column) in (None, ""):
                withheld = name in verification.get("withheld", [])
                field_problem(name, "ambigu" if withheld else "absent", severity)

        if incomplete:
            order = list(anomaly_rules.SEVERITIES)
            names = sorted(incomplete, key=lambda n: (order.index(incomplete[n][1]), n))
            listed = ", ".join(f"{LABELS.get(n, n)} ({incomplete[n][0]})" for n in names)
            self.add(finding(f"doc:{document_id}:fields", "fields_incomplete", origin, "field", "insufficient",
                             incomplete[names[0]][1], f"Champ{'s' if len(names) > 1 else ''} à compléter",
                             f"À compléter ou vérifier sur le document : {listed}.",
                             field=", ".join(LABELS.get(n, n) for n in names),
                             sources=[m for m in messages if m.startswith((AMBIGUOUS, MISSING))],
                             evidence="; ".join(f"{LABELS.get(n, n)} : {evidence[n]}" for n in names if n in evidence)
                             or None, **common))

        self.financial(document_id, invoice, values, fields, messages, accepted_text, items, common, bool(history))

        if invoice.invoice_date and invoice.invoice_date > self.today + timedelta(
                days=self.rules["future_date_tolerance_days"]):
            self.add(finding(f"doc:{document_id}:future_date", "future_date", origin, "field", "suspicion",
                             self.severity("future_date"), "Date de facture dans le futur",
                             f"La facture est datée du {invoice.invoice_date:%d/%m/%Y}.",
                             field=LABELS["invoice_date"], observed=text(invoice.invoice_date), **common))
        if not supplier_confirmed(invoice, history) and invoice.supplier_name:
            if document.supplier == UNCONFIRMED_SUPPLIER:
                self.add(finding(f"doc:{document_id}:supplier", "supplier_unconfirmed", origin, "field",
                                 "insufficient", self.severity("supplier_unconfirmed"), "Fournisseur à confirmer",
                                 f"Fournisseur lu « {invoice.supplier_name} », non confirmé.",
                                 observed=invoice.supplier_name, **common))
            elif supplier_key(document.supplier) and supplier_key(invoice.supplier_name):
                a, b = supplier_key(document.supplier), supplier_key(invoice.supplier_name)
                if a not in b and b not in a:
                    self.add(finding(f"doc:{document_id}:supplier", "supplier_entry_mismatch", "documents", "field",
                                     "suspicion", self.severity("supplier_entry_mismatch"),
                                     "Fournisseur saisi différent du fournisseur lu",
                                     f"Saisi « {document.supplier} », lu « {invoice.supplier_name} ».",
                                     expected=document.supplier, observed=invoice.supplier_name, **common))

    @staticmethod
    def evidence(verification) -> dict:
        """Preuve documentaire disponible par champ : valeur lue et page, sans recopier le document."""
        found = {}
        for name, data in (verification.get("fields") or {}).items():
            if isinstance(data, dict):
                part = {k: data.get(k) for k in ("extracted", "page", "text", "source") if isinstance(
                    data.get(k), (str, int))}
                if part:
                    found[name] = " · ".join(f"{'page' if k == 'page' else 'lu'} {v}" for k, v in part.items())[:200]
        return found

    def financial(self, document_id, invoice, values, fields, messages, accepted_text, items, common, corrected):
        """ANO.05 : mêmes contrôles que l'approbation et services monétaires centralisés."""
        subtotal, vat, total = (None if values[k] is None else Decimal(values[k])
                                for k in ("subtotal_ht", "vat_amount", "total_ttc"))
        currency = values["currency"]
        financial_accepted = any(FINANCIAL.search(m) for m in accepted_text)

        read = [INCONSISTENT_TOTALS] if INCONSISTENT_TOTALS in messages else []

        def add(rule, qualification, title, message, key=None, severity=None, **details):
            if rule == "totals_mismatch":
                details["sources"] = read
            self.add(finding(f"doc:{document_id}:{key or rule}", rule, "finance", "financial", qualification,
                             severity or self.severity(rule), title, message, **details, **common))

        def amount(value):
            return None if value is None else money.amount_text(value, currency)

        def shown(value):  # message en français : virgule décimale ; les détails gardent l'écriture technique
            return "—" if value is None else amount(value).replace(".", ",")

        # « lu incohérent » : avertissement encore ouvert, ou contrôle d'extraction en échec sans correction depuis.
        read_mismatch = INCONSISTENT_TOTALS in messages or (not corrected and fields.get("amounts_consistent") is False)
        if not financial_accepted:
            if check_invoice_values(values).amounts_consistent is False:
                expected = subtotal + vat
                gap = total - expected
                severe = total and abs(gap) / abs(total) >= self.rules["critical_amount_gap_ratio"]
                add("totals_mismatch", "confirmed", "HT + TVA différent du TTC",
                    f"HT {shown(subtotal)} + TVA {shown(vat)} = {shown(expected)}, mais le TTC enregistré est "
                    f"{shown(total)} {currency or ''}.".strip(), severity="critical" if severe else None,
                    expected=amount(expected), observed=amount(total), difference=amount(gap))
            elif read_mismatch:
                add("totals_mismatch", "suspicion", "HT + TVA différent du TTC sur le document",
                    "Les montants lus sur le document ne concordent pas : à vérifier sur l'original.")
        if currency and not money.is_currency(currency):
            add("invalid_currency", "confirmed", "Devise inconnue", f"« {currency} » n'est pas un code de devise ISO 4217.",
                observed=currency)
        if money.is_currency(currency):
            for label, value in (("total HT", subtotal), ("TVA", vat), ("total TTC", total)):
                if value is not None and not money.fits(value, currency):
                    add("amount_precision", "suspicion", "Montant trop précis pour la devise",
                        f"Le {label} ({value}) a plus de décimales que la devise {currency} n'en admet.",
                        key="amount_precision", observed=str(value))
        if total is not None and total < 0 and any(v is not None and v > 0 for v in (subtotal, vat)):
            add("inconsistent_sign", "confirmed", "Signes contradictoires",
                "Le TTC est négatif alors que le HT ou la TVA sont positifs.", observed=amount(total))
        if None not in (subtotal, vat) and subtotal > 0 and vat > subtotal:
            add("vat_exceeds_subtotal", "suspicion", "TVA supérieure au HT",
                f"TVA {shown(vat)} pour un HT de {shown(subtotal)}.", observed=amount(vat), expected=amount(subtotal))
        lines = []
        for item in sorted(items, key=lambda i: i.line_number):
            quantity, price, discount, line_total = (None if v is None else Decimal(v) for v in (
                item.quantity, item.unit_price, item.discount_percent, item.line_total))
            lines.append(line_total)
            if discount is not None and not 0 <= discount <= 100:
                add("invalid_discount", "confirmed", "Remise hors limites",
                    f"Ligne {item.line_number} : remise de {discount} %.", key=f"discount:{item.line_number}",
                    observed=str(discount))
            elif None not in (quantity, price, line_total):
                expected = a1.round_amount(quantity * price * (100 - (discount or 0)) / 100, currency, line_total)
                if abs(line_total - expected) > a1.line_tolerance(currency, line_total):
                    add("line_arithmetic", "suspicion", "Ligne : quantité × prix différent du montant",
                        f"Ligne {item.line_number} : {quantity.normalize():f} × {price.normalize():f}"
                        f"{f' − {discount.normalize():f} %' if discount else ''} = {shown(expected)}, montant "
                        f"{shown(line_total)}.", key=f"line:{item.line_number}", expected=amount(expected),
                        observed=amount(line_total), difference=amount(line_total - expected))
        if lines and None not in lines and subtotal is not None:
            calculated = sum(lines, Decimal(0))
            if abs(calculated - subtotal) > a1.line_tolerance(currency, subtotal) * len(lines):  # arrondis cumulés
                add("lines_subtotal_gap", "suspicion", "Somme des lignes différente du total HT",
                    f"Somme des lignes {shown(calculated)}, total HT {shown(subtotal)} : remise, frais ou erreur.",
                    expected=amount(calculated), observed=amount(subtotal), difference=amount(subtotal - calculated))

    def duplicates(self, identities) -> set[int]:
        covered: set[int] = set()
        titles = {"exact": ("duplicate_exact", "confirmed", "Factures en double"),
                  "probable": ("duplicate_probable", "suspicion", "Doublon probable"),
                  "possible": ("duplicate_possible", "suspicion", "Doublon possible")}
        for group, kind in duplicate_groups(identities):
            rule, qualification, title = titles[kind]
            ids = [i["document_id"] for i in group]
            covered.update(ids)
            listed = ", ".join(f"#{i}" for i in ids)
            numbers = sorted({i["shown_number"] or "sans numéro" for i in group})
            reason = {"exact": "même fournisseur, même numéro, même montant et même date",
                      "probable": "même fournisseur et même numéro ; écriture, montant ou date différents",
                      "possible": "même fournisseur et même montant, numéro incertain"}[kind]
            self.add(finding(
                f"dup:{ids[0]}", rule, "finance", "duplicate", qualification, self.severity(rule),
                f"{title} : {len(ids)} documents", f"{title.replace('Factures en double', 'Doublon avéré')} ({reason}) entre "
                f"les documents {listed}.",
                document_id=ids[0], related=ids, supplier=group[0]["supplier"],
                observed=", ".join(numbers), signature=digest(kind, ids, numbers, [str(i["total"]) for i in group]),
                evidence="; ".join(f"#{i['document_id']} : {i['shown_number'] or 'sans numéro'}, "
                                   f"{i['total'] if i['total'] is not None else 'montant inconnu'} {i['currency'] or ''}"
                                   .strip() for i in group)[:600]))
        return covered

    def identical_files(self, documents, covered):
        """Fichiers strictement identiques (empreinte enregistrée à l'ingestion), tous types de documents."""
        by_hash = defaultdict(set)
        for document_id, sha in self.db.execute(select(IngestionJob.document_id, IngestionJob.content_sha256).where(
                IngestionJob.document_id.is_not(None), IngestionJob.content_sha256.is_not(None))):
            by_hash[sha].add(document_id)
        for sha, found in by_hash.items():
            ids = sorted(i for i in found if i in documents)
            if len(ids) > 1 and not set(ids) <= covered:
                covered.update(ids)
                self.add(finding(f"file:{sha[:32]}", "duplicate_exact", "documents", "duplicate", "confirmed",
                                 self.severity("duplicate_exact"), f"Fichiers identiques : {len(ids)} documents",
                                 "Le même fichier est enregistré sous les documents "
                                 + ", ".join(f"#{i}" for i in ids) + ".", document_id=ids[0], related=ids,
                                 supplier=documents[ids[0]].supplier))

    # --- Commandes et livraisons (ANO.FIN.04) ---
    PROCUREMENT = {"purchase_order": ("Bons de commande", "duplicate_order_exact", "ordered_quantity"),
                   "delivery_note": ("Bons de livraison", "duplicate_delivery_exact", "delivered_quantity")}

    def procurement_duplicates(self, documents, covered):
        """Doublons par les données métier : même type, même fournisseur et MÊME NUMÉRO. Des livraisons partielles
        ou successives portent des numéros distincts : même à quantités identiques, elles ne sont pas des doublons."""
        if self.path_of is None:
            return
        groups = defaultdict(list)
        for document_id, document in documents.items():
            if document.document_type not in self.PROCUREMENT:
                continue
            path = self.path_of(document.filename)
            if path is None or path.suffix.lower() != ".pdf":
                continue
            try:
                extraction = matching_history.procurement(path, document.document_type)
            except Exception:
                continue
            number = number_key(extraction.get("document_number"))[1]
            name = extraction.get("supplier") or document.supplier
            base, _ = identity(None if name == UNCONFIRMED_SUPPLIER else name)
            if not number or not base:
                continue
            quantity = self.PROCUREMENT[document.document_type][2]
            # La référence identifie l'article quand elle existe : une désignation bruitée (pied de page lu à la
            # suite) ne fait pas un autre contenu.
            lines = sorted((str(l.get("reference") or "").casefold() or a1.normalize(str(l.get("description") or "")),
                            str(l.get(quantity)), str(l.get("unit_price"))) for l in extraction.get("lines", [])
                           if l.get(quantity) is not None)  # un pied de page lu comme ligne n'a pas de quantité
            groups[(document.document_type, base, number)].append(
                (document_id, lines, extraction.get("purchase_order_reference"), extraction.get("document_date"),
                 extraction.get("document_number"), name))
        for (kind, _, _), members in groups.items():
            ids = sorted(m[0] for m in members)
            if len(ids) < 2 or set(ids) <= covered:
                continue
            label, exact_rule, _ = self.PROCUREMENT[kind]
            first = members[0]
            same = bool(first[1]) and all(m[1] == first[1] and m[2] == first[2] and m[3] == first[3] for m in members)
            rule = exact_rule if same else "duplicate_reference_conflict"
            listed = ", ".join(f"#{i}" for i in ids)
            covered.update(ids)
            self.add(finding(
                f"dup-{'po' if kind == 'purchase_order' else 'dn'}:{ids[0]}", rule, "documents", "duplicate",
                "confirmed" if same else "suspicion", self.severity(rule),
                f"{label} {'en double' if same else 'de même numéro'} : {len(ids)} documents",
                (f"Doublon avéré (même fournisseur, numéro {first[4]}, date et lignes) entre les documents {listed}."
                 if same else f"Même fournisseur et même numéro {first[4]} avec un contenu différent (révision ou "
                              f"erreur) : documents {listed}."),
                document_id=ids[0], related=ids, supplier=first[5], observed=str(first[4])))

    # --- Smart Matching (ANO.07) ---
    GROUPS = {"unit_price_discrepancy": "price", "amount_discrepancy": "price",
              "invoiced_vs_delivered_discrepancy": "quantity", "invoiced_vs_ordered_discrepancy": "quantity",
              "delivered_vs_ordered_discrepancy": "quantity", "unit_discrepancy": "quantity",
              "invoiced_not_ordered": "not_ordered", "delivered_not_ordered": "delivery",
              "supplier_mismatch": "supplier", "currency_mismatch": "currency", "duplicate_invoice": "duplicate",
              "invoice_other_order": "link", "delivery_note_other_order": "link", "document_cancelled": "cancelled",
              "additional_charge": "charge", "missing_delivery_note": "missing_document",
              "delivery_note_not_selected": "missing_document", "delivery_note_not_readable": "delivery",
              "duplicate_delivery_note": "delivery", "duplicate_delivery_number": "delivery",
              "invoice_source_blocking": "source", "invoice_source_review": "source"}
    TITLES = {"price": "Écart de prix ou de montant", "quantity": "Écart de quantité",
              "not_ordered": "Facturé sans commande", "delivery": "Anomalie de livraison",
              "supplier": "Fournisseur incohérent", "currency": "Devises différentes",
              "duplicate": "Double facturation", "link": "Document d'une autre commande",
              "cancelled": "Document annulé", "charge": "Frais ou remise hors commande",
              "missing_document": "Document manquant", "source": "Facture à vérifier",
              "other": "Écart de rapprochement"}
    INSUFFICIENT = {"missing_document", "source"}
    SUSPICION = {"charge", "delivery"}

    def matching(self, documents, duplicated):
        latest = select(func.max(MatchingRun.id)).group_by(MatchingRun.invoice_document_id)
        for run in self.db.scalars(select(MatchingRun).where(MatchingRun.id.in_(latest)).execution_options(
                populate_existing=True)):
            if run.decision is not None or run.invoice_document_id not in documents:
                continue  # tranché par une personne : validé par dérogation, rejeté ou annulé
            result = run.result or {}
            lines = {l["invoice_line"].get("line_number"): l for l in result.get("lines") or []}
            grouped = defaultdict(list)
            for item in result.get("anomalies") or []:
                code = item["code"]
                group = self.GROUPS.get(code, "other")
                if code in ("duplicate_invoice",) and run.invoice_document_id in duplicated:
                    continue  # déjà signalé par le groupe de doublons
                if code == "invoice_totals_inconsistent" and f"doc:{run.invoice_document_id}:totals_mismatch" in self.found:
                    continue
                if code == "invoice_subtotal_gap" and f"doc:{run.invoice_document_id}:lines_subtotal_gap" in self.found:
                    continue
                grouped[(group, item.get("invoice_line"), None if item.get("invoice_line") else code)].append(item)
            for (group, number, code), members in grouped.items():
                severity = self.severity(f"matching_{group}")
                qualification = ("insufficient" if group in self.INSUFFICIENT else
                                 "suspicion" if group in self.SUSPICION or all(m["kind"] == "review" for m in members)
                                 else "confirmed")
                values = self.matching_values(group, lines.get(number))
                message = " ".join(dict.fromkeys(m["message"] for m in members))
                self.add(finding(
                    f"sm:{run.invoice_document_id}:{group}:{number or code}", f"matching_{group}", "matching",
                    "matching", qualification, severity,
                    self.TITLES[group] + (f" (ligne {number})" if number else ""), message,
                    document_id=run.invoice_document_id, run_id=run.id, supplier=run.supplier,
                    related=[run.invoice_document_id, *(run.purchase_order_document_ids
                                                        or [run.purchase_order_document_id]),
                             *run.delivery_note_document_ids],
                    signature=digest(group, message, {k: v for k, v in values.items() if k != "evidence"}), **values))

    @staticmethod
    def matching_values(group, line) -> dict:
        if not line:
            return {}
        checks, quantities = line.get("checks", {}), line.get("quantities", {})
        source = (line.get("invoice_line") or {}).get("source") or {}
        page = {"evidence": f"Facture, page {source['page']}, ligne {line['invoice_line'].get('line_number')}"} \
            if source.get("page") else {}
        if group == "price":
            price = checks.get("unit_price", {})
            if price.get("status") == "discrepancy":
                return {"expected": price.get("order_net_unit_price"), "observed": price.get("invoice_net_unit_price"),
                        "difference": price.get("difference"), "field": "prix unitaire", **page}
            amount = checks.get("amount", {})
            return {"expected": amount.get("expected_at_order_price"), "observed": amount.get("invoice_line_total"),
                    "difference": amount.get("difference"), "field": "montant de la ligne", **page}
        if group == "quantity":
            delivered, ordered = quantities.get("delivered"), quantities.get("ordered")
            return {"expected": f"commandé {ordered or '—'} · livré {delivered or '—'}",
                    "observed": f"facturé {quantities.get('invoiced_cumulative') or quantities.get('invoiced') or '—'}",
                    "field": "quantité", **page}
        return page

    def failures(self, documents):
        for job_id, document_id, error in self.db.execute(select(
                IngestionJob.id, IngestionJob.document_id, IngestionJob.error).where(IngestionJob.status == "failed")):
            self.add(finding(f"job:{job_id}", "processing_failed", "ocr", "technical", "technical",
                             self.severity("processing_failed"), "Traitement en échec",
                             "Le traitement automatique d'un fichier a échoué : il doit être relancé ou vérifié.",
                             document_id=document_id if document_id in documents else None,
                             supplier=documents[document_id].supplier if document_id in documents else None))


def detect(db: Session, today: date | None = None, path_of=None) -> list[dict]:
    return Detector(db, today, path_of).run()
