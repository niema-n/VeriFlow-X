"""P4.5 : analyse et redressement de captures (webcam, image, MP4) en réutilisant le pipeline OpenCV existant
(scripts/v3_cv/baseline.py : détection et redressement ; scripts/v3_cv/live_capture.py : qualité, résolution, déduplication).

Le modèle neuronal n'intervient pas (NO-GO scientifique P2.17). Aucun résultat n'est une décision : toute capture reste « à revoir »
(review_required = vrai) et aucune approbation financière n'est jamais produite (financial_approval = faux)."""
import base64
import math
from io import BytesIO
from types import SimpleNamespace

MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
MAX_VIDEO_BYTES = 50 * 1024 * 1024
RECTIFIED_PNG_MAX = 8 * 1024 * 1024
MAX_VIDEO_SECONDS = 60
MAX_CANDIDATES = 8
SAMPLE_INTERVAL_SECONDS = 1.0
A4_WIDTH_INCHES = 8.27


class CaptureUnavailable(RuntimeError):
    """Le pipeline OpenCV (cv2, numpy ou scripts.v3_cv) n'est pas disponible dans cet environnement."""


class CaptureError(ValueError):
    """Entrée refusée (image illisible, coins invalides, vidéo trop longue...)."""


def _pipeline():
    try:
        import cv2
        import numpy as np
        from scripts.v3_cv import baseline, live_capture
    except ImportError as exc:  # pragma: no cover - dépend de l'image
        raise CaptureUnavailable("pipeline OpenCV indisponible") from exc
    return cv2, np, baseline, live_capture


def decode_image(data: bytes):
    cv2, np, _, _ = _pipeline()
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise CaptureError("Image vide ou supérieure à 12 Mo.")
    from PIL import Image

    try:
        with Image.open(BytesIO(data)) as probe:
            if probe.format not in ("JPEG", "PNG"):
                raise CaptureError("Format d'image non pris en charge (JPEG ou PNG).")
            if probe.width * probe.height > MAX_IMAGE_PIXELS:
                raise CaptureError("Image trop grande (plus de 40 mégapixels).")
    except CaptureError:
        raise
    except Exception as exc:
        raise CaptureError("Image illisible.") from exc
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise CaptureError("Image illisible.")
    return image


def _round_corners(corners):
    return [[round(float(x), 1), round(float(y), 1)] for x, y in corners]


def _dpi_of(corners, np, baseline):
    c = baseline.order_corners(corners)
    width = max(np.linalg.norm(c[1] - c[0]), np.linalg.norm(c[2] - c[3]))
    height = max(np.linalg.norm(c[3] - c[0]), np.linalg.norm(c[2] - c[1]))
    return round(float(min(width, height)) / A4_WIDTH_INCHES, 1)


def _decision(live, *, detected, sharpness, brightness, dpi, selector):
    """Même ordre que live_capture.process_frame : ce que ferait la capture AUTOMATIQUE (la capture manuelle contourne ces refus)."""
    if not detected:
        return "quality" if brightness < selector.min_brightness else "no_document"
    if dpi is not None and dpi < live.MIN_AUTOMATIC_DPI:
        return "resolution"
    if sharpness < selector.min_sharpness or not selector.min_brightness <= brightness <= selector.max_brightness:
        return "quality"
    return "accepted"


SHADOW_RATIO = 0.68        # éclairement le plus sombre du papier / le plus clair
MIN_DOCUMENT_AREA = 0.20   # part de l'image occupée par le document
BORDER_MARGIN = 0.012      # un coin à moins de 1,2 % du bord : document probablement coupé
MAX_TILT_DEGREES = 15.0


def _illumination_ratio(image, corners, cv2, np, baseline):
    """Homogénéité de l'éclairage SUR le document : le texte est effacé (dilatation), seul le fond du papier reste."""
    flat = baseline.rectify(image, np.asarray(corners, dtype=np.float32))
    gray = cv2.resize(cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY), (160, 220), interpolation=cv2.INTER_AREA)
    paper = cv2.medianBlur(cv2.dilate(gray, np.ones((9, 9), np.uint8)), 9)[8:-8, 8:-8]
    low, high = np.percentile(paper, [3, 97])
    return float(low / high) if high > 0 else 0.0


def _framing(corners, width, height, area_ratio, np, baseline):
    """Cadrage : document coupé par le bord, trop petit dans l'image, ou fortement tourné."""
    c = baseline.order_corners(corners)
    margin_x, margin_y = BORDER_MARGIN * width, BORDER_MARGIN * height
    problems = []
    if ((c[:, 0] <= margin_x) | (c[:, 0] >= width - margin_x) | (c[:, 1] <= margin_y) | (c[:, 1] >= height - margin_y)).any():
        problems.append("document_cut")
    if area_ratio < MIN_DOCUMENT_AREA:
        problems.append("too_far")
    top = c[1] - c[0]
    tilt = abs(math.degrees(math.atan2(float(top[1]), float(top[0]))))
    if min(tilt, 180 - tilt) > MAX_TILT_DEGREES:
        problems.append("tilted")
    return problems


def _quad(contour, cv2, np):
    """Quatre coins à partir d'un contour : on simplifie progressivement son enveloppe convexe."""
    hull = cv2.convexHull(contour)
    perimeter = cv2.arcLength(hull, True)
    for epsilon in (0.015, 0.025, 0.04, 0.06, 0.08):
        polygon = cv2.approxPolyDP(hull, epsilon * perimeter, True)
        if len(polygon) == 4:
            return polygon[:, 0].astype(np.float32)
    return None


def _edge_contrast(gray, corners, cv2, np):
    """Écart de luminosité de part et d'autre de chaque côté. Un tableau INTERNE a du papier des deux côtés."""
    centre = corners.mean(axis=0)
    height, width = gray.shape
    scores = []
    for index in range(4):
        start, end = corners[index], corners[(index + 1) % 4]
        inner, outer = [], []
        for t in np.linspace(0.1, 0.9, 17):
            point = start + (end - start) * t
            inward = centre - point
            inward = inward / (np.linalg.norm(inward) or 1.0)
            for values, offset in ((inner, 9.0), (outer, -9.0)):
                x, y = point + inward * offset
                if 0 <= x < width and 0 <= y < height:
                    values.append(float(gray[int(y), int(x)]))
        if len(outer) >= 6 and inner:   # côté au bord de l'image : non mesurable
            scores.append(float(np.median(inner) - np.median(outer)))
    return scores


def find_document(image):
    """Contour extérieur d'une feuille claire. Renvoie (coins, part de l'image) ou None : mieux vaut s'abstenir
    qu'encadrer un tableau. Deux sources de candidats : la zone claire (papier) et les arêtes."""
    cv2, np, baseline, _ = _pipeline()
    height, width = image.shape[:2]
    scale = min(1.0, 720 / max(height, width))
    small = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else image
    gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    saturation = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)[:, :, 1]
    total = gray.shape[0] * gray.shape[1]
    masks = []
    level, bright = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    for threshold in (level, level + (255 - level) * 0.35):   # fond clair : seuil plus exigeant
        mask = ((gray > threshold) & (saturation < 90)).astype(np.uint8) * 255
        masks.append(cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8)))
    for low, high in ((40, 120), (15, 60)):                   # arêtes fortes puis faibles
        edges = cv2.Canny(gray, low, high)
        masks.append(cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8)))
    candidates = []
    for mask in masks:
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:6]:
            if cv2.contourArea(contour) < 0.08 * total:
                continue
            quad = _quad(contour, cv2, np)
            if quad is None:
                continue
            area = cv2.contourArea(quad)
            if not 0.08 * total <= area <= 0.97 * total or cv2.contourArea(cv2.convexHull(contour)) < 0.85 * area:
                continue
            ordered = baseline.order_corners(quad)
            contrast = _edge_contrast(gray, ordered, cv2, np)
            inside = np.zeros_like(gray)
            cv2.fillConvexPoly(inside, ordered.astype(np.int32), 1)
            brightness = float(np.median(gray[inside == 1]))
            # feuille : intérieur plus clair que l'extérieur sur (presque) tous les côtés visibles
            visible = sum(value > 12 for value in contrast)
            if brightness < 90 or (contrast and visible < max(1, len(contrast) - 1)):
                continue
            candidates.append((area, ordered))
    if not candidates:
        return None
    area, corners = max(candidates, key=lambda item: item[0])   # le plus grand : le bord extérieur
    return corners / scale, float(area / total)


def analyze_image(image):
    cv2, np, baseline, live = _pipeline()
    selector = live.Selector()
    sharpness, brightness = live.quality(image, cv2)
    found = find_document(image)
    detection = None if found is None else SimpleNamespace(corners=found[0], area_ratio=found[1])
    corners = _round_corners(detection.corners) if detection is not None else None
    dpi = _dpi_of(detection.corners, np, baseline) if detection is not None else None
    warnings = []
    if detection is None:
        warnings.append("no_document_detected")
    if sharpness < selector.min_sharpness:
        warnings.append("low_sharpness")
    if brightness < selector.min_brightness:
        warnings.append("too_dark")
    if brightness > selector.max_brightness:
        warnings.append("too_bright")
    if dpi is not None and dpi < live.MIN_AUTOMATIC_DPI:
        warnings.append("below_automatic_minimum")
    elif dpi is not None and dpi < live.UPSCALE_BELOW_DPI:
        warnings.append("low_resolution")
    illumination = None
    if detection is not None:
        illumination = _illumination_ratio(image, detection.corners, cv2, np, baseline)
        if illumination < SHADOW_RATIO:
            warnings.append("shadows")
        warnings += _framing(detection.corners, image.shape[1], image.shape[0], detection.area_ratio, np, baseline)
    decision = _decision(live, detected=detection is not None, sharpness=sharpness, brightness=brightness, dpi=dpi, selector=selector)
    if decision == "accepted" and {"shadows", "document_cut"} & set(warnings):
        decision = "quality"   # la capture manuelle reste possible
    return {"width": int(image.shape[1]), "height": int(image.shape[0]), "corners": corners,
            "area_ratio": round(float(detection.area_ratio), 4) if detection is not None else None,
            "sharpness": round(sharpness, 1), "brightness": round(brightness, 1), "estimated_dpi": dpi, "warnings": warnings,
            "illumination_ratio": None if illumination is None else round(illumination, 3),
            "automatic_capture": {"would_be_accepted": decision == "accepted", "reason": decision},
            "thresholds": {"min_sharpness": selector.min_sharpness, "min_brightness": selector.min_brightness, "max_brightness": selector.max_brightness,
                           "min_automatic_dpi": live.MIN_AUTOMATIC_DPI, "recommended_dpi": live.UPSCALE_BELOW_DPI},
            "review_required": True, "financial_approval": False}


def validate_corners(corners, width, height):
    cv2, np, baseline, _ = _pipeline()
    try:
        points = np.asarray(corners, dtype=np.float32).reshape(4, 2)
    except (TypeError, ValueError):
        raise CaptureError("Il faut exactement quatre coins [x, y].") from None
    if not np.isfinite(points).all():
        raise CaptureError("Coins non finis.")
    margin_x, margin_y = .01 * width, .01 * height
    if (points[:, 0] < -margin_x).any() or (points[:, 0] > width + margin_x).any() or (points[:, 1] < -margin_y).any() or (points[:, 1] > height + margin_y).any():
        raise CaptureError("Un coin est hors de l'image.")
    ordered = baseline.order_corners(points)
    hull = cv2.convexHull(ordered)
    if len(hull) != 4:
        raise CaptureError("Les quatre coins doivent former un quadrilatère convexe.")
    if cv2.contourArea(ordered) < .02 * width * height:
        raise CaptureError("Le quadrilatère est trop petit (moins de 2 % de l'image).")
    return ordered


def rectify_image(image, corners, *, upscale=True):
    cv2, np, baseline, live = _pipeline()
    ordered = validate_corners(corners, image.shape[1], image.shape[0])
    corrected = baseline.rectify(image, ordered)
    dpi = round(min(corrected.shape[:2]) / A4_WIDTH_INCHES, 1)
    factor = 1.0
    if upscale and live.MIN_AUTOMATIC_DPI <= dpi < live.UPSCALE_BELOW_DPI:
        factor = live.UPSCALE_FACTOR  # seule amélioration démontrée (P3) ; sous 90 DPI aucun agrandissement : il fabriquerait des valeurs fausses
        corrected = cv2.resize(corrected, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)
    if max(corrected.shape[:2]) > 8000:
        raise CaptureError("Résultat trop grand.")
    ok, png = cv2.imencode(".png", corrected)
    if ok and len(png) > RECTIFIED_PNG_MAX:   # photo 12 Mpx : le PNG dépasserait la limite d'import (10 Mo)
        ok, png = cv2.imencode(".jpg", corrected, [cv2.IMWRITE_JPEG_QUALITY, 95])
    if not ok:
        raise CaptureError("Encodage de l'image impossible.")
    info = {"width": int(corrected.shape[1]), "height": int(corrected.shape[0]), "estimated_dpi": dpi, "upscale_factor": factor,
            "low_resolution": dpi < live.UPSCALE_BELOW_DPI, "below_automatic_minimum": dpi < live.MIN_AUTOMATIC_DPI,
            "corners": _round_corners(ordered), "review_required": True, "financial_approval": False}
    return png.tobytes(), info


def analyze_video(path):
    cv2, np, baseline, live = _pipeline()
    capture = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    if not capture.isOpened():
        raise CaptureError("MP4 illisible.")
    try:
        fps = capture.get(cv2.CAP_PROP_FPS)
        if not fps or not math.isfinite(fps) or fps <= 0 or fps > 240:
            raise CaptureError("Cadence MP4 invalide.")
        total = capture.get(cv2.CAP_PROP_FRAME_COUNT)
        if total and total / fps > MAX_VIDEO_SECONDS:
            raise CaptureError(f"Vidéo trop longue (maximum {MAX_VIDEO_SECONDS} s).")
        selector = live.Selector(min_interval=SAMPLE_INTERVAL_SECONDS)
        candidates, rejections, index, next_sample = [], {}, 0, 0.0
        size = None
        while len(candidates) < MAX_CANDIDATES:
            ok, frame = capture.read()
            if not ok:
                break
            seconds = index / fps
            index += 1
            if seconds > MAX_VIDEO_SECONDS:
                break
            size = size or [int(frame.shape[1]), int(frame.shape[0])]
            if seconds < next_sample:
                continue
            next_sample = seconds + SAMPLE_INTERVAL_SECONDS
            selected, reason = live.process_frame(frame, seconds=seconds, selector=selector)
            if selected is None:
                rejections[reason] = rejections.get(reason, 0) + 1
                continue
            ok_jpeg, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
            if not ok_jpeg:
                continue
            candidates.append({"index": len(candidates), "seconds": round(seconds, 2), "corners": _round_corners(selected["corners"]),
                               "sharpness": round(selected["sharpness"], 1), "brightness": round(selected["brightness"], 1),
                               "estimated_dpi": selected["estimated_dpi"], "low_resolution": selected["low_resolution"],
                               "upscale_factor": selected.get("upscale_factor", 1.0), "width": size[0], "height": size[1],
                               "image_jpeg_base64": base64.b64encode(jpeg.tobytes()).decode("ascii")})
        return {"decoded_frames": index, "fps": round(float(fps), 2), "size": size, "candidates": candidates, "rejections": rejections,
                "review_required": True, "financial_approval": False}
    finally:
        capture.release()
