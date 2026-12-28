"""Références qui accompagnent une facture de services : client, contrat, compteur (fonction pure).

Informatives seulement : elles ne sont ni le numéro de facture, ni un champ rapproché. Une valeur n'est retenue
que si son libellé est imprimé, qu'elle est lue avec assurance et qu'une seule valeur répond à ce libellé.
"""

import re
import unicodedata

MIN_CONFIDENCE = 0.80
LABELS = {
    "client_reference": r"(?:r[eé]f(?:[eé]rence)?\.?|n[°o]?\.?|num[eé]ro|code|identifiant)\s*(?:du\s+)?(?:client|abonn[eé])"
                        r"|(?:client|customer)\s*(?:ref(?:erence)?|number|no\.?|id)\b|رقم\s*الزبون",
    "contract_reference": r"(?:r[eé]f(?:[eé]rence)?\.?|n[°o]?\.?|num[eé]ro)\s*(?:de\s+)?(?:contrat|police)"
                          r"|contract\s*(?:ref(?:erence)?|number|no\.?)|رقم\s*العقد",
    "meter_reference": r"(?:r[eé]f(?:[eé]rence)?\.?|n[°o]?\.?|num[eé]ro)\s*(?:de\s+|du\s+)?compteur"
                       r"|meter\s*(?:number|no\.?|serial)|رقم\s*العداد",
}
# Après le libellé : ponctuation facultative puis la référence, d'un seul tenant, avec au moins trois chiffres.
VALUE = re.compile(r"^\s*[:=#\-–.°]*\s*([A-Z0-9][A-Z0-9\-/.]{2,28}[A-Z0-9])(?![A-Za-z0-9])")


def references(pages: list[dict]) -> list[dict]:
    seen: dict[str, dict[str, dict]] = {}
    for page in pages:
        for line in page["lines"]:
            text, spans, position = "", [], 0
            for token in line:
                if text:
                    text += " "
                spans.append((len(text), len(text) + len(token["text"]), token))
                text += token["text"]
            folded = "".join(unicodedata.normalize("NFD", c)[0] for c in text)
            for kind, pattern in LABELS.items():
                label = re.search(pattern, text, re.IGNORECASE) or re.search(pattern, folded, re.IGNORECASE)
                if not label:
                    continue
                value = VALUE.match(text[label.end():])
                if not value or sum(c.isdigit() for c in value.group(1)) < 3:
                    continue
                if re.fullmatch(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d+[.,]\d{2}", value.group(1)):
                    continue                                   # une date ou un montant, pas une référence
                start = label.end() + value.start(1)
                end = label.end() + value.end(1)
                used = [t for a, b, t in spans if a < end and b > start]
                confidence = min((t["conf"] if t["conf"] is not None else 1.0) for t in used)
                if confidence < MIN_CONFIDENCE:
                    continue
                seen.setdefault(kind, {})[value.group(1)] = {
                    "kind": kind, "value": value.group(1), "page": page["number"], "confidence": confidence,
                    "value_box": [min(t["box"][0] for t in used), min(t["box"][1] for t in used),
                                  max(t["box"][2] for t in used), max(t["box"][3] for t in used)]}
    return [next(iter(values.values())) for values in seen.values() if len(values) == 1]
