"""Fournisseur et client sans libellé explicite, à partir des blocs de texte et de leur contexte (fonctions pures).

Aucun nom, aucun domaine, aucun modèle de facture n'est codé. Règles générales, et abstention au moindre doute :
- client : un bloc « nom puis adresse » sans coordonnées de contact ni forme juridique, alors que l'émetteur est
  identifiable ailleurs sur la page (site, courriel, téléphone, mention légale) ou déjà connu ;
- fournisseur : une raison sociale (forme juridique ou mot d'organisation) CORROBORÉE par le domaine du site ou du
  courriel (initiales ou mot distinctif), par sa répétition, ou par une mention légale voisine.
"""

import re
import unicodedata
from collections import Counter
from statistics import median

MIN_NAME_CONFIDENCE = 0.85
CUSTOMER_AREA = 0.65          # le bloc du destinataire est dans le haut de la page
HEADER_AREA = 0.10            # au-dessus : en-tête de l'émetteur
COLUMN_GAP = 1.6              # en hauteurs de ligne : au-delà, deux colonnes
BLOCK_GAP = 1.8               # interligne maximal à l'intérieur d'un bloc

LEGAL_FORM = re.compile(r"(?<![\w.])(?:S\.?A\.?R\.?L\.?(?:\s?AU)?|S\.?A\.?S\.?|S\.?N\.?C\.?|S\.?A\.?|LLC|Ltd\.?|Limited|GmbH|PLC|Inc\.?)(?!\w)")
ORGANISATION = re.compile(r"^(?:soci[eé]t[eé]|compagnie|r[eé]gie|office|agence|[eé]tablissements?|ets|entreprise|cabinet|groupe|coop[eé]rative)\b",
                          re.IGNORECASE)
ADDRESS = re.compile(r"\b(?:rue|avenue|av|boulevard|bd|route|impasse|all[eé]e|chemin|lotissement|quartier|r[eé]sidence|"
                     r"immeuble|imm|appartement|appt?|[eé]tage|etg|derb|hay|street|road|floor|suite|bp)\b\.?|\b\d{5}\b", re.IGNORECASE)
CONTACT = re.compile(r"@|www\.|https?:|\bt[eé]l\b|t[eé]l[eé]phone|\bphone\b|\bfax\b|client[eè]le|si[eè]ge|capital|"
                     r"\bR\.?C\.?(?!\w)|\bICE\b|patente|\bCNSS\b|siret", re.IGNORECASE)
MONEY = re.compile(r"\d[.,]\d{2}(?!\d)")
RECIPIENT = re.compile(r"\bclient\b|factur[eé]\s+[aà]|destinataire|bill(?:ed)?\s+to|ship\s+to|livr[eé]\s+[aà]", re.IGNORECASE)
# Mentions que seul l'émetteur imprime (l'ICE et le RC figurent aussi pour le client).
ISSUER_MENTION = re.compile(r"si[eè]ge|capital", re.IGNORECASE)
# Coordonnées qu'un émetteur imprime avec son nom (l'ICE et le RC figurent aussi pour le client).
OWN_CONTACT = re.compile(r"@|www\.|https?:|\bt[eé]l\b|t[eé]l[eé]phone|\bphone\b|\bfax\b|si[eè]ge|capital|patente", re.IGNORECASE)
# Blocs « nom puis adresse » qui ne sont pas le destinataire : banque, chantier, interlocuteur, lieu.
NOT_A_RECIPIENT = re.compile(r"\b(?:banque|bank|agence|compte|rib|iban|swift|chantier|magasin|boutique|entrep[oô]t|"
                             r"d[eé]p[oô]t|conseiller|commercial|vendeur|g[eé]rant|interlocuteur|contact)\b", re.IGNORECASE)
CIVILITY = re.compile(r"^(?:M\.|Mr\.?|Mme\.?|Mlle\.?|Monsieur|Madame)\s+", re.IGNORECASE)
# Mots de structure d'une facture : une ligne qui en contient n'est pas un nom.
STRUCTURE = re.compile(r"\b(?:facture|facturation|invoice|date|r[eé]f[eé]rence|total|montant|avis|votre|p[eé]riode|client|"
                       r"consommation|mode|r[eè]glement|paiement|page|description|d[eé]signation|quantit[eé]|prix|tva|ht|ttc|"
                       r"taxes?|net|payer|bon|commande|livraison|bill|ship|amount|due|messages?|contrat)\b", re.IGNORECASE)
NAME = re.compile(r"[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÿ'’\-]*(?: [A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÿ'’\-.]*){1,4}")
DOMAIN = re.compile(r"(?:www\.|https?://(?:www\.)?|@)([a-z0-9][a-z0-9\-]{1,40})\.[a-z]{2,24}(?![a-z0-9])", re.IGNORECASE)
PUBLIC_DOMAINS = {"gmail", "yahoo", "hotmail", "outlook", "live", "orange", "menara", "free", "wanadoo", "icloud"}
SMALL_WORDS = {"de", "du", "des", "la", "le", "les", "et", "d", "l", "en", "au", "aux", "of", "the", "and"}


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c)).lower()


def segments(page: dict) -> list[dict]:
    """Morceaux de ligne séparés par un saut de colonne : texte, boîte, confiance la plus faible."""
    found = []
    for line in page["lines"]:
        if not line:
            continue
        height = max(median(t["box"][3] - t["box"][1] for t in line), 1.0)
        group = [line[0]]
        for token in line[1:] + [None]:
            if token is not None and token["box"][0] - group[-1]["box"][2] <= COLUMN_GAP * height:
                group.append(token)
                continue
            scores = [t["conf"] for t in group if t["conf"] is not None]
            found.append({"text": " ".join(t["text"] for t in group).strip(" |*•·-–—_:"), "height": height,
                          "box": [min(t["box"][0] for t in group), min(t["box"][1] for t in group),
                                  max(t["box"][2] for t in group), max(t["box"][3] for t in group)],
                          "conf": min(scores) if scores else 1.0, "page": page["number"]})
            group = [token] if token is not None else []
    return [item for item in found if item["text"]]


def blocks(items: list[dict]) -> list[list[dict]]:
    """Morceaux empilés, alignés à gauche ou centrés l'un sous l'autre."""
    result: list[list[dict]] = []
    for item in sorted(items, key=lambda s: (s["box"][1], s["box"][0])):
        height = item["height"]
        for block in result:
            last = block[-1]
            gap = item["box"][1] - last["box"][3]
            aligned = (abs(item["box"][0] - block[0]["box"][0]) <= 2.0 * height
                       or abs((item["box"][0] + item["box"][2]) - (last["box"][0] + last["box"][2])) <= 3.0 * height)
            if -0.6 * height <= gap <= BLOCK_GAP * height and aligned:
                block.append(item)
                break
        else:
            result.append([item])
    return result


def _same_name(first: str, second: str) -> bool:
    """Même raison sociale, avec ou sans forme juridique ou mot d'organisation."""
    one, two = set(_words(first)), set(_words(second))
    return bool(one and two) and (one <= two or two <= one)


def _domains(pages: list[dict]) -> set[str]:
    return {d.lower() for page in pages for item in segments(page) for d in DOMAIN.findall(item["text"])
            if d.lower() not in PUBLIC_DOMAINS}


def looks_like_recipient(pages: list[dict], name: str) -> bool:
    """Un nom sans libellé est celui du destinataire quand son bloc a une adresse sans aucune coordonnée d'émetteur,
    sous l'en-tête, et que la page montre un autre émetteur (mention légale, ou site qui ne lui correspond pas)."""
    domains = _domains(pages)
    core = set(_words(name))
    if not core:
        return False
    shaped, other_issuer, elsewhere = False, False, False
    for page in pages:
        for block in blocks(segments(page)):
            joined = " ".join(item["text"] for item in block)
            holds = any(core <= set(_words(item["text"])) for item in block)
            if not holds:
                other_issuer = other_issuer or bool(ISSUER_MENTION.search(joined) and
                                                    any(LEGAL_FORM.search(item["text"]) for item in block))
                continue
            if (block[0]["box"][1] > HEADER_AREA * page["height"] and any(ADDRESS.search(i["text"]) for i in block[1:])
                    and not OWN_CONTACT.search(joined)):
                shaped = True
            else:
                elsewhere = True            # aussi écrit en en-tête, en pied ou avec ses coordonnées
    foreign_site = bool(domains) and not any(matches_domain(name, d) for d in domains)
    return shaped and not elsewhere and (other_issuer or foreign_site)


NAME_LABEL = re.compile(r"(?i)fournisseur|vendeur|[eé]metteur|client|acheteur|destinataire|supplier|vendor|seller|customer|buyer|"
                        r"from|to|lieferant|kunde|proveedor|cliente|soci[eé]t[eé]|facture|invoice|rechnung|factura")


_CODES = r"(?:EUR|USD|MAD|TND|JPY|CHF|GBP|CAD|DZD|EGP|SAR|AED|DHS?)"
AMOUNT_IN_NAME = re.compile(rf"\d[.,]\d{{2,3}}(?!\d)|\b{_CODES}\s*\d|\d\s*{_CODES}\b|€\s*\d|\d\s*€")


def doubtful_name(pages: list[dict], name: str) -> bool:
    """Valeur qui ne peut pas être affirmée comme nom : reste de libellé mal lu, référence, ou fragment d'une ligne
    coupée (la suite de la raison sociale est juste à côté, sur la même rangée)."""
    if sum(c.isalpha() for c in name) < 3:      # « ae » : bruit de lecture, pas un nom
        return True
    if re.search(r"[:=…|]|\.{3}|\s(?:SAR|SARI|SARt|SAR1)$", name) or re.fullmatch(r"[A-Z]{0,4}[-/]?\d[\d\-/.]{2,}", name.strip()):
        return True
    wanted = " ".join(name.split())
    for page in pages:
        tokens = [token for line in page["lines"] for token in line]
        for start in range(len(tokens)):
            group, joined = [], ""
            for token in tokens[start:]:   # un jeton vaut un mot (Tesseract) ou un bloc de mots (EasyOCR)
                group.append(token)
                joined = f"{joined} {token['text']}".strip()
                if len(joined) >= len(wanted):
                    break
            if joined != wanted:
                continue
            first, last = group[0], group[-1]
            height = max(last["box"][3] - last["box"][1], 1.0)
            for other in tokens:   # un mot collé à gauche, qui n'est pas un libellé : le début du nom manque
                overlap = min(first["box"][3], other["box"][3]) - max(first["box"][1], other["box"][1])
                gap = first["box"][0] - other["box"][2]
                if (other not in group and overlap > 0.5 * height and -0.2 * height <= gap <= 0.8 * height
                        and re.fullmatch(r"[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÿ'’\-]{2,}", other["text"])
                        and not NAME_LABEL.fullmatch(other["text"])):
                    return True
            for other in tokens:   # un mot collé à droite, qui n'est pas un libellé : la fin du nom manque
                overlap = min(last["box"][3], other["box"][3]) - max(last["box"][1], other["box"][1])
                gap = other["box"][0] - last["box"][2]
                if (other not in group and overlap > 0.5 * height and -0.2 * height <= gap <= 0.8 * height
                        and re.fullmatch(r"[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÿ'’\-]{2,}", other["text"])
                        and not NAME_LABEL.fullmatch(other["text"])):
                    return True
            for other in tokens:
                if other in group:
                    continue
                overlap = min(last["box"][3], other["box"][3]) - max(last["box"][1], other["box"][1])
                gap = other["box"][0] - last["box"][2]
                if overlap > 0.3 * height and 0 <= gap <= COLUMN_GAP * height and LEGAL_FORM.search(other["text"]):
                    return True
                if overlap > 0.3 * height and 0 <= gap <= COLUMN_GAP * height and not LEGAL_FORM.search(name):
                    follower = [t for t in tokens if t["box"][0] >= other["box"][0]
                                and abs(t["box"][1] - other["box"][1]) < height]
                    if any(LEGAL_FORM.search(t["text"]) for t in follower[:3]):
                        return True
    return False


def customer(pages: list[dict], supplier: str | None) -> dict | None:
    found, domains = {}, _domains(pages)
    for page in pages:
        grouped = blocks(segments(page))
        for block in grouped:
            head, rest = block[0], block[1:5]
            text = head["text"]
            name = CIVILITY.sub("", text).strip()
            if (not rest or head["box"][1] > CUSTOMER_AREA * page["height"] or head["conf"] < MIN_NAME_CONFIDENCE
                    or not NAME.fullmatch(name) or STRUCTURE.search(name) or ORGANISATION.search(name)
                    or LEGAL_FORM.search(name)):
                continue
            joined = " ".join(item["text"] for item in block[:5])
            below = " ".join(item["text"] for item in rest)
            if (not ADDRESS.search(below) or not re.search(r"\d", below) or MONEY.search(joined)
                    or CONTACT.search(joined) or LEGAL_FORM.search(joined) or NOT_A_RECIPIENT.search(joined)):
                continue
            # Ne jamais prendre l'en-tête de l'émetteur pour le destinataire : il faut savoir qui émet (fournisseur
            # connu, ou autre bloc portant une raison sociale et ses coordonnées), sauf si la civilité désigne
            # une personne.
            other_issuer = any(
                any(LEGAL_FORM.search(i["text"]) or ORGANISATION.match(i["text"]) for i in other)
                and any(CONTACT.search(i["text"]) for i in other)
                for other in grouped if other is not block)
            if not (supplier or other_issuer or CIVILITY.match(text)):
                continue
            if (supplier and _same_name(name, supplier)) or any(matches_domain(name, d) for d in domains):
                continue
            found[_plain(name)] = {"value": name, "page": head["page"], "value_box": head["box"],
                                   "confidence": head["conf"], "raw": text}
    return next(iter(found.values())) if len(found) == 1 else None


def _words(name: str) -> list[str]:
    bare = LEGAL_FORM.sub(" ", name)
    return [w for w in re.split(r"[\s\-'’.&/]+", _plain(bare)) if w and w not in SMALL_WORDS]


def matches_domain(name: str, domain: str) -> bool:
    """Le domaine est fait des initiales de la raison sociale, ou contient l'un de ses mots distinctifs."""
    label = re.sub(r"[^a-z0-9]", "", _plain(domain))
    words = _words(name)
    initials = "".join(w[0] for w in words)
    if len(initials) >= 3 and (label == initials or (len(initials) >= 4 and label.startswith(initials))):
        return True
    return any(len(w) >= 5 and w in label for w in words if not ORGANISATION.match(w))


def _candidates(page: dict) -> list[dict]:
    found = []
    for block in blocks(segments(page)):
        for index, item in enumerate(block):
            text = item["text"]
            legal = LEGAL_FORM.search(text)
            if legal:
                name, parts = text[:legal.end()].strip(), [item]
                # raison sociale sur deux lignes : la précédente commence l'organisation
                if index and ORGANISATION.match(block[index - 1]["text"]) and not ORGANISATION.match(name):
                    name, parts = f'{block[index - 1]["text"]} {name}', [block[index - 1], item]
            elif ORGANISATION.match(text):
                name, parts = text, [item]
            else:
                continue
            if (len(name) > 100 or not name[:1].isupper() or re.search(r"[@:]|\d{3,}|www\.", name)
                    or len(_words(name)) < 2 or STRUCTURE.search(name)):
                continue
            if RECIPIENT.search(" ".join(other["text"] for other in block[:index + 1])):
                continue                                   # bloc du destinataire
            around = " ".join(other["text"] for other in block[max(0, index - 1):index + 2])
            found.append({"value": name, "page": item["page"], "value_box": parts[0]["box"],
                          "confidence": min(p["conf"] for p in parts), "raw": name,
                          "legal_context": bool(ISSUER_MENTION.search(around))})
    return found


def supplier(pages: list[dict], customer_name: str | None) -> dict | None:
    candidates, headers, footers = [], [], []
    for page in pages:
        candidates += _candidates(page)
        for item in segments(page):
            if item["box"][1] < 0.30 * page["height"]:
                headers.append(set(_words(item["text"])))
            elif item["box"][1] > 0.85 * page["height"]:
                footers.append(set(_words(item["text"])))
    domains = _domains(pages)
    accepted = {}
    for candidate in candidates:
        name = candidate["value"]
        if (candidate["confidence"] < MIN_NAME_CONFIDENCE or (customer_name and _same_name(name, customer_name))
                or looks_like_recipient(pages, name)):
            continue
        core = set(_words(name))
        framed = any(core <= words for words in headers) and any(core <= words for words in footers)
        if not (any(matches_domain(name, d) for d in domains) or candidate["legal_context"] or framed):
            continue
        accepted.setdefault(" ".join(_words(name)), candidate)
    if len(accepted) == 2:   # la même raison sociale, écrite avec et sans son premier mot
        short, long = sorted(accepted, key=len)
        if long.endswith(short):
            accepted = {long: accepted[long]}
    return next(iter(accepted.values())) if len(accepted) == 1 else None


def website_hint(pages: list[dict]) -> str | None:
    """Site le plus lu sur la page, pour aider la personne : jamais enregistré comme fournisseur."""
    found = Counter(d.lower() for page in pages for item in segments(page) for d in DOMAIN.findall(item["text"])
                    if d.lower() not in PUBLIC_DOMAINS).most_common(2)
    if not found or (len(found) == 2 and found[0][1] == found[1][1]):
        return None
    return found[0][0]
