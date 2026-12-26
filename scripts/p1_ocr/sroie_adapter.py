"""Adaptateur SROIE -> manifeste du benchmark P1.8 (texte de référence et champs company/date/total).

Le lecteur parquet (pyarrow) n'est importé qu'à l'appel de `read_parquet` : sans autorisation de télécharger le corpus ni
pyarrow, seul `rows_to_documents` (pur Python) est testé, sur des lignes synthétiques au schéma publié :
{"image": <octets>, "ocr": [{"box": [[x,y]x4], "label": company|date|address|total|other, "text": str}]}."""

import re
from datetime import date


def reading_order(entries):
    """Ordre de lecture : lignes regroupées par ordonnée du centre (tolérance 0,6 hauteur), puis abscisse."""
    boxes = []
    for e in entries:
        ys = [p[1] for p in e["box"]]
        xs = [p[0] for p in e["box"]]
        boxes.append((min(ys), max(ys), min(xs), e))
    boxes.sort(key=lambda b: (b[0] + b[1]) / 2)
    rows, current, anchor = [], [], None
    for top, bottom, left, e in boxes:
        centre, height = (top + bottom) / 2, max(bottom - top, 1)
        if anchor is not None and abs(centre - anchor[0]) <= 0.6 * min(height, anchor[1]):
            current.append((left, e))
        else:
            if current:
                rows.append(current)
            current, anchor = [(left, e)], (centre, height)
    if current:
        rows.append(current)
    return [[e for _, e in sorted(r, key=lambda t: t[0])] for r in rows]


def reference_text(entries):
    return "\n".join(" ".join(e["text"] for e in row) for row in reading_order(entries))


MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_date(text):
    """ISO si le format est sans ambiguïté (jour > 12, mois en lettres ou année en premier), sinon None (jamais deviné)."""
    t = text.strip()
    m = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", t)
    if m:
        y, mo, d = map(int, m.groups())
        return date(y, mo, d).isoformat() if 1 <= mo <= 12 and 1 <= d <= 31 else None
    m = re.search(r"(\d{1,2})[-/. ]([A-Za-z]{3})[a-z]*[-/. ,]+(\d{2,4})", t)
    if m and m.group(2).lower() in MONTHS:
        d, y = int(m.group(1)), int(m.group(3))
        y += 2000 if y < 100 else 0
        return date(y, MONTHS[m.group(2).lower()], d).isoformat()
    m = re.search(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", t)
    if m:
        a, b, y = map(int, m.groups())
        y += 2000 if y < 100 else 0
        if a > 12 >= b:
            return date(y, b, a).isoformat()
        if b > 12 >= a:
            return date(y, a, b).isoformat()
    return None


def parse_total(text):
    m = re.findall(r"\d+[.,]\d{2}", text.replace(" ", ""))
    return m[-1].replace(",", ".") if m else None


def rows_to_documents(rows):
    docs = []
    for i, row in enumerate(rows):
        entries = row["ocr"]
        by_label = {}
        for e in entries:
            by_label.setdefault(e["label"], []).append(e["text"])
        iso = parse_date(" ".join(by_label.get("date", [])))
        total = parse_total(" ".join(by_label.get("total", [])))
        scored = []
        expected = {"vendor_name": " ".join(by_label.get("company", [])) or None}
        if iso:
            expected["invoice_date"] = iso
        if total:
            expected["total"] = total
        scored = [k for k, v in expected.items() if v]
        docs.append({"index": i, "reference_text": reference_text(entries), "expected": {**expected, "scored": scored}})
    return docs


def read_parquet(path):  # pragma: no cover - needs pyarrow and the downloaded corpus
    import pyarrow.parquet as pq

    return pq.read_table(path).to_pylist()
