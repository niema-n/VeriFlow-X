"""P7.B1.2 — représentation documentaire commune à PyMuPDF, Tesseract et EasyOCR.

Une page = des lignes visuelles de mots positionnés (« tokens »), avec le score natif du moteur (None pour le texte
natif, 0 à 1 pour l'OCR), le moteur, sa version et les transformations géométriques appliquées avant la lecture.
Les coordonnées sont celles de l'image effectivement lue (après redressement et mise à l'échelle) ; la transformation
enregistrée permet de les interpréter. Aucune valeur n'est interprétée ici.
"""

import math
import re
import csv
import time
import io
import os
import subprocess
import tempfile
from pathlib import Path
from statistics import median

from PIL import Image

from backend.app.services import ocr_engine_service
from backend.app.services.line_item_extraction_service import Word, clean_word

COLUMN_GAP = 0.8          # espace (en hauteurs de ligne) au-delà duquel deux mots sont dans des colonnes distinctes
TARGET_LONG_SIDE = 2400   # ≈ 200 ppp sur une page A4 : taille de lecture des images pour Tesseract
MAX_UPSCALE = 2.5
SPARSE_LONG_SIDE = 3200   # seconde lecture des images difficiles (photos, petits caractères, fonds chargés)
SPARSE_MAX_UPSCALE = 3.0
SPARSE_NATIVE_LIMIT = 4200  # une photo pleine résolution (12 Mpx) n'est pas réduite avant la seconde lecture
ARABIC_LANGUAGES = "ara+fra"
MAX_RULE_SHARE = 0.08   # part de la page au-delà de laquelle des « filets » sont en réalité du fond
MIN_LEGIBLE = 60       # caractères lus avec assurance sous lesquels la page est aussi tenue pour illisible
POOR_PAGE = 0.55        # confiance moyenne sous laquelle la page est relue avec un fond aplani
BORDER_NOISE = set("|[]{}()_—–-=~'`´‘’\".,;·•¦!")   # « : » est conservé : il suit les libellés


def token(text, box, conf=None):
    return {"text": text, "box": [round(float(v), 2) for v in box], "conf": None if conf is None else round(float(conf), 3)}


def height(item):
    return item["box"][3] - item["box"][1]


def group_lines(tokens):
    """Lignes visuelles : centres verticaux proches de l'ancre de la ligne (une dérive ne relie pas deux lignes)."""
    usable = [item for item in tokens if item["text"] and height(item) > 0]
    if not usable:
        return []
    typical = median(height(item) for item in usable)
    lines, anchor = [], None
    for item in sorted(usable, key=lambda t: ((t["box"][1] + t["box"][3]) / 2, t["box"][0])):
        middle = (item["box"][1] + item["box"][3]) / 2
        if lines and abs(middle - anchor) <= 0.55 * min(typical, max(height(item), 0.5 * typical)):
            lines[-1].append(item)
            continue
        lines.append([item])
        anchor = middle
    lines = _rejoin(lines, typical)
    for line in lines:
        line.sort(key=lambda t: t["box"][0])
    return lines


def _rejoin(lines, typical):
    """Recolle deux fragments d'une même ligne visuelle (un petit signe isolé peut l'avoir coupée en deux) : même
    hauteur médiane ET aucun chevauchement horizontal. Deux lignes superposées se chevauchent : elles restent séparées."""
    middle = lambda line: median((t["box"][1] + t["box"][3]) / 2 for t in line)
    overlaps = lambda a, b: any(x["box"][0] < y["box"][2] - 1 and y["box"][0] < x["box"][2] - 1 for x in a for y in b)
    merged = []
    for line in lines:
        target = next((other for other in reversed(merged[-3:])
                       if abs(middle(other) - middle(line)) <= 0.45 * typical and not overlaps(other, line)), None)
        if target is None:
            merged.append(list(line))
        else:
            target.extend(line)
    return merged


# « 23/09 /2025 » : l'OCR coupe parfois une date par une espace, qui la rendait invisible aux contrôles de dates.
SPLIT_DATE = re.compile(r"(?<![\d/-])(\d{1,2}) ?([/-]) ?(\d{1,2}) ?\2 ?(20\d{2})(?!\d)")


def line_text(line):
    """Texte d'une ligne ; deux espaces marquent un saut de colonne."""
    if not line:
        return ""
    unit = median(height(item) for item in line)
    parts = [line[0]["text"]]
    for previous, item in zip(line, line[1:]):
        parts.append("  " if item["box"][0] - previous["box"][2] > COLUMN_GAP * unit else " ")
        parts.append(item["text"])
    return SPLIT_DATE.sub(r"\1\2\3\2\4", "".join(parts))


def page_text(page):
    return "\n".join(line_text(line) for line in page["lines"])


def _page(number, width, height_, method, tokens, *, version=None, transform=None):
    scores = [item["conf"] for item in tokens if item["conf"] is not None]
    return {"number": number, "width": round(float(width), 2), "height": round(float(height_), 2), "method": method,
            "engine_version": version, "transform": transform or {},
            "mean_conf": round(sum(scores) / len(scores), 3) if scores else None, "lines": group_lines(tokens)}


def native_page(page, number):
    tokens = [token(clean_word(raw[4]), raw[:4]) for raw in page.get_text("words", sort=True) if clean_word(raw[4])]
    result = _page(number, page.rect.width, page.rect.height, "pymupdf", tokens)
    result["rotation_matrix"] = list(page.rotation_matrix)  # mots : repère non pivoté ; affichage : page pivotée
    return result


def to_source(page, box):
    """Boîte lue -> proportions [x0, y0, x1, y1] de la page telle qu'elle est affichée (rotation 0 de la visionneuse).

    Les opérations de préparation sont annulées dans l'ordre inverse : échelle, redressement, rotation."""
    if not box:
        return None
    corners = [(box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3])]
    if page["method"] == "pymupdf":
        a, b, c, d, e, f = page.get("rotation_matrix") or (1, 0, 0, 1, 0, 0)
        corners = [(a * x + c * y + e, b * x + d * y + f) for x, y in corners]
        width, height_ = page["width"], page["height"]
    else:
        transform = page.get("transform") or {}
        rotation = transform.get("rotation_deg", 0)
        width, height_ = page["width"], page["height"]
        if page["method"] == "tesseract":
            turned = page.get("turned_size") or (width, height_)
            scale_x, scale_y = width / turned[0], height_ / turned[1]
            corners = [(x / scale_x, y / scale_y) for x, y in corners]
            width, height_ = turned
            angle = math.radians(transform.get("deskew_deg", 0.0))
            if angle:  # inverse de cv2.getRotationMatrix2D(centre, angle)
                cx, cy, cos, sin = width / 2, height_ / 2, math.cos(angle), math.sin(angle)
                corners = [(cx + cos * (x - cx) - sin * (y - cy), cy + sin * (x - cx) + cos * (y - cy))
                           for x, y in corners]
        if rotation == 90:
            corners, width, height_ = [(y, width - x) for x, y in corners], height_, width
        elif rotation == 180:
            corners = [(width - x, height_ - y) for x, y in corners]
        elif rotation == 270:
            corners, width, height_ = [(height_ - y, x) for x, y in corners], height_, width
    xs, ys = [x / width for x, _ in corners], [y / height_ for _, y in corners]
    return [round(min(max(value, 0.0), 1.0), 5) for value in (min(xs), min(ys), max(xs), max(ys))]


def words_of(page):
    """Mots au format de l'extracteur de lignes A1."""
    return [Word(*item["box"], item["text"]) for line in page["lines"] for item in line]


# ------------------------------------------------------------------------------------------------- préparation image

def _flat(array):
    """Fond ramené au blanc : efface les variations lentes d'éclairage."""
    import cv2
    import numpy as np

    return cv2.divide(array, cv2.medianBlur(cv2.dilate(array, np.ones((15, 15), np.uint8)), 31), scale=255)


def _rules(array):
    """Filets de tableau : longs traits horizontaux ou verticaux de l'image seuillée."""
    import cv2
    import numpy as np

    ink = cv2.threshold(array, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    horizontal = cv2.morphologyEx(ink, cv2.MORPH_OPEN,
                                  cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, array.shape[1] // 20), 1)))
    vertical = cv2.morphologyEx(ink, cv2.MORPH_OPEN,
                                cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(40, array.shape[0] // 40))))
    return cv2.dilate(horizontal | vertical, np.ones((3, 3), np.uint8))


def prepare_image(image: Image.Image, *, rotation=0, remove_rules=True, sparse=False, flatten=False, local=False):
    """Niveaux de gris, rotation d'orientation, redressement, échelle de lecture et retrait des filets de tableau."""
    import cv2
    import numpy as np

    from backend.app.services.image_preprocessing_service import deskew, estimate_skew

    gray = image.convert("L")
    if rotation:
        gray = gray.rotate(-rotation, expand=True, fillcolor=255)
    transform = {"rotation_deg": rotation, "deskew_deg": 0.0, "scale": 1.0, "rules_removed": False}
    angle, confidence = estimate_skew(np.array(gray))
    if abs(angle) > 15:   # hors plage : le fond ombré a été pris pour de l'encre ; nouvelle mesure sur fond aplani
        angle, confidence = estimate_skew(_flat(np.array(gray)))
    if 0.4 <= abs(angle) <= 15 and confidence >= 1.02:
        gray = deskew(gray, angle).convert("L")
        transform["deskew_deg"] = round(float(angle), 2)
    long_side = max(gray.size)
    scale = (min(SPARSE_MAX_UPSCALE, max(SPARSE_LONG_SIDE, min(long_side, SPARSE_NATIVE_LIMIT)) / long_side) if sparse
             else min(MAX_UPSCALE, TARGET_LONG_SIDE / long_side))
    if not 0.95 <= scale <= 1.05:
        gray = gray.resize((max(1, round(gray.width * scale)), max(1, round(gray.height * scale))),
                           Image.Resampling.LANCZOS)
        transform["scale"] = round(scale, 3)
    array = np.array(gray)
    if local:    # reflet : le texte pâli reste plus sombre que son voisinage immédiat ; seuil calculé zone par zone
        array = cv2.adaptiveThreshold(cv2.medianBlur(array, 3), 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 41, 12)
        transform["local_threshold"] = True
        return Image.fromarray(array), transform
    if flatten:  # photo à éclairage inégal : fond ramené au blanc et bruit réduit
        if flatten == "denoise":   # bruit fort : réduit AVANT l'aplanissement (la division l'amplifie), fond lissé
            array = cv2.medianBlur(array, 3)
            paper = cv2.medianBlur(cv2.dilate(cv2.medianBlur(array, 5), np.ones((15, 15), np.uint8)), 31)
            array = cv2.divide(array, cv2.GaussianBlur(paper, (0, 0), 9), scale=255)
        else:                      # bruit léger : le texte fin est mieux préservé
            array = cv2.medianBlur(_flat(array), 3)
        gray = Image.fromarray(array)
        transform["illumination_corrected"] = True
    if sparse:  # ni inversion d'aplats (un fond à motifs y détruit la page) ni retrait de filets (texte pâle effacé)
        blurred = cv2.GaussianBlur(array, (0, 0), 1.5)
        transform["sharpened"] = True
        return Image.fromarray(cv2.addWeighted(array, 1.5, blurred, -0.5, 0)), transform
    # Texte clair sur aplat foncé (bandeaux, en-têtes de tableau colorés) : l'aplat est inversé localement.
    solid = cv2.morphologyEx((array < 128).astype(np.uint8), cv2.MORPH_OPEN,
                             cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15)))
    count, _, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    for x, y, width, tall, area in stats[1:count]:
        if width >= 60 and tall >= 20 and area >= 0.5 * width * tall:
            array[y:y + tall, x:x + width] = 255 - array[y:y + tall, x:x + width]
            transform["inverted_areas"] = transform.get("inverted_areas", 0) + 1
    gray = Image.fromarray(array)
    if remove_rules:
        rules = _rules(array)
        if np.count_nonzero(rules) > MAX_RULE_SHARE * array.size:
            # Ce ne sont pas des filets (fond sombre d'une photo pris pour de l'encre) : les effacer emporterait le texte.
            rules[:] = 0
        if rules.any():
            array[rules > 0] = 255
            gray = Image.fromarray(array)
            transform["rules_removed"] = True
    return gray, transform


# ------------------------------------------------------------------------------------------------- moteurs

def _run_tesseract(image, arguments):
    command = ocr_engine_service.tesseract_command()
    if command is None:
        raise ocr_engine_service.TesseractUnavailable("tesseract introuvable")
    handle, name = tempfile.mkstemp(suffix=".png")
    os.close(handle)
    try:
        image.save(name)
        done = subprocess.run([command, name, "stdout", *arguments], capture_output=True, text=True,
                              timeout=ocr_engine_service.TIMEOUT_SECONDS, encoding="utf-8", errors="replace",
                              # un fil OpenMP par processus : sinon Tesseract se dispute les cœurs et ralentit
                              env={**os.environ, "OMP_THREAD_LIMIT": os.environ.get("OMP_THREAD_LIMIT", "1")})
        if done.returncode:
            raise ocr_engine_service.TesseractUnavailable(f"code {done.returncode}: {done.stderr.strip()[:120]}")
        return done.stdout
    finally:
        Path(name).unlink(missing_ok=True)


def detect_orientation(image) -> int:
    """Rotation horaire à appliquer (0, 90, 180, 270) d'après l'analyse d'orientation de Tesseract ; 0 si incertain."""
    try:
        output = _run_tesseract(image.convert("L"), ["--psm", "0"])
        values = dict(line.split(":", 1) for line in output.splitlines() if ":" in line)
        angle, confidence = int(values["Rotate"].strip()), float(values["Orientation confidence"].strip())
    except (ocr_engine_service.TesseractUnavailable, OSError, ValueError, KeyError, subprocess.SubprocessError):
        return 0
    return angle if angle in (90, 180, 270) and confidence >= 1.0 else 0


def detect_script(image) -> str | None:
    """Écriture dominante d'après l'analyse de page de Tesseract ; None si incertain ou indisponible."""
    try:
        output = _run_tesseract(image.convert("L"), ["--psm", "0"])
        values = dict(line.split(":", 1) for line in output.splitlines() if ":" in line)
        script, confidence = values["Script"].strip(), float(values["Script confidence"].strip())
    except (ocr_engine_service.TesseractUnavailable, OSError, ValueError, KeyError, subprocess.SubprocessError):
        return None
    return script if confidence >= 1.0 else None


def parse_tsv(output):
    tokens = []
    for row in csv.DictReader(io.StringIO(output), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = clean_word(row.get("text") or "")
        if row.get("level") != "5" or not text or all(char in BORDER_NOISE for char in text):
            continue
        confidence = float(row["conf"])
        if confidence < 0:
            continue
        left, top = float(row["left"]), float(row["top"])
        tokens.append(token(text, (left, top, left + float(row["width"]), top + float(row["height"])),
                            confidence / 100))
    return tokens


HIGHLIGHT_SATURATION = 90   # aplat coloré (case du montant à payer, bandeau) : lu seul, à sa position
MAX_HIGHLIGHTS = 6


def highlighted_regions(image):
    """Rectangles pleins et colorés de la taille d'une case : (x, y, largeur, hauteur) dans l'image d'origine."""
    import cv2
    import numpy as np

    pixels = np.array(image.convert("RGB"))
    height, width = pixels.shape[:2]
    saturation = cv2.cvtColor(pixels, cv2.COLOR_RGB2HSV)[:, :, 1]
    mask = cv2.morphologyEx((saturation > HIGHLIGHT_SATURATION).astype(np.uint8) * 255, cv2.MORPH_OPEN,
                            cv2.getStructuringElement(cv2.MORPH_RECT, (max(9, width // 60), max(5, height // 200))))
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    found = [(int(x), int(y), int(w), int(h)) for x, y, w, h, area in stats[1:count]
             if width * 0.06 <= w <= width * 0.6 and height * 0.012 <= h <= height * 0.08 and area >= 0.6 * w * h]
    return found[:MAX_HIGHLIGHTS]


def _read_highlight(pixels, region, languages):
    """Une seule ligne de texte, agrandie, sur le canal le plus clair (le fond coloré disparaît)."""
    import cv2
    import numpy as np

    x, y, w, h = region
    margin = max(2, h // 16)
    cell = pixels[y + margin:y + h - margin, x + margin:x + w - margin].max(axis=2)
    factor = 4.0
    big = cv2.resize(cell, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)
    big = cv2.copyMakeBorder(big, 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=int(np.percentile(cell, 90)))
    big = cv2.normalize(big, None, 0, 255, cv2.NORM_MINMAX)
    words = parse_tsv(_run_tesseract(Image.fromarray(big), ["-l", languages, "--psm", "7", "tsv"]))
    offset_x, offset_y = x + margin, y + margin
    return [token(item["text"], (offset_x + (item["box"][0] - 30) / factor, offset_y + (item["box"][1] - 30) / factor,
                                 offset_x + (item["box"][2] - 30) / factor, offset_y + (item["box"][3] - 30) / factor),
                  item["conf"]) for item in words]


def merge_highlights(image, tokens, transform, languages):
    """Remplace, dans chaque aplat, ce que la lecture de page a lu par la lecture de la case seule quand celle-ci
    est sûre et contient un chiffre. Sans rotation ni redressement : les positions doivent rester exactes."""
    import numpy as np

    if transform.get("rotation_deg") or transform.get("deskew_deg") or image.mode == "L":
        return tokens
    regions = highlighted_regions(image)
    if not regions:
        return tokens
    pixels, scale = np.array(image.convert("RGB")), transform.get("scale", 1.0)
    for region in regions:
        read = _read_highlight(pixels, region, languages)
        if not read or min(item["conf"] for item in read) < 0.6 or not any(c.isdigit() for t in read for c in t["text"]):
            continue
        x, y, w, h = (value * scale for value in region)
        inside = lambda box: x <= (box[0] + box[2]) / 2 <= x + w and y <= (box[1] + box[3]) / 2 <= y + h
        tokens = [item for item in tokens if not inside(item["box"])]
        tokens += [token(item["text"], [v * scale for v in item["box"]], item["conf"]) for item in read]
        transform["highlights_reread"] = transform.get("highlights_reread", 0) + 1
    return tokens


def _mean_confidence(tokens):
    scores = [item["conf"] for item in tokens if item["conf"] is not None]
    return sum(scores) / len(scores) if scores else 0.0


def _legible(tokens):
    """Quantité de texte lu avec assurance : sert à départager deux préparations d'une même page."""
    return sum(len(item["text"]) for item in tokens if (item["conf"] or 0) >= 0.6)


def tesseract_page(image, number, *, rotation=0, psm="4", remove_rules=True, sparse=False, languages=None,
                   local=False):
    started = time.monotonic()
    psm = "11" if sparse else psm
    prepared, transform = prepare_image(image, rotation=rotation, remove_rules=remove_rules, sparse=sparse, local=local)
    prepared_at = time.monotonic()
    languages = languages or os.environ.get("TESSERACT_LANGS", ocr_engine_service.DEFAULT_LANGS)
    if not all(part.isalpha() for part in languages.split("+")) or psm not in {"3", "4", "6", "11"}:
        raise ValueError("TESSERACT_LANGS ou mode de page invalide")
    output = _run_tesseract(prepared, ["-l", languages, "--psm", psm, "tsv"])
    transform["psm"] = psm
    transform["languages"] = languages
    transform["input_size"] = [prepared.width, prepared.height]   # taille réellement donnée au moteur
    transform["source_size"] = [image.width, image.height]
    found = parse_tsv(output)
    for preparation in ("fine", "denoise"):   # page illisible : autres préparations, gardées seulement si meilleures
        # illisible : mal lue, ou presque vide (un seul mot « sûr » ne fait pas une page lue)
        if local or (_mean_confidence(found) >= POOR_PAGE and _legible(found) >= MIN_LEGIBLE):
            break
        corrected, corrected_transform = prepare_image(image, rotation=rotation, remove_rules=remove_rules,
                                                       sparse=sparse, flatten=preparation)
        again = parse_tsv(_run_tesseract(corrected, ["-l", languages, "--psm", psm, "tsv"]))
        if _legible(again) > _legible(found):
            prepared, found = corrected, again
            corrected_transform.update({k: transform[k] for k in ("psm", "languages", "source_size")},
                                       input_size=[corrected.width, corrected.height])
            transform = corrected_transform
    tokens = merge_highlights(image, found, transform, languages)
    result = _page(number, *prepared.size, "tesseract", tokens,
                   version=ocr_engine_service.tesseract_version(), transform=transform)
    result["turned_size"] = [image.height, image.width] if rotation in (90, 270) else [image.width, image.height]
    result["timings"] = {"preprocessing_ms": round((prepared_at - started) * 1000),
                         "ocr_ms": round((time.monotonic() - prepared_at) * 1000)}
    return result


def easyocr_page(image, number, *, rotation=0, max_edge=1800):
    from backend.app.services import ocr_service

    started = time.monotonic()
    rotated = image.rotate(-rotation, expand=True, fillcolor=(255, 255, 255)) if rotation else image
    _, rows = ocr_service.recognize_spatial_image(rotated, max_edge=max_edge)
    tokens = [token(block["text"], block["layout_box"], block["confidence"]) for row in rows for block in row]
    result = _page(number, *rotated.size, "easyocr", tokens, version="easyocr==1.7.2",
                   transform={"rotation_deg": rotation, "max_edge": max_edge, "languages": "fr+en",
                              "source_size": [image.width, image.height],
                              "input_size": [round(rotated.width * min(1.0, max_edge / max(rotated.size))),
                                             round(rotated.height * min(1.0, max_edge / max(rotated.size)))]})
    result["timings"] = {"ocr_ms": round((time.monotonic() - started) * 1000)}
    return result
