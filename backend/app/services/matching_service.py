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

B3 (finalisation) : rapprochement à deux ou trois documents, plusieurs commandes, quantités déjà facturées par
d'autres factures (historique fourni par l'appelant), désignations ressemblantes (suggestion seulement), frais et
remises hors commande, avoirs, retours, annulations, doublons, cohérence des fournisseurs, score explicable.
Le moteur reste une fonction pure : l'historique et les indices documentaires lui sont passés en entrée.
"""

import re
from collections import Counter
from decimal import Decimal
from difflib import SequenceMatcher
from functools import lru_cache

import pymupdf

from backend.app.core import business_rules, matching_rules, money
from backend.app.services import line_item_extraction_service as a1
from backend.app.services import procurement_extraction_service as b1


VERSION = "B3.0"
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
LINK_WORDS = frozenset("de du des la le les et en pour avec of the and for with".split())
WORD_MATCH = Decimal("0.75")
ATTACHED = ("reference", "description_suggestion", "description_similarity")
CHECK_LABELS = {"unit": "Unité", "currency": "Devise", "invoiced_vs_delivered": "Quantité facturée / livrée",
                "delivered_vs_ordered": "Quantité livrée / commandée",
                "invoiced_vs_ordered": "Quantité facturée / commandée", "unit_price": "Prix unitaire",
                "amount": "Montant", "backorder": "Reliquat", "extraction": "Lecture du document",
                "document_link": "Lien entre documents", "supplier": "Fournisseur"}
NOTICE = ("Prévisualisation de rapprochement : aucune écriture, aucune approbation comptable. "
          "Une extraction de confiance élevée n'est pas une validation financière.")


# --- Normalisation conservatrice ---------------------------------------------------------------------------

def ref_key(value):
    if value is None:
        return None
    text = re.sub(r"\s+", "", str(value).translate(a1.DASHES)).upper()
    return text or None


@lru_cache(maxsize=8192)
def _normalized(value):
    return a1.normalize(value) or None


def desc_key(value):
    return _normalized(value) if value else None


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


# --- Lignes entièrement vides -----------------------------------------------------------------------------

CONTENT_FIELDS = ("reference", "description", "unit", "quantity", "ordered_quantity", "delivered_quantity",
                  "backorder_quantity", "unit_price", "discount_percent", "line_total", "vat_rate", "vat_amount")


def is_empty_line(line):
    """Démontrée vide : aucune valeur lue ET rien d'imprimé hormis le numéro de ligne ou des filets. Un article
    incomplet, une ligne illisible ou un texte non interprété restent des lignes : ils sont examinés."""
    if any(str(line.get(name) if line.get(name) is not None else "").strip() for name in CONTENT_FIELDS):
        return False
    source = line.get("source") or {}
    printed = " ".join(str(row.get("text") or "") for row in [source, *(source.get("rows") or [])])
    number = str(line.get("line_number") or "")
    return not any(char.isalnum() for word in printed.split() if word.strip(".):-|") != number for char in word)


def without_empty_lines(document, role, ignored):
    """Copie du document sans ses lignes vides ; chacune est consignée avec sa source."""
    kept = []
    for line in document["extraction"]["lines"]:
        if is_empty_line(line):
            ignored.append({"role": role, "document_id": document["document_id"],
                            "line_number": line.get("line_number"), "source": line.get("source")})
        else:
            kept.append(line)
    return {**document, "extraction": {**document["extraction"], "lines": kept}}


# --- Précision des prix unitaires --------------------------------------------------------------------------

def price_tolerance(currency, order_price, *printed_prices):
    """Tolérance d'un PRIX UNITAIRE : celle de la configuration, ramenée à la précision écrite quand un prix est
    plus fin que la devise (carburant, énergie, visserie). Les montants restent à la précision de la devise."""
    tolerance = business_rules.tolerance("unit_price", currency, order_price)
    finest = max((money.significant_decimals(p) for p in printed_prices if p is not None), default=0)
    extra = min(finest, money.UNIT_PRICE_SCALE) - money.minor_units(currency)
    return tolerance.scaleb(-extra) if extra > 0 else tolerance


def price_text(value):
    """Quatre décimales au moins, davantage quand le prix en porte (jusqu'à l'échelle des prix unitaires)."""
    places = min(max(4, money.significant_decimals(value)), money.UNIT_PRICE_SCALE)
    return value.quantize(Decimal(1).scaleb(-places))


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


@lru_cache(maxsize=8192)
def _shape(value):
    """(nombres écrits, mots triés) d'une désignation normalisée."""
    return tuple(sorted(re.findall(r"\d+(?:[.,]\d+)?", value))), " ".join(sorted(value.split()))


def similarity(left, right, floor=Decimal(0)):
    """Ressemblance de deux désignations normalisées. Des nombres différents (dimension, calibre, modèle)
    désignent des produits différents : aucune ressemblance."""
    if not left or not right:
        return Decimal(0)
    (numbers_left, a), (numbers_right, b) = _shape(left), _shape(right)
    if numbers_left != numbers_right:
        return Decimal(0)
    bound, ratio = floor - Decimal("0.0001"), Decimal(0)
    for first, second in ((a, b), (left, right)):
        matcher = SequenceMatcher(None, first, second, autojunk=False)
        if Decimal(matcher.real_quick_ratio()) >= bound and Decimal(matcher.quick_ratio()) >= bound:  # majorants
            ratio = max(ratio, Decimal(matcher.ratio()))
    return ratio.quantize(Decimal("0.0001"))


def same_words(left, right):
    """Chaque mot significatif a son équivalent de l'autre côté (pluriel, faute de frappe) : « inox » et « zinc »,
    « L » et « XL » désignent des produits différents, même si le reste de la désignation est identique."""
    a, b = (set(value.split()) - LINK_WORDS for value in (left, right))
    close = lambda word, others: any(word == o or (min(len(word), len(o)) > 2 and  # noqa: E731
                                                   Decimal(SequenceMatcher(None, word, o).ratio()) >= WORD_MATCH)
                                     for o in others)
    return all(close(w, b) for w in a) and all(close(w, a) for w in b)


def closest(pool, desc, unit):
    """Articles dont la désignation ressemble assez : un seul nettement devant, ou plusieurs (ambiguïté)."""
    rules = matching_rules.load()
    scored = []
    for article in pool:
        if unit is not None and units(article) and unit not in units(article):
            continue
        score = max((value for other in descriptions(article)
                     if (value := similarity(desc, other, rules["similarity_suggest"])) >= rules["similarity_suggest"]
                     and same_words(desc, other)), default=Decimal(0))
        if score >= rules["similarity_suggest"]:
            scored.append((score, article))
    if not scored:
        return []
    best = max(score for score, _ in scored)
    return [(score, article) for score, article in scored if best - score < rules["similarity_margin"]]


def starts_with(text_value, words):
    return any(re.match(rf"{re.escape(a1.normalize(word))}(?!\w)", text_value) for word in words)


def charge_kind(line):
    """Ligne absente de la commande qui est un frais ou une remise globale (vocabulaire configurable) : sans
    référence, en quantité unitaire, et dont la désignation COMMENCE par ce vocabulaire. Tout le reste est un
    article non commandé."""
    desc = desc_key(line.get("description"))
    quantity = line.get("quantity")
    if not desc or ref_key(line.get("reference")) or (quantity is not None and abs(Decimal(quantity)) != 1):
        return None
    rules = matching_rules.load()
    if starts_with(desc, rules["discount_words"]):
        return "global_discount"
    return "additional_charge" if starts_with(desc, rules["charge_words"]) else None


def supplier_key(name):
    if not name:
        return None
    suffixes = set(matching_rules.load()["legal_suffixes"])
    words = [w for w in a1.normalize(str(name).replace(".", "")).split() if w not in suffixes]
    return " ".join(words) or None


def same_supplier(left, right):
    a, b = supplier_key(left), supplier_key(right)
    if a is None or b is None:
        return True
    short, long = sorted((a, b), key=len)
    return re.search(rf"(?<!\w){re.escape(short)}(?!\w)", long) is not None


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
    if desc and not candidates:
        near = closest(pool, desc, unit)
        if len(near) == 1:
            notes.append("Désignations ressemblantes à %d %% : à confirmer." % int(near[0][0] * 100))
            return "description_similarity", [near[0][1]], notes
        if near:
            notes.append("Plusieurs désignations ressemblantes.")
            return "ambiguous", [article for _, article in near], notes
    return "none", [], notes


def order_line_view(line):
    return {k: line.get(k) for k in ("line_number", "reference", "description", "ordered_quantity", "unit",
                                     "unit_price", "discount_percent", "line_total", "confidence", "source",
                                     "document_id")}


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


def quantity_checks(checks, context, article, invoiced_total, prior, ordered, delivered, units_ok):
    """Quantités : facturé / livré / commandé, cumulés avec les factures déjà enregistrées sur la commande."""
    rules = context["rules"]
    deliveries = article["deliveries"]
    suggested_delivery = any(d["method"] != "reference" for d in deliveries)
    cumulative = None if invoiced_total is None else invoiced_total + prior
    allowance = lambda base, name: abs(base) * rules[name] if base is not None else Decimal(0)  # noqa: E731

    if context["mode"] == "three_way":
        # Quantité facturée (cumulée sur l'article) / quantité livrée (cumulée sur les bons sélectionnés).
        if not units_ok:
            checks["invoiced_vs_delivered"] = check("not_checkable", "Unités incompatibles.")
        elif article["ambiguous_deliveries"]:
            checks["invoiced_vs_delivered"] = check("not_checkable", "Ligne de livraison rattachable à plusieurs "
                                                    "articles : quantité livrée inconnue.")
        elif not deliveries and not article["returns"]:
            checks["invoiced_vs_delivered"] = check(
                "review", "Aucune livraison de cet article dans les bons sélectionnés : situation à examiner "
                "(sélection éventuellement incomplète).", invoiced=invoiced_total)
        elif None in (delivered, invoiced_total):
            checks["invoiced_vs_delivered"] = check("not_checkable", "Quantité facturée ou livrée absente.")
        else:
            difference = cumulative - delivered
            over = difference > allowance(delivered, "quantity_tolerance")
            status = "discrepancy" if over else "ok"
            reason = ("Quantité facturée supérieure à la quantité livrée." if over else
                      "Facturation partielle de la quantité livrée." if difference < 0 else
                      "Écart dans la tolérance configurée." if difference > 0 else None)
            if over and prior and invoiced_total <= delivered:
                status, reason = "review", ("Avec les factures déjà enregistrées, le total dépasse les livraisons "
                                            "sélectionnées : bons antérieurs peut-être non sélectionnés.")
            if suggested_delivery:
                status, reason = "review", (reason or "") + " Livraison rattachée par désignation seulement."
            checks["invoiced_vs_delivered"] = check(status, reason and reason.strip(), invoiced=cumulative,
                                                    delivered=delivered, difference=difference)

        # Quantité livrée / commandée : une livraison partielle est une situation normale possible.
        if not units_ok or None in (delivered, ordered) or article["ambiguous_deliveries"]:
            checks["delivered_vs_ordered"] = check("not_checkable", "Quantité livrée ou commandée inconnue.")
        else:
            difference = delivered - ordered
            over = difference > allowance(ordered, "over_delivery_tolerance")
            status = "discrepancy" if over else "partial" if difference < 0 else "ok"
            reason = {"discrepancy": "Livraison supérieure à la commande.",
                      "partial": "Livraison partielle : situation possible, pas une anomalie en soi."}.get(status)
            checks["delivered_vs_ordered"] = check(status, reason, delivered=delivered, ordered=ordered,
                                                   difference=difference)
    elif context["require_delivery"]:
        checks["invoiced_vs_delivered"] = check("review", "Aucun bon de livraison trouvé : réception non vérifiée.",
                                                invoiced=invoiced_total)

    if not units_ok or None in (invoiced_total, ordered):
        checks["invoiced_vs_ordered"] = check("not_checkable", "Quantité facturée ou commandée inconnue.")
    else:
        difference = cumulative - ordered
        over = difference > allowance(ordered, "quantity_tolerance")
        reason = None
        if over:
            reason = "Quantité facturée supérieure à la commande."
            if prior:
                reason = ("Quantité déjà facturée sur cette commande : le cumul dépasse la commande "
                          "(double facturation probable).")
        checks["invoiced_vs_ordered"] = check("discrepancy" if over else "ok", reason,
                                              invoiced=cumulative, ordered=ordered, difference=difference)


def credit_checks(checks, article, credited, prior, units_ok):
    """Avoir : on ne crédite pas plus que ce qui a été facturé, ni plus que ce qui a été retourné."""
    returned = total([dec(d["line"].get("delivered_quantity")) for d in article["returns"]]) \
        if article["returns"] else None
    if not units_ok or credited is None:
        checks["invoiced_vs_ordered"] = check("not_checkable", "Quantité créditée inconnue.")
    elif not prior:
        checks["invoiced_vs_ordered"] = check("review", "Aucune facture enregistrée sur cette commande pour cet "
                                              "article : avoir à rattacher manuellement.", invoiced=credited)
    else:
        difference = credited - prior
        checks["invoiced_vs_ordered"] = check("discrepancy" if difference > 0 else "ok",
                                              "Avoir supérieur à la quantité facturée." if difference > 0 else None,
                                              invoiced=credited, ordered=prior, difference=difference)
    if returned is not None and credited is not None:
        difference = credited - returned
        checks["invoiced_vs_delivered"] = check(
            "discrepancy" if difference > 0 else "ok",
            "Avoir supérieur à la quantité retournée." if difference > 0 else None,
            invoiced=credited, delivered=returned, difference=difference)


def evaluate(entry, article, context):
    line, reasons = entry["line"], []
    order_lines, deliveries = article["order_lines"], article["deliveries"]
    invoiced = dec(line.get("quantity"))
    invoiced_total = total([dec(e["line"].get("quantity")) for e in article["invoice"]])
    ordered = total([dec(l.get("ordered_quantity")) for l in order_lines])
    delivered = total([dec(d["line"].get("delivered_quantity")) for d in deliveries]) if deliveries else None
    if article["returns"]:
        returned = total([dec(d["line"].get("delivered_quantity")) for d in article["returns"]])
        delivered = None if returned is None or (deliveries and delivered is None) \
            else (delivered or Decimal(0)) - returned
    prior = article["prior"]
    checks = {"unit": unit_check(line, article), "currency": context["currency_check"]}
    units_ok = checks["unit"]["status"] != "discrepancy"
    if context["kind"] == "credit_note":
        credit_checks(checks, article, invoiced_total, prior, units_ok)
    else:
        quantity_checks(checks, context, article, invoiced_total, prior, ordered, delivered, units_ok)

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
        within = abs(difference) <= price_tolerance(
            currency, order_net, dec(line.get("unit_price")), *[dec(l.get("unit_price")) for l in order_lines])
        checks["unit_price"] = check(
            "ok" if within else "discrepancy",
            None if within else
            "Prix facturé supérieur au prix commandé." if difference > 0 else "Prix facturé inférieur au prix commandé.",
            invoice_net_unit_price=price_text(invoice_net),
            order_net_unit_price=price_text(order_net),
            difference=price_text(difference))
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
    if context["mode"] != "three_way" or context["kind"] == "credit_note":
        pass
    elif not declared:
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
    if context["supplier_check"]["status"] != "ok":
        checks["supplier"] = context["supplier_check"]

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
    if prior:
        quantities["previously_invoiced"] = text(prior)
    return checks, reasons, quantities


def decide(method, checks, reasons, link_quality):
    if method == "none":
        return "unmatched"
    if method == "charge":
        return "review"
    if method == "ambiguous":
        return "ambiguous"
    if method in ("description_suggestion", "description_similarity"):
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


def not_matchable(invoice, documents, reasons, anomalies=(), extra=None):
    return {"version": VERSION, "status": "not_matchable", "requires_review": True, "financial_approval": False,
            "automatic_decision": None, "persisted": False, "notice": NOTICE, **(extra or {}), "score": 0,
            "invoice_source": invoice.get("source"), "documents": documents,
            "reasons": reasons, "lines": [], "summary": None, "anomalies": list(anomalies), "impossible_checks": [],
            "allocations": []}


def anomaly(code, message, kind="review", **where):
    return {"code": code, "kind": kind, "message": message, **where}


def supplier_control(invoice, orders, notes):
    """(contrôle de ligne, anomalies) : seuls des noms LUS sur les documents sont comparés ; le nom saisi à
    l'import est un libellé libre, il ne prouve rien."""
    reference_name, anomalies = invoice.get("supplier"), []
    others = [("Bon de commande", o) for o in orders] + [("Bon de livraison", n) for n in notes]
    if not reference_name:
        reference_name = next((o.get("supplier") for _, o in others if o.get("supplier")), None)
    worst_status = "ok"
    for label, document in others:
        value = document.get("supplier")
        if not reference_name or same_supplier(reference_name, value):
            continue
        kind = "discrepancy" if invoice.get("supplier") else "review"
        worst_status = "discrepancy" if kind == "discrepancy" or worst_status == "discrepancy" else "review"
        anomalies.append(anomaly("supplier_mismatch", f"{label} n° {document['document_id']} au nom de « {value} » "
                                 f"alors que la référence du dossier est « {reference_name} ».", kind,
                                 document_id=document["document_id"]))
    reason = None if worst_status == "ok" else "Fournisseurs différents entre les documents."
    return check(worst_status, reason), anomalies


SIGN_ISSUES = ("out_of_range", "negative_amount")


def only_signs(extraction):
    """Extraction d'avoir « partielle » uniquement à cause des signes négatifs : aucun autre avertissement."""
    code = "(?:" + "|".join(SIGN_ISSUES) + ")"
    warnings = extraction.get("warnings") or []
    return bool(warnings) and all(re.fullmatch(rf"Ligne \d+ : confiance \w+ \({code}(?:, {code})*\)\.", w)
                                  for w in warnings)


def credit_line(line):
    """Ligne d'avoir : les montants négatifs sont la convention d'écriture, pas une erreur de lecture."""
    values = {k: (str(abs(Decimal(line[k]))) if line.get(k) is not None else None)
              for k in ("quantity", "unit_price", "line_total")}
    issues = [i for i in line.get("issues", []) if i not in SIGN_ISSUES]
    confidence = "high" if line.get("issues") and not issues else line.get("confidence")
    return {**line, **values, "issues": issues, "confidence": confidence}


def allocate(articles, credit):
    """Quantités de cette facture réparties sur les commandes (dans l'ordre), pour les factures suivantes."""
    allocations = []
    for article in articles.values():
        quantity = total([dec(e["line"].get("quantity")) for e in article["invoice"]])
        if quantity is None:
            continue
        ordered_by_order = {}
        for line in article["order_lines"]:
            key = line.get("document_id")
            ordered_by_order[key] = ordered_by_order.get(key, Decimal(0)) + (dec(line.get("ordered_quantity"))
                                                                             or Decimal(0))
        remaining = quantity
        items = list(ordered_by_order.items())
        for position, (order_id, ordered) in enumerate(items):
            prior = article["prior_by_order"].get(order_id, Decimal(0))
            room = prior if credit else max(ordered - prior, Decimal(0))
            part = remaining if position == len(items) - 1 else min(remaining, room)
            remaining -= part
            if part:
                allocations.append({"purchase_order_document_id": order_id, "article_key": article["key"],
                                    "quantity": text(-part if credit else part)})
    return allocations


def amounts_summary(results, currency):
    """Montant HT des lignes facturées face au même volume au prix de commande (si tout est calculable)."""
    invoiced, expected = [], []
    for result in results:
        amount = result["checks"].get("amount", {})
        invoiced.append(dec(amount.get("invoice_line_total")))
        expected.append(dec(amount.get("expected_at_order_price")))
    billed, at_order = total(invoiced), total(expected)
    return {"currency": currency, "lines_amount": text(billed), "amount_at_order_price": text(at_order),
            "difference": None if None in (billed, at_order) else text(billed - at_order)}


def line_score(method, checks, link_quality, notes_similarity=None):
    """Confiance dans le rattachement (0 à 100). Un écart démontré ne la diminue pas : c'est un fait établi."""
    base = {"reference": 100, "description_suggestion": 70, "description_similarity": 55}.get(method, 0)
    factors = [{"label": {"reference": "Référence produit identique",
                          "description_suggestion": "Désignation identique, sans référence",
                          "description_similarity": "Désignation ressemblante"}.get(method, "Aucun rattachement"),
                "points": base}]
    if base:
        for name, c in checks.items():
            if c["status"] in ("review", "not_checkable"):
                factors.append({"label": CHECK_LABELS.get(name, name) + " : non prouvé", "points": -10})
        if link_quality != "verified" and "document_link" not in [n for n, c in checks.items()
                                                                 if c["status"] == "review"]:
            factors.append({"label": "Lien entre documents non vérifié", "points": -10})
    return max(0, min(100, sum(f["points"] for f in factors))), factors


def match_documents(invoice, purchase_order, delivery_notes, *, history=None, require_delivery=False,
                    unselected_deliveries=()):
    """invoice : {document_id, extraction (A1), order_reference, + indices facultatifs : supplier, invoice_number,
    kind (invoice|credit_note), cancelled, duplicate_of, totals} ; purchase_order : {document_id, extraction (B1)}
    ou liste de commandes ; delivery_notes : [{document_id, extraction (B1), kind (delivery|return)}] ;
    history : {(commande, article): quantité déjà facturée par d'autres factures enregistrées}.
    Fonction pure, sans accès base ni fichier."""
    rules = matching_rules.load()
    history = history or {}
    ignored = []
    invoice = without_empty_lines(invoice, "invoice", ignored)
    orders = [without_empty_lines(o, "purchase_order", ignored)
              for o in (purchase_order if isinstance(purchase_order, list) else [purchase_order])]
    delivery_notes = [without_empty_lines(n, "delivery_note", ignored) for n in delivery_notes]
    order_extractions = [o["extraction"] for o in orders]
    numbers = [e.get("document_number") for e in order_extractions]
    invoice_reference = invoice["order_reference"]
    kind = invoice.get("kind") or "invoice"

    anomalies, blocking = [], []
    if len(orders) == 1:
        status, reason = link_status(invoice_reference["status"], invoice_reference["value"], numbers[0])
    else:
        read = {ref_key(c) for c in invoice_reference["candidates"]}
        selected = {ref_key(n) for n in numbers} - {None}
        if read and read == selected and len(selected) == len(orders):
            status, reason = "verified", "Toutes les commandes sélectionnées sont citées sur la facture."
        elif read and selected and not read & selected:
            status, reason = "contradictory", "La facture cite d'autres commandes que celles sélectionnées."
        else:
            status, reason = "unverified", ("Les références de la facture et les commandes sélectionnées ne se "
                                            "correspondent pas toutes.")
    documents = [{"role": "invoice", "document_id": invoice["document_id"],
                  "extraction_status": invoice["extraction"]["status"],
                  "order_reference": invoice_reference["value"],
                  "order_reference_candidates": invoice_reference["candidates"], "link": status, "link_reason": reason,
                  "supplier": invoice.get("supplier"), "document_number": invoice.get("invoice_number")}]
    documents += [{"role": "purchase_order", "document_id": o["document_id"],
                   "extraction_status": o["extraction"]["status"], "document_number": number,
                   "supplier": o.get("supplier") or o.get("declared_supplier")}
                  for o, number in zip(orders, numbers)]

    known_numbers = {ref_key(n) for n in numbers} - {None}
    usable, excluded, seen = [], [], []
    for note in delivery_notes:
        extraction = note["extraction"]
        reference = extraction.get("purchase_order_reference")
        number = next((n for n in numbers if n and ref_key(n) == ref_key(reference)), numbers[0])
        if reference and len(orders) > 1 and ref_key(reference) not in known_numbers:
            number = ", ".join(n for n in numbers if n) or None
        dn_status, dn_reason = link_status("found" if reference else "absent", reference, number)
        returned = note.get("kind") == "return"
        documents.append({"role": "delivery_note", "document_id": note["document_id"],
                          "document_number": extraction.get("document_number"),
                          "extraction_status": extraction["status"], "order_reference": reference,
                          "link": dn_status, "link_reason": dn_reason, "is_return": returned,
                          "supplier": note.get("supplier") or note.get("declared_supplier")})
        label = f"document {note['document_id']}"
        fingerprint = (ref_key(extraction.get("document_number")), returned,
                       tuple((ref_key(l.get("reference")), desc_key(l.get("description")), l.get("delivered_quantity"))
                             for l in extraction["lines"]))
        if note.get("cancelled"):
            excluded.append(label)
            anomalies.append(anomaly("document_cancelled", f"Bon de livraison n° {note['document_id']} annulé : "
                                     "exclu des preuves.", document_id=note["document_id"]))
        elif extraction["status"] == "abstained":
            excluded.append(label)
            anomalies.append(anomaly("delivery_note_not_readable", "Bon de livraison non exploitable (abstention de "
                                     "l'extraction) : exclu.", document_id=note["document_id"]))
        elif dn_status == "contradictory":
            excluded.append(label)
            anomalies.append(anomaly("delivery_note_other_order", dn_reason + " Exclu des preuves.", "discrepancy",
                                     document_id=note["document_id"]))
        elif fingerprint[0] and fingerprint in seen:
            excluded.append(label)
            anomalies.append(anomaly("duplicate_delivery_note", f"Bon de livraison {extraction['document_number']} "
                                     "présent deux fois : compté une seule fois.", document_id=note["document_id"]))
        else:
            if fingerprint[0] and any(s[0] == fingerprint[0] and s[1] == returned for s in seen):
                anomalies.append(anomaly("duplicate_delivery_number", f"Deux bons différents portent le numéro "
                                         f"{extraction['document_number']}.", document_id=note["document_id"]))
            seen.append(fingerprint)
            usable.append(note)

    mode = "three_way" if delivery_notes else "two_way"
    missing = []
    if not usable and kind != "credit_note" and (require_delivery or delivery_notes):
        missing.append("delivery_note")
    if require_delivery and mode == "two_way":
        anomalies.append(anomaly("missing_delivery_note", "Aucun bon de livraison ne correspond à cette facture : "
                                 "réception non vérifiée."))
    if unselected_deliveries and mode == "two_way":
        listed = ", ".join(f"n° {i}" for i in unselected_deliveries)
        anomalies.append(anomaly("delivery_note_not_selected", f"Des bons de livraison citent cette commande mais "
                                 f"ne sont pas sélectionnés (document {listed}) : réception non vérifiée."))
    extra = {"mode": mode, "kind": kind, "supplier": invoice.get("supplier"),
             "invoice_number": invoice.get("invoice_number"), "currency": invoice["extraction"].get("currency"),
             "missing_documents": missing, "rules_version": rules["version"], "ignored_empty_lines": ignored}

    reasons = []
    if invoice["extraction"]["status"] == "abstained":
        reasons.append("Lignes de facture non extraites : " + (invoice["extraction"].get("message") or "abstention."))
    for extraction in order_extractions:
        if extraction["status"] == "abstained":
            reasons.append("Bon de commande non extrait : " + (extraction.get("message") or "abstention."))
    if reasons:
        return not_matchable(invoice, documents, reasons, anomalies, extra)

    if kind == "credit_note" and only_signs(invoice["extraction"]):
        invoice = {**invoice, "extraction": {**invoice["extraction"], "status": "complete"}}
    if invoice.get("cancelled"):
        blocking.append(anomaly("document_cancelled", "Facture marquée annulée : aucun rapprochement confirmable.",
                                "discrepancy", document_id=invoice["document_id"]))
    for order_document in orders:
        if order_document.get("cancelled"):
            blocking.append(anomaly("document_cancelled", f"Bon de commande n° {order_document['document_id']} "
                                    "marqué annulé.", "discrepancy", document_id=order_document["document_id"]))
    if invoice.get("duplicate_of"):
        others = ", ".join(f"n° {i}" for i in invoice["duplicate_of"])
        blocking.append(anomaly("duplicate_invoice", "Même numéro de facture et même fournisseur que le document "
                                f"{others} : double facturation probable.", "discrepancy",
                                document_id=invoice["document_id"]))
    anomalies += blocking

    links = [d["link"] for d in documents if "link" in d]
    if "contradictory" in links:
        link_quality = "contradictory"
    elif all(l == "verified" for l in links):
        link_quality = "verified"
    else:
        link_quality = "unverified"
    if status == "contradictory":
        anomalies.append(anomaly("invoice_other_order", reason + " Aucun rapprochement confirmé possible.",
                                 "discrepancy", document_id=invoice["document_id"]))
    link_check = check({"verified": "ok", "contradictory": "discrepancy"}.get(link_quality, "review"),
                       None if link_quality == "verified" else
                       "Rattachement documentaire " + {"contradictory": "contradictoire.",
                                                        "unverified": "non vérifié : revue humaine requise."}[link_quality])
    if link_quality == "contradictory":
        link_check["status"] = "review"  # la contradiction est déjà une anomalie du dossier ; elle bloque la ligne

    invoice_currency = invoice["extraction"].get("currency")
    order_currencies = {e.get("currency") for e in order_extractions}
    order_currency = next(iter(order_currencies)) if len(order_currencies) == 1 else None
    if len(order_currencies - {None}) > 1:
        currency_check = check("discrepancy", "Les commandes sélectionnées sont en devises différentes.",
                               invoice=invoice_currency)
        anomalies.append(anomaly("currency_mismatch", "Commandes en devises différentes : aucune conversion.",
                                 "discrepancy"))
    elif None in (invoice_currency, order_currency):
        currency_check = check("not_checkable", "Devise non identifiée sur la facture ou la commande.",
                               invoice=invoice_currency, order=order_currency)
    elif invoice_currency != order_currency:
        currency_check = check("discrepancy", "Devises différentes.", invoice=invoice_currency, order=order_currency)
        anomalies.append(anomaly("currency_mismatch", f"Facture en {invoice_currency}, commande en {order_currency} : "
                                 "aucune conversion.", "discrepancy"))
    else:
        currency_check = check("ok", invoice=invoice_currency, order=order_currency)

    supplier_check, supplier_anomalies = supplier_control(invoice, orders, usable)
    anomalies += supplier_anomalies

    order_lines = [{**line, "document_id": o["document_id"]} for o in orders for line in o["extraction"]["lines"]]
    articles = build_articles(order_lines)
    for article in articles.values():
        article["returns"] = []
        article["prior_by_order"] = {o["document_id"]: history[(o["document_id"], article["key"])]
                                     for o in orders if (o["document_id"], article["key"]) in history}
        article["prior"] = sum(article["prior_by_order"].values(), Decimal(0))
    entries = []
    for line in invoice["extraction"]["lines"]:
        if kind == "credit_note":
            line = credit_line(line)
        method, candidates, notes = locate(articles, line)
        if method == "none" and charge_kind(line):
            method = "charge"
        entry = {"line": line, "method": method, "candidates": candidates, "notes": notes}
        if method in ATTACHED:
            candidates[0]["invoice"].append(entry)
        entries.append(entry)
    unmatched_deliveries = []
    for note in usable:
        for line in note["extraction"]["lines"]:
            if note.get("kind") == "return" and line.get("delivered_quantity") is not None:
                line = {**line, "delivered_quantity": str(abs(Decimal(line["delivered_quantity"])))}
            method, candidates, notes = locate(articles, line)
            delivery = {"document_id": note["document_id"], "document_number": note["extraction"].get("document_number"),
                        "line": line, "method": method}
            if method in ATTACHED:
                candidates[0]["returns" if note.get("kind") == "return" else "deliveries"].append(delivery)
            elif method == "ambiguous":
                for article in candidates:
                    article["ambiguous_deliveries"].append(delivery)
                unmatched_deliveries.append(delivery)
            else:
                unmatched_deliveries.append(delivery)
                anomalies.append(anomaly("delivered_not_ordered", f"Article livré absent de la commande : "
                                         f"{line.get('description')!r}.", document_id=note["document_id"],
                                         line_number=line.get("line_number")))

    source = invoice.get("source") or {}
    source_blocking, source_review = list(source.get("blocking", [])), list(source.get("review", []))
    for message in source_blocking + source_review:
        anomalies.append(anomaly("invoice_source_blocking" if message in source_blocking else "invoice_source_review",
                                 message, document_id=invoice["document_id"]))
    for check_ in invoice["extraction"].get("checks", []):
        if check_.get("code") == "subtotal_ht_vs_lines" and check_.get("status") == "mismatch":
            anomalies.append(anomaly("invoice_subtotal_gap", "Le total HT diffère de la somme des lignes "
                                     f"({check_.get('document')} contre {check_.get('calculated')}) : frais, remise "
                                     "globale ou erreur non rattachés à une ligne."))
    totals = invoice.get("totals") or {}
    amounts = [dec(totals.get(k)) for k in ("subtotal_ht", "vat_amount", "total_ttc")]
    if None not in amounts and amounts[0] + amounts[1] != amounts[2]:
        anomalies.append(anomaly("invoice_totals_inconsistent", f"HT {amounts[0]} + TVA {amounts[1]} différent du "
                                 f"TTC {amounts[2]} : autre taxe, frais ou erreur à vérifier."))
    context = {"currency_check": currency_check, "link_check": link_check, "excluded_deliveries": excluded,
               "source_reasons": source_blocking + source_review, "rules": rules, "mode": mode, "kind": kind,
               "require_delivery": require_delivery and kind != "credit_note", "supplier_check": supplier_check,
               "document_status": {"invoice": invoice["extraction"]["status"],
                                   **{("purchase_order" if len(orders) == 1 else f"purchase_order {o['document_id']}"):
                                      o["extraction"]["status"] for o in orders},
                                   **{f"delivery_note {n['document_id']}": n["extraction"]["status"] for n in usable}}}
    results, impossible = [], []
    for entry in entries:
        line, method = entry["line"], entry["method"]
        justification = list(entry["notes"])
        if method in ATTACHED:
            article = entry["candidates"][0]
            checks, reasons, quantities = evaluate(entry, article, context)
            order_view = [order_line_view(l) for l in article["order_lines"]]
            delivery_views = [delivery_view(d) for d in article["deliveries"] + article["returns"]]
            justification.append("Rattachement par référence exacte « %s »." % article["reference"]
                                 if method == "reference" else
                                 "Suggestion par désignation normalisée identique : validation humaine obligatoire."
                                 if method == "description_suggestion" else
                                 "Suggestion par désignation approchante : validation humaine obligatoire.")
        else:
            checks, reasons, order_view, delivery_views = {}, [], [], []
            quantities = {"invoiced": line.get("quantity"), "invoiced_cumulative": None, "ordered": None,
                          "delivered": None}
            justification.append(
                "Frais ou remise non prévus à la commande : justification requise." if method == "charge" else
                "Article absent de la commande." if method == "none" else
                "Plusieurs lignes de commande possibles : aucun choix automatique.")
        status = decide(method, checks, reasons, link_quality)
        if status == "matched":
            justification.append("Référence prouvée, quantités, prix, devise, unité et rattachement vérifiés.")
        justification += reasons + [f"{CHECK_LABELS.get(name, name)} : {c['reason']}" for name, c in checks.items()
                                    if c["status"] != "ok" and c.get("reason")]
        for name, c in checks.items():
            if c["status"] == "not_checkable":
                impossible.append({"invoice_line": line.get("line_number"), "check": name,
                                   "label": CHECK_LABELS.get(name, name), "reason": c.get("reason")})
            if c["status"] == "discrepancy" and name not in ("currency", "document_link", "supplier"):
                anomalies.append(anomaly(f"{name}_discrepancy", c.get("reason"), "discrepancy",
                                         invoice_line=line.get("line_number")))
        if method == "none":
            anomalies.append(anomaly("invoiced_not_ordered", "Article facturé absent de la commande : "
                                     f"{line.get('description')!r}.", "discrepancy",
                                     invoice_line=line.get("line_number")))
        if method == "charge":
            anomalies.append(anomaly("additional_charge", f"Frais ou remise hors commande : {line.get('description')!r} "
                                     f"({line.get('line_total')}).", invoice_line=line.get("line_number")))
        score, factors = line_score(method, checks, link_quality)
        results.append({
            "invoice_line": {k: line.get(k) for k in ("id", "provenance", "line_number", "reference", "description",
                                                     "quantity", "unit",
                                                     "unit_price", "discount_percent", "line_total", "confidence",
                                                     "source")},
            "match_method": method,
            "score": score, "score_factors": factors,
            "order_lines": order_view if method == "reference" else [],
            "suggested_order_lines": order_view if method in ("description_suggestion", "description_similarity") else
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

    if not results:
        return not_matchable(invoice, documents, ["Aucune ligne de facture à rapprocher."], anomalies, extra)
    invoiced_keys = {id(e["candidates"][0]) for e in entries if e["method"] in ATTACHED}
    not_invoiced = [order_line_view(l) for a in articles.values() if id(a) not in invoiced_keys for l in a["order_lines"]]
    statuses = Counter(r["status"] for r in results)
    any_discrepancy = statuses["discrepancy"] or any(a["kind"] == "discrepancy" for a in anomalies)
    all_complete = all(s == "complete" for s in context["document_status"].values())
    if link_quality == "contradictory" or source_blocking or blocking:
        dossier = "blocked"
    elif any_discrepancy:
        dossier = "discrepancies"
    elif (statuses["matched"] == len(results) and link_quality == "verified" and all_complete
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
        **extra,
        "score": int(sum(r["score"] for r in results) / len(results)),
        "invoice_source": invoice.get("source"),
        "documents": documents,
        "summary": {
            "arithmetic": {"invoice": arithmetic_status(invoice["extraction"]),
                           "purchase_order": arithmetic_status(order_extractions[0]),
                           "invoice_lines": dict(Counter((l.get("checks") or {}).get("arithmetic", {})
                                                         .get("status", "not_checkable")
                                                         for l in invoice["extraction"]["lines"]))},
            "product_matching": {"by_method": dict(Counter(r["match_method"] for r in results)),
                                 "by_status": dict(statuses),
                                 "order_lines_not_invoiced": not_invoiced,
                                 "delivery_lines_not_matched": [delivery_view(d) for d in unmatched_deliveries]},
            "quantity_consistency": by_check(("invoiced_vs_delivered", "delivered_vs_ordered", "invoiced_vs_ordered")),
            "price_consistency": by_check(("unit_price", "amount", "currency")),
            "document_link": {"quality": link_quality, "excluded_delivery_notes": excluded},
            "amounts": amounts_summary(results, currency_check.get("invoice")),
        },
        "lines": results,
        "anomalies": anomalies,
        "impossible_checks": impossible,
        "allocations": allocate(articles, kind == "credit_note"),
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
