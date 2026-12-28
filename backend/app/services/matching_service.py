"""B2 : rapprochement déterministe facture / bon de commande / bons de livraison (lecture seule).

Entrées : les sorties A1 (facture) et B1 (commande, livraisons) de documents explicitement sélectionnés.
Aucune écriture, aucune décision : financial_approval vaut toujours False.

Algorithme :
1. Rattachement documentaire : la référence de commande lue sur la facture et sur chaque bon de livraison est
   comparée au numéro du bon de commande (normalisation conservatrice : casse, espaces, tirets typographiques).
   Absente : sélection manuelle non vérifiée. Différente : contradiction, aucun rapprochement confirmé possible ;
   un bon de livraison contradictoire est exclu des preuves de livraison.
2. Articles : chaque ligne de commande, regroupée par référence normalisée (doublons signalés), est un article.
   Chaque ligne de facture et de livraison est rattachée à un article par référence exacte ; à défaut de
   référence, une désignation normalisée identique et une unité compatible donnent une simple suggestion,
   jamais une correspondance confirmée. Deux candidats : ambiguïté, aucun choix.
3. Contrôles par article, en Decimal : quantités facturées cumulées / livrées cumulées / commandées, prix
   unitaire net (remises explicites seulement), montant, devise, unité (aucune conversion), reliquats déclarés
   (rapportés, jamais utilisés comme preuve de livraison).
4. Statut par ligne de facture : matched (prouvé et tous contrôles requis réussis), discrepancy (écart démontré),
   review (contrôle impossible ou preuve incomplète), suggested, ambiguous, unmatched.
"""

import re
from collections import Counter
from decimal import Decimal

import pymupdf

from backend.app.core import business_rules
from backend.app.services import line_item_extraction_service as a1
from backend.app.services import procurement_extraction_service as b1


VERSION = "B2.1"
CENT = a1.CENT
UNIT_GROUPS = {  # variantes d'écriture d'une même unité ; aucune conversion entre unités différentes
    "piece": {"pc", "pcs", "pce", "pces", "piece", "pieces"},
    "unit": {"u", "un", "unite", "unites", "unit", "units", "ea", "each"},
    "hour": {"h", "hr", "hrs", "heure", "heures", "hour", "hours"},
    "day": {"j", "jour", "jours", "day", "days"},
    "month": {"mois", "month", "months"},
    "box": {"box", "boite", "boites"},
    "carton": {"carton", "cartons"},
    "lot": {"lot", "lots"},
}
UNIT_ALIASES = {word: canonical for canonical, words in UNIT_GROUPS.items() for word in words}
ORDER_REFERENCE = b1.FIELD_PATTERNS[b1.DELIVERY_NOTE]["purchase_order_reference"]
SEVERITY = {"discrepancy": 4, "review": 3, "not_checkable": 2, "partial": 1, "ok": 0}
NOTICE = ("Prévisualisation de rapprochement : aucune écriture, aucune approbation comptable. "
          "Une extraction de confiance élevée n'est pas une validation financière.")


# --- Normalisation conservatrice ---------------------------------------------------------------------------

def ref_key(value):
    if value is None:
        return None
    text = re.sub(r"\s+", "", str(value).translate(a1.DASHES)).upper()
    return text or None


def desc_key(value):
    return a1.normalize(value) or None if value else None


def unit_key(value):
    if not value:
        return None
    text = a1.normalize(value)
    return UNIT_ALIASES.get(text, text) or None


def dec(value):
    return None if value is None else Decimal(value)


def text(value):
    return None if value is None else str(value)


def total(values):
    """Somme stricte : une seule valeur absente rend le total inconnu (jamais remplacée par zéro)."""
    return None if not values or None in values else sum(values, Decimal("0"))


def net_price(price, discount):
    if price is None:
        return None
    return price if discount is None else price * (Decimal("100") - discount) / Decimal("100")


def check(status, reason=None, **values):
    return {"status": status, **({"reason": reason} if reason else {}),
            **{k: text(v) if isinstance(v, Decimal) else v for k, v in values.items()}}


# --- Rattachement documentaire -----------------------------------------------------------------------------

def read_invoice_order_reference(file_path):
    """Référence de commande portée par la facture, sur libellé explicite uniquement (motif B1)."""
    found = []
    with pymupdf.open(file_path) as document:
        if document.page_count > a1.MAX_PAGES:
            return {"status": "not_read", "value": None, "candidates": [], "sources": []}
        for index, page in enumerate(document):
            words = [a1.Word(*w[:5]) for w in page.get_text("words", sort=True)]
            for row in a1.group_rows(words, index + 1):
                for match in ORDER_REFERENCE.finditer(row.text):
                    value = match.group("value").rstrip(".,;")
                    if re.search(r"\d", value):
                        found.append((value, row.source()))
    return order_reference_from(found)


def order_reference_from(found):
    distinct = sorted({ref_key(v) for v, _ in found})
    status = "absent" if not distinct else "found" if len(distinct) == 1 else "ambiguous"
    return {"status": status, "value": found[0][0] if status == "found" else None,
            "candidates": sorted({v for v, _ in found}), "sources": [s for _, s in found]}


def link_status(reference_status, reference, order_number):
    if reference_status == "ambiguous":
        return "ambiguous", "Plusieurs références de commande différentes sur le document."
    if reference_status != "found" or reference is None:
        return "unverified", "Aucune référence de commande lue : sélection manuelle non vérifiée."
    if order_number is None:
        return "unverifiable", "Numéro du bon de commande illisible : rattachement non vérifiable."
    if ref_key(reference) == ref_key(order_number):
        return "verified", f"Référence {reference} identique au numéro du bon de commande."
    return "contradictory", f"Référence {reference} différente du bon de commande {order_number}."


# --- Articles et rattachement des lignes -------------------------------------------------------------------

def build_articles(order_lines):
    articles = {}
    for index, line in enumerate(order_lines):
        ref = ref_key(line.get("reference"))
        key = f"ref:{ref}" if ref else f"line:{index}"
        article = articles.setdefault(key, {"key": key, "reference": ref, "order_lines": [], "invoice": [],
                                            "deliveries": [], "ambiguous_deliveries": []})
        article["order_lines"].append(line)
    return articles


def descriptions(article):
    return {desc_key(l.get("description")) for l in article["order_lines"]} - {None}


def units(article):
    return {unit_key(l.get("unit")) for l in article["order_lines"]} - {None}


def locate(articles, line):
    """Article d'une ligne : (méthode, candidats, notes). Jamais de rattachement sur la seule ressemblance."""
    ref, desc, unit = ref_key(line.get("reference")), desc_key(line.get("description")), unit_key(line.get("unit"))
    notes = []
    if ref:
        article = articles.get(f"ref:{ref}")
        if article:
            return "reference", [article], notes
        if any(a["reference"] and desc and desc in descriptions(a) for a in articles.values()):
            notes.append("Désignation identique à un article commandé sous une autre référence : produit "
                         "considéré comme différent.")
        pool = [a for a in articles.values() if a["reference"] is None]  # la référence prime sur la désignation
    else:
        pool = list(articles.values())
    candidates = [a for a in pool if desc and desc in descriptions(a)]
    compatible = [a for a in candidates if unit is None or not units(a) or unit in units(a)]
    if len(compatible) < len(candidates):
        notes.append("Désignation identique mais unité incompatible : aucune suggestion.")
    if len(compatible) == 1:
        return "description_suggestion", compatible, notes
    if len(compatible) > 1:
        return "ambiguous", compatible, notes
    return "none", [], notes


def order_line_view(line):
    return {k: line.get(k) for k in ("line_number", "reference", "description", "ordered_quantity", "unit",
                                     "unit_price", "discount_percent", "line_total", "confidence", "source")}


def delivery_view(entry):
    line = entry["line"]
    return {"document_id": entry["document_id"], "document_number": entry["document_number"],
            "method": entry["method"], **{k: line.get(k) for k in ("line_number", "reference", "description",
                                                                   "delivered_quantity", "backorder_quantity",
                                                                   "unit", "confidence", "source")}}


# --- Contrôles d'une ligne de facture ----------------------------------------------------------------------

def unit_check(line, article):
    stated = [unit_key(line.get("unit"))] + [unit_key(l.get("unit")) for l in article["order_lines"]] \
        + [unit_key(d["line"].get("unit")) for d in article["deliveries"]]
    known = set(stated) - {None}
    if len(known) > 1:
        return check("discrepancy", "Unités incompatibles : aucune conversion n'est appliquée.", units=sorted(known))
    if known and None in stated:
        return check("review", "Unité indiquée sur une partie des documents seulement.", units=sorted(known))
    return check("ok", None if known else "Aucune unité indiquée sur les documents.", units=sorted(known))


def evaluate(entry, article, context):
    line, reasons = entry["line"], []
    order_lines, deliveries = article["order_lines"], article["deliveries"]
    invoiced = dec(line.get("quantity"))
    invoiced_total = total([dec(e["line"].get("quantity")) for e in article["invoice"]])
    ordered = total([dec(l.get("ordered_quantity")) for l in order_lines])
    delivered = total([dec(d["line"].get("delivered_quantity")) for d in deliveries]) if deliveries else None
    checks = {"unit": unit_check(line, article), "currency": context["currency_check"]}
    units_ok = checks["unit"]["status"] != "discrepancy"
    suggested_delivery = any(d["method"] != "reference" for d in deliveries)

    # Quantité facturée (cumulée sur l'article) / quantité livrée (cumulée sur les bons sélectionnés).
    if not units_ok:
        checks["invoiced_vs_delivered"] = check("not_checkable", "Unités incompatibles.")
    elif article["ambiguous_deliveries"]:
        checks["invoiced_vs_delivered"] = check("not_checkable", "Ligne de livraison rattachable à plusieurs "
                                                "articles : quantité livrée inconnue.")
    elif not deliveries:
        checks["invoiced_vs_delivered"] = check(
            "review", "Aucune livraison de cet article dans les bons sélectionnés : situation à examiner "
            "(sélection éventuellement incomplète).", invoiced=invoiced_total)
    elif None in (delivered, invoiced_total):
        checks["invoiced_vs_delivered"] = check("not_checkable", "Quantité facturée ou livrée absente.")
    else:
        difference = invoiced_total - delivered
        status = "discrepancy" if difference > 0 else "ok"
        reason = ("Quantité facturée supérieure à la quantité livrée." if difference > 0 else
                  "Facturation partielle de la quantité livrée." if difference < 0 else None)
        if suggested_delivery:
            status, reason = "review", (reason or "") + " Livraison rattachée par désignation seulement."
        checks["invoiced_vs_delivered"] = check(status, reason and reason.strip(), invoiced=invoiced_total,
                                                delivered=delivered, difference=difference)

    # Quantité livrée / commandée : une livraison partielle est une situation normale possible.
    if not units_ok or None in (delivered, ordered) or article["ambiguous_deliveries"]:
        checks["delivered_vs_ordered"] = check("not_checkable", "Quantité livrée ou commandée inconnue.")
    else:
        difference = delivered - ordered
        status = "discrepancy" if difference > 0 else "partial" if difference < 0 else "ok"
        reason = {"discrepancy": "Livraison supérieure à la commande.",
                  "partial": "Livraison partielle : situation possible, pas une anomalie en soi."}.get(status)
        checks["delivered_vs_ordered"] = check(status, reason, delivered=delivered, ordered=ordered,
                                               difference=difference)

    if not units_ok or None in (invoiced_total, ordered):
        checks["invoiced_vs_ordered"] = check("not_checkable", "Quantité facturée ou commandée inconnue.")
    else:
        difference = invoiced_total - ordered
        checks["invoiced_vs_ordered"] = check(
            "discrepancy" if difference > 0 else "ok",
            "Quantité facturée supérieure à la commande." if difference > 0 else None,
            invoiced=invoiced_total, ordered=ordered, difference=difference)

    # Prix unitaire net (remises explicites seulement) et montant de la ligne.
    order_nets = {net_price(dec(l.get("unit_price")), dec(l.get("discount_percent"))) for l in order_lines}
    invoice_net = net_price(dec(line.get("unit_price")), dec(line.get("discount_percent")))
    unknown_discount = any("discount_kind_unknown" in l.get("issues", []) for l in [line, *order_lines])
    order_net = next(iter(order_nets)) if len(order_nets) == 1 else None
    if context["currency_check"]["status"] == "discrepancy":
        price_problem = "Devises incompatibles : aucune comparaison de prix ni conversion."
    elif unknown_discount:
        price_problem = "Remise de nature inconnue : prix net non calculable."
    elif len(order_nets) > 1:
        price_problem = "Prix différents sur les lignes de commande portant cette référence."
    elif None in (order_net, invoice_net):
        price_problem = "Prix unitaire absent sur la facture ou la commande."
    else:
        price_problem = None
    if price_problem:
        checks["unit_price"] = check("not_checkable", price_problem)
        checks["amount"] = check("not_checkable", price_problem)
    else:
        difference = invoice_net - order_net
        currency = context["currency_check"].get("invoice")
        within = abs(difference) <= business_rules.tolerance("unit_price", currency, order_net)
        checks["unit_price"] = check(
            "ok" if within else "discrepancy",
            None if within else
            "Prix facturé supérieur au prix commandé." if difference > 0 else "Prix facturé inférieur au prix commandé.",
            invoice_net_unit_price=invoice_net.quantize(Decimal("0.0001")),
            order_net_unit_price=order_net.quantize(Decimal("0.0001")),
            difference=difference.quantize(Decimal("0.0001")))
        line_total = dec(line.get("line_total"))
        if None in (invoiced, line_total):
            checks["amount"] = check("not_checkable", "Quantité ou montant absent sur la facture.")
        else:
            expected = a1.round_amount(invoiced * order_net, currency, line_total)
            difference = line_total - expected
            matches = abs(difference) <= business_rules.tolerance("matching_amount", currency, expected)
            checks["amount"] = check("ok" if matches else "discrepancy",
                                     None if matches else "Montant différent du montant attendu "
                                     "au prix de commande.", invoice_line_total=line_total,
                                     expected_at_order_price=expected, difference=difference)

    # Reliquats déclarés : rapportés, jamais utilisés comme preuve d'historique de livraison.
    declared = [dec(d["line"].get("backorder_quantity")) for d in deliveries
                if d["line"].get("backorder_quantity") is not None]
    if not declared:
        checks["backorder"] = check("ok", "Aucun reliquat déclaré.")
    elif None in (ordered, delivered):
        checks["backorder"] = check("not_checkable", "Quantités inconnues.", declared=[text(v) for v in declared])
    else:
        remaining = ordered - delivered
        # Un reliquat déclaré plus élevé peut venir d'un bon antérieur de la sélection. Un reliquat plus faible que
        # le reste calculé suppose des livraisons absentes de la sélection : à examiner, jamais pris pour preuve.
        consistent = all(value >= remaining for value in declared)
        checks["backorder"] = check("ok" if consistent else "review",
                                    None if consistent else "Reliquat déclaré inférieur au reste calculé sur les "
                                    "livraisons sélectionnées (livraisons hors sélection possibles) : non utilisé "
                                    "comme preuve.",
                                    declared=[text(v) for v in declared], remaining_from_selection=remaining)

    confidences = [line.get("confidence")] + [l.get("confidence") for l in order_lines] \
        + [d["line"].get("confidence") for d in deliveries]
    checks["extraction"] = check("ok" if all(c == "high" for c in confidences) else "review",
                                 None if all(c == "high" for c in confidences) else
                                 "Au moins une ligne source n'est pas extraite avec une confiance élevée.")
    checks["document_link"] = context["link_check"]

    if len(order_lines) > 1:
        reasons.append("Référence présente sur plusieurs lignes de commande : quantités cumulées, à vérifier.")
    if len(article["invoice"]) > 1:
        reasons.append("Article facturé sur plusieurs lignes : quantités cumulées, double facturation possible.")
    for role, status in context["document_status"].items():
        if status != "complete":
            reasons.append(f"Extraction {role} au statut « {status} ».")
    if context["excluded_deliveries"]:
        reasons.append("Bon(s) de livraison exclu(s) des preuves : " + ", ".join(context["excluded_deliveries"]) + ".")
    reasons += context["source_reasons"]  # source de la facture (C1) : divergence, instantané, statut, corrections
    quantities = {"invoiced": text(invoiced), "invoiced_cumulative": text(invoiced_total),
                  "ordered": text(ordered), "delivered": text(delivered)}
    return checks, reasons, quantities


def decide(method, checks, reasons, link_quality):
    if method == "none":
        return "unmatched"
    if method == "ambiguous":
        return "ambiguous"
    if method == "description_suggestion":
        return "suggested"
    statuses = {c["status"] for c in checks.values()}
    if "discrepancy" in statuses:
        return "discrepancy"
    if statuses & {"review", "not_checkable"} or reasons or link_quality != "verified":
        return "review"
    return "matched"


# --- Dossier -----------------------------------------------------------------------------------------------

def worst(statuses):
    statuses = [s for s in statuses if s]
    return max(statuses, key=SEVERITY.get) if statuses else "not_checkable"


def arithmetic_status(extraction):
    statuses = [c["status"] for c in extraction.get("checks", [])]
    if "mismatch" in statuses:
        return "mismatch"
    return "ok" if statuses and statuses[0] == "ok" else "not_checkable"


def not_matchable(invoice, purchase_order, delivery_notes, documents, reasons):
    return {"version": VERSION, "status": "not_matchable", "requires_review": True, "financial_approval": False,
            "automatic_decision": None, "persisted": False, "notice": NOTICE,
            "invoice_source": invoice.get("source"), "documents": documents,
            "reasons": reasons, "lines": [], "summary": None, "anomalies": [], "impossible_checks": []}


def match_documents(invoice, purchase_order, delivery_notes):
    """invoice : {document_id, extraction (A1), order_reference}; purchase_order : {document_id, extraction (B1)};
    delivery_notes : [{document_id, extraction (B1)}]. Fonction pure, sans accès base ni fichier."""
    order_extraction = purchase_order["extraction"]
    order_number = order_extraction.get("document_number")
    invoice_reference = invoice["order_reference"]
    status, reason = link_status(invoice_reference["status"], invoice_reference["value"], order_number)
    documents = [
        {"role": "invoice", "document_id": invoice["document_id"],
         "extraction_status": invoice["extraction"]["status"], "order_reference": invoice_reference["value"],
         "order_reference_candidates": invoice_reference["candidates"], "link": status, "link_reason": reason},
        {"role": "purchase_order", "document_id": purchase_order["document_id"],
         "extraction_status": order_extraction["status"], "document_number": order_number},
    ]
    anomalies, usable, excluded = [], [], []
    for note in delivery_notes:
        extraction = note["extraction"]
        dn_status, dn_reason = link_status("found" if extraction.get("purchase_order_reference") else "absent",
                                           extraction.get("purchase_order_reference"), order_number)
        documents.append({"role": "delivery_note", "document_id": note["document_id"],
                          "document_number": extraction.get("document_number"),
                          "extraction_status": extraction["status"],
                          "order_reference": extraction.get("purchase_order_reference"),
                          "link": dn_status, "link_reason": dn_reason})
        label = f"document {note['document_id']}"
        if extraction["status"] == "abstained":
            excluded.append(label)
            anomalies.append({"code": "delivery_note_not_readable", "kind": "review", "document_id": note["document_id"],
                              "message": "Bon de livraison non exploitable (abstention de l'extraction) : exclu."})
        elif dn_status == "contradictory":
            excluded.append(label)
            anomalies.append({"code": "delivery_note_other_order", "kind": "discrepancy",
                              "document_id": note["document_id"], "message": dn_reason + " Exclu des preuves."})
        else:
            usable.append(note)
    reasons = []
    if invoice["extraction"]["status"] == "abstained":
        reasons.append("Lignes de facture non extraites : " + (invoice["extraction"].get("message") or "abstention."))
    if order_extraction["status"] == "abstained":
        reasons.append("Bon de commande non extrait : " + (order_extraction.get("message") or "abstention."))
    if reasons:
        return not_matchable(invoice, purchase_order, delivery_notes, documents, reasons)

    links = [d["link"] for d in documents if "link" in d]
    if "contradictory" in links:
        link_quality = "contradictory"
    elif all(l == "verified" for l in links):
        link_quality = "verified"
    else:
        link_quality = "unverified"
    if status == "contradictory":
        anomalies.append({"code": "invoice_other_order", "kind": "discrepancy", "document_id": invoice["document_id"],
                          "message": reason + " Aucun rapprochement confirmé possible."})
    link_check = check({"verified": "ok", "contradictory": "discrepancy"}.get(link_quality, "review"),
                       None if link_quality == "verified" else
                       "Rattachement documentaire " + {"contradictory": "contradictoire.",
                                                        "unverified": "non vérifié : revue humaine requise."}[link_quality])
    if link_quality == "contradictory":
        link_check["status"] = "review"  # la contradiction est déjà une anomalie du dossier ; elle bloque la ligne

    invoice_currency, order_currency = invoice["extraction"].get("currency"), order_extraction.get("currency")
    if None in (invoice_currency, order_currency):
        currency_check = check("not_checkable", "Devise non identifiée sur la facture ou la commande.",
                               invoice=invoice_currency, order=order_currency)
    elif invoice_currency != order_currency:
        currency_check = check("discrepancy", "Devises différentes.", invoice=invoice_currency, order=order_currency)
        anomalies.append({"code": "currency_mismatch", "kind": "discrepancy",
                          "message": f"Facture en {invoice_currency}, commande en {order_currency} : aucune conversion."})
    else:
        currency_check = check("ok", invoice=invoice_currency, order=order_currency)

    articles = build_articles(order_extraction["lines"])
    entries = []
    for line in invoice["extraction"]["lines"]:
        method, candidates, notes = locate(articles, line)
        entry = {"line": line, "method": method, "candidates": candidates, "notes": notes}
        if method in ("reference", "description_suggestion"):
            candidates[0]["invoice"].append(entry)
        entries.append(entry)
    unmatched_deliveries = []
    for note in usable:
        for line in note["extraction"]["lines"]:
            method, candidates, notes = locate(articles, line)
            delivery = {"document_id": note["document_id"], "document_number": note["extraction"].get("document_number"),
                        "line": line, "method": method}
            if method in ("reference", "description_suggestion"):
                candidates[0]["deliveries"].append(delivery)
            elif method == "ambiguous":
                for article in candidates:
                    article["ambiguous_deliveries"].append(delivery)
                unmatched_deliveries.append(delivery)
            else:
                unmatched_deliveries.append(delivery)
                anomalies.append({"code": "delivered_not_ordered", "kind": "review", "document_id": note["document_id"],
                                  "line_number": line.get("line_number"),
                                  "message": f"Article livré absent de la commande : {line.get('description')!r}."})

    source = invoice.get("source") or {}
    source_blocking, source_review = list(source.get("blocking", [])), list(source.get("review", []))
    for message in source_blocking + source_review:
        anomalies.append({"code": "invoice_source_blocking" if message in source_blocking else "invoice_source_review",
                          "kind": "review", "document_id": invoice["document_id"], "message": message})
    context = {"currency_check": currency_check, "link_check": link_check, "excluded_deliveries": excluded,
               "source_reasons": source_blocking + source_review,
               "document_status": {"invoice": invoice["extraction"]["status"],
                                   "purchase_order": order_extraction["status"],
                                   **{f"delivery_note {n['document_id']}": n["extraction"]["status"] for n in usable}}}
    results, impossible = [], []
    for entry in entries:
        line, method = entry["line"], entry["method"]
        justification = list(entry["notes"])
        if method in ("reference", "description_suggestion"):
            article = entry["candidates"][0]
            checks, reasons, quantities = evaluate(entry, article, context)
            order_view = [order_line_view(l) for l in article["order_lines"]]
            delivery_views = [delivery_view(d) for d in article["deliveries"]]
            justification.append("Rattachement par référence exacte « %s »." % article["reference"]
                                 if method == "reference" else
                                 "Suggestion par désignation normalisée identique : validation humaine obligatoire.")
        else:
            checks, reasons, order_view, delivery_views = {}, [], [], []
            quantities = {"invoiced": line.get("quantity"), "invoiced_cumulative": None, "ordered": None,
                          "delivered": None}
            justification.append("Article absent de la commande." if method == "none" else
                                 "Plusieurs lignes de commande possibles : aucun choix automatique.")
        status = decide(method, checks, reasons, link_quality)
        if status == "matched":
            justification.append("Référence prouvée, quantités, prix, devise, unité et rattachement vérifiés.")
        justification += reasons + [f"{name} : {c['reason']}" for name, c in checks.items()
                                    if c["status"] != "ok" and c.get("reason")]
        for name, c in checks.items():
            if c["status"] == "not_checkable":
                impossible.append({"invoice_line": line.get("line_number"), "check": name, "reason": c.get("reason")})
            if c["status"] == "discrepancy" and name not in ("currency", "document_link"):
                anomalies.append({"code": f"{name}_discrepancy", "kind": "discrepancy",
                                  "invoice_line": line.get("line_number"), "message": c.get("reason")})
        if method == "none":
            anomalies.append({"code": "invoiced_not_ordered", "kind": "discrepancy",
                              "invoice_line": line.get("line_number"),
                              "message": f"Article facturé absent de la commande : {line.get('description')!r}."})
        results.append({
            "invoice_line": {k: line.get(k) for k in ("id", "provenance", "line_number", "reference", "description",
                                                     "quantity", "unit",
                                                     "unit_price", "discount_percent", "line_total", "confidence",
                                                     "source")},
            "match_method": method,
            "order_lines": order_view if method == "reference" else [],
            "suggested_order_lines": order_view if method == "description_suggestion" else
            [order_line_view(l) for a in entry["candidates"] for l in a["order_lines"]] if method == "ambiguous" else [],
            "delivery_lines": delivery_views,
            "quantities": quantities,
            "differences": {
                "invoiced_minus_delivered": checks.get("invoiced_vs_delivered", {}).get("difference"),
                "delivered_minus_ordered": checks.get("delivered_vs_ordered", {}).get("difference"),
                "invoiced_minus_ordered": checks.get("invoiced_vs_ordered", {}).get("difference"),
                "unit_price": checks.get("unit_price", {}).get("difference"),
                "amount": checks.get("amount", {}).get("difference")},
            "checks": checks,
            "status": status,
            "justification": justification,
            "requires_review": status != "matched",
        })

    invoiced_keys = {id(e["candidates"][0]) for e in entries if e["method"] in ("reference", "description_suggestion")}
    not_invoiced = [order_line_view(l) for a in articles.values() if id(a) not in invoiced_keys for l in a["order_lines"]]
    statuses = Counter(r["status"] for r in results)
    any_discrepancy = statuses["discrepancy"] or any(a["kind"] == "discrepancy" for a in anomalies)
    all_complete = all(s == "complete" for s in context["document_status"].values())
    if link_quality == "contradictory" or source_blocking:
        dossier = "blocked"
    elif any_discrepancy:
        dossier = "discrepancies"
    elif (results and statuses["matched"] == len(results) and link_quality == "verified" and all_complete
          and not anomalies and not excluded):
        dossier = "consistent"
    else:
        dossier = "review_required"
    by_check = lambda names: worst([r["checks"][n]["status"] for r in results for n in names if n in r["checks"]])  # noqa: E731
    return {
        "version": VERSION,
        "status": dossier,
        "requires_review": dossier != "consistent",
        "financial_approval": False,
        "automatic_decision": None,
        "persisted": False,
        "notice": NOTICE,
        "invoice_source": invoice.get("source"),
        "documents": documents,
        "summary": {
            "arithmetic": {"invoice": arithmetic_status(invoice["extraction"]),
                           "purchase_order": arithmetic_status(order_extraction),
                           "invoice_lines": dict(Counter(l["checks"]["arithmetic"]["status"]
                                                         for l in invoice["extraction"]["lines"]))},
            "product_matching": {"by_method": dict(Counter(r["match_method"] for r in results)),
                                 "by_status": dict(statuses),
                                 "order_lines_not_invoiced": not_invoiced,
                                 "delivery_lines_not_matched": [delivery_view(d) for d in unmatched_deliveries]},
            "quantity_consistency": by_check(("invoiced_vs_delivered", "delivered_vs_ordered", "invoiced_vs_ordered")),
            "price_consistency": by_check(("unit_price", "amount", "currency")),
            "document_link": {"quality": link_quality, "excluded_delivery_notes": excluded},
        },
        "lines": results,
        "anomalies": anomalies,
        "impossible_checks": impossible,
    }


def preview_matching(invoice, purchase_order, delivery_notes):
    """Chaque argument : (document_id, chemin PDF). Extractions A1/B1 côté serveur, aucune écriture."""
    invoice_id, invoice_path = invoice
    return match_documents(
        {"document_id": invoice_id, "extraction": a1.extract_line_items(invoice_path),
         "order_reference": read_invoice_order_reference(invoice_path)},
        {"document_id": purchase_order[0],
         "extraction": b1.extract_procurement_document(purchase_order[1], b1.PURCHASE_ORDER)},
        [{"document_id": document_id, "extraction": b1.extract_procurement_document(path, b1.DELIVERY_NOTE)}
         for document_id, path in delivery_notes])
