"""Local product capture and publication to the existing VeriFlow X folder watcher."""

import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import shutil
import time
from urllib.parse import urlsplit
from uuid import uuid4

from scripts.v3_cv.p212_capture import cv, dhash


# P3, mesuré (data/p3_capture_resolution/, 8 factures synthétiques × 4 résolutions caméra, Tesseract et EasyOCR sur CPU) :
#  - < 90 DPI (≤ 720p) : rien de lisible ; avec agrandissement Tesseract produit des valeurs FAUSSES (7 à 29 % des champs) -> refus ;
#  - 90-120 DPI (≈ 1080p) : agrandissement x1,5 = +16 pts de champs justes (Tesseract) et +43 pts (EasyOCR), 0 faux ; x2 et x3 ne font pas mieux ;
#  - >= 120 DPI (1440p) : aucun gain, aucun agrandissement.
MIN_AUTOMATIC_DPI = 90.0
UPSCALE_BELOW_DPI = 120.0
UPSCALE_FACTOR = 1.5


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def quality(image, cv2):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var()), float(gray.mean())


class Selector:
    def __init__(self, *, min_sharpness=50, min_brightness=20, max_brightness=245,
                 min_hamming=8, min_interval=1.0):
        self.min_sharpness = min_sharpness
        self.min_brightness = min_brightness
        self.max_brightness = max_brightness
        self.min_hamming = min_hamming
        self.min_interval = min_interval
        self.accepted = []

    def accept(self, *, seconds, sharpness, brightness, perceptual_hash, manual=False):
        if not manual and (sharpness < self.min_sharpness or
                           not self.min_brightness <= brightness <= self.max_brightness):
            return False, "quality"
        if any(abs(seconds - old["seconds"]) < self.min_interval or
               (perceptual_hash ^ old["hash"]).bit_count() < self.min_hamming
               for old in self.accepted):
            return False, "duplicate"
        self.accepted.append({"seconds": seconds, "hash": perceptual_hash})
        return True, "accepted"


def negotiation_report(requested, actual_width, actual_height, is_webcam):
    """Compare la résolution demandée à celle réellement reçue : un pilote peut refuser silencieusement et livrer du 640×480."""
    actual = (int(actual_width), int(actual_height))
    return {"requested": list(requested) if requested else None, "actual": list(actual), "source": "webcam" if is_webcam else "file",
            "matched": requested is None or actual == tuple(requested),
            "warning": None if requested is None or actual == tuple(requested) else
            f"Résolution demandée {requested[0]}x{requested[1]} non accordée : {actual[0]}x{actual[1]} reçue."}


def process_frame(image, *, seconds, selector, manual=False, min_dpi=MIN_AUTOMATIC_DPI):
    cv2, _ = cv()
    from scripts.v3_cv.baseline import detect, rectify

    sharpness, brightness = quality(image, cv2)
    detected = detect(image)
    if detected is None and not manual:
        # Scène trop sombre : le détecteur ne voit rien, mais le bon message pour l'opérateur est « qualité » (éclairer), pas « pas de document ».
        return None, "quality" if brightness < selector.min_brightness else "no_document"
    # A human override keeps the original pixels; an unreliable quadrilateral
    # must not silently crop the only usable fallback capture.
    corrected = rectify(image, detected.corners) if detected is not None and not manual else image
    # Résolution effective supposée A4 portrait (8,27 pouces de large) : sous 120 DPI l'OCR perd les libellés (mesuré P2 e2e :
    # capture 799 px de large -> aucun champ ; ×3 -> numéro et date). Simple indicateur pour l'opérateur, aucune décision automatique.
    estimated_dpi = round(min(corrected.shape[:2]) / 8.27, 1)
    if min_dpi and not manual and estimated_dpi < min_dpi:
        return None, "resolution"  # la capture manuelle (touche s) reste possible : décision de l'opérateur
    # Après le contrôle de résolution : une image refusée pour sa résolution ne doit pas « consommer » la déduplication.
    accepted, reason = selector.accept(seconds=seconds, sharpness=sharpness, brightness=brightness,
                                       perceptual_hash=dhash(image, cv2), manual=manual)
    if not accepted:
        return None, reason
    upscale = 1.0
    if not manual and detected is not None and min_dpi is not None and estimated_dpi < UPSCALE_BELOW_DPI:
        # Seule amélioration démontrée ; l'image d'origine d'une capture manuelle n'est jamais modifiée. Aucun contenu n'est ajouté :
        # un champ illisible reste une abstention.
        upscale = UPSCALE_FACTOR
        corrected = cv2.resize(corrected, None, fx=upscale, fy=upscale, interpolation=cv2.INTER_CUBIC)
    result = {"image": corrected, "seconds": seconds, "sharpness": sharpness,
            "estimated_dpi": estimated_dpi, "low_resolution": estimated_dpi < 120.0,
            "brightness": brightness, "manual": manual, "perspective_corrected": detected is not None and not manual,
            "corners": detected.corners.tolist() if detected is not None and not manual else None}
    if upscale != 1.0:
        result["upscale_factor"] = upscale
    return result, "accepted"


def save_capture(output, capture, *, source, index):
    cv2, _ = cv()
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    if source not in {"webcam", "mp4", "manual"}:
        raise ValueError("Source inconnue")
    capture_id = uuid4().hex
    image_path = output / f"{capture_id}.png"
    if not cv2.imwrite(str(image_path), capture["image"]):
        raise OSError("Écriture PNG échouée")
    metadata = {k: v for k, v in capture.items() if k != "image"}
    metadata.update(id=capture_id, source=source, frame_index=index, image=image_path.name,
                    image_sha256=digest(image_path), review_required=True, financial_approval=False)
    (output / f"{capture_id}.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return image_path, metadata


def run(source, output, *, interval=1.0, max_captures=10, duration=60,
        camera=0, preview=False, manual_file=None, inbox=None, api_base=None, supplier=None,
        manual_only=False, width=None, height=None, min_dpi=MIN_AUTOMATIC_DPI):
    cv2, _ = cv()
    output = Path(output)
    if interval < .2 or max_captures < 1 or duration < 1:
        raise ValueError("Fréquence, quota ou durée invalide")
    if manual_only and not preview and manual_file is None:
        raise ValueError("--manual-only exige --preview")
    if manual_file is not None:
        image = cv2.imread(str(manual_file), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError("Image manuelle illisible")
        selected, reason = process_frame(image, seconds=0, selector=Selector(), manual=True)
        path, metadata = save_capture(output, selected, source="manual", index=0)
        published = [publish_ready(path, inbox)] if inbox is not None else []
        submitted = [submit_local(path, api_base, supplier)] if api_base is not None else []
        return {"saved": [str(path)], "rejections": {}, "metadata": [metadata],
                "published": published, "submitted": submitted}
    capture = cv2.VideoCapture(camera, cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY) if source == "webcam" else cv2.VideoCapture(str(source), cv2.CAP_FFMPEG)
    if not capture.isOpened():
        raise ValueError("Webcam ou MP4 indisponible")
    requested = (int(width), int(height)) if width and height else None
    if requested and source == "webcam":
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, requested[0])
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, requested[1])
    fps = capture.get(cv2.CAP_PROP_FPS)
    if source != "webcam" and (fps <= 0 or not (fps < float("inf"))):
        capture.release()
        raise ValueError("Cadence MP4 invalide")
    fps = fps if fps > 0 else 15.0
    selector = Selector(min_interval=interval)
    negotiated = None  # résolution réellement livrée par le pilote, lue sur la première image (pas sur la propriété demandée)
    saved, rejections, published, submitted = [], {}, [], []
    started, next_sample, index = time.monotonic(), 0.0, 0
    try:
        while len(saved) < max_captures and time.monotonic() - started < duration:
            ok, frame = capture.read()
            if not ok:
                break
            if negotiated is None:
                negotiated = negotiation_report(requested, frame.shape[1], frame.shape[0], source == "webcam")
            seconds = time.monotonic() - started if source == "webcam" else index / fps
            manual = False
            if preview:
                cv2.imshow("VeriFlow X - s: capture manuelle, q: quitter", frame)
                key = cv2.waitKey(1) & 0xff
                if key == ord("q"):
                    break
                manual = key == ord("s")
            if manual or (not manual_only and seconds >= next_sample):
                selected, reason = process_frame(frame, seconds=seconds, selector=selector, manual=manual, min_dpi=min_dpi)
                if selected is not None:
                    path, _ = save_capture(output, selected, source="webcam" if source == "webcam" else "mp4", index=index)
                    saved.append(str(path))
                    if inbox is not None:
                        published.append(publish_ready(path, inbox))
                    if api_base is not None:
                        submitted.append(submit_local(path, api_base, supplier))
                else:
                    rejections[reason] = rejections.get(reason, 0) + 1
                next_sample = seconds + interval
            index += 1
    finally:
        capture.release()
        if preview:
            cv2.destroyAllWindows()
    return {"saved": saved, "rejections": rejections, "decoded_frames": index, "negotiated_resolution": negotiated,
            "review_required": True, "published": published, "submitted": submitted}


def publish_ready(image_path, inbox):
    """Atomically publish a reviewed PNG for the existing .ready watcher."""
    image_path, inbox = Path(image_path), Path(inbox)
    if not inbox.is_absolute() or not inbox.is_dir() or inbox.is_symlink():
        raise ValueError("Boîte d'arrivée absolue et existante requise")
    if any(part.casefold().startswith("onedrive") for part in inbox.parts):
        raise ValueError("Boîte d'arrivée hors OneDrive requise")
    project = Path(__file__).resolve().parents[2]
    resolved = inbox.resolve()
    if resolved.is_relative_to(project) or project.is_relative_to(resolved):
        raise ValueError("Boîte d'arrivée isolée du projet requise")
    if image_path.suffix.lower() != ".png" or not image_path.is_file() or image_path.is_symlink():
        raise ValueError("PNG local requis")
    image_sha = digest(image_path)
    metadata = image_path.with_suffix(".json")
    if not metadata.is_file() or json.loads(metadata.read_text(encoding="utf-8")).get("image_sha256") != image_sha:
        raise ValueError("Métadonnées de capture absentes ou SHA différent")
    destination = inbox / f"{image_sha}.png.ready"
    if destination.exists():
        if digest(destination) != image_sha:
            raise ValueError("Publication existante différente")
        return {"path": str(destination), "replayed": True, "sha256": image_sha}
    staging = inbox / f".{uuid4().hex}.pending"
    try:
        shutil.copyfile(image_path, staging)
        if digest(staging) != image_sha:
            raise OSError("Copie modifiée")
        try:
            os.link(staging, destination)
        except FileExistsError:
            if digest(destination) != image_sha:
                raise ValueError("Publication concurrente différente") from None
            return {"path": str(destination), "replayed": True, "sha256": image_sha}
    finally:
        staging.unlink(missing_ok=True)
    return {"path": str(destination), "replayed": False, "sha256": image_sha,
            "review_required": True}


def submit_local(image_path, api_base, supplier):
    """Submit to the existing batch API over loopback; the worker leaves invoices pending."""
    image_path = Path(image_path)
    if (not isinstance(supplier, str) or not 1 <= len(supplier.strip()) <= 200 or
            any(ord(char) < 32 or ord(char) == 127 for char in supplier)):
        raise ValueError("Fournisseur requis pour la soumission")
    parsed = urlsplit(api_base)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost"} or parsed.username or parsed.password or parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise ValueError("API locale HTTP sur boucle locale requise")
    if image_path.suffix.lower() != ".png" or not image_path.is_file():
        raise ValueError("PNG requis")
    image_sha = digest(image_path)
    meta = image_path.with_suffix(".json")
    if not meta.is_file() or json.loads(meta.read_text(encoding="utf-8")).get("image_sha256") != image_sha:
        raise ValueError("SHA de capture différent")
    image = image_path.read_bytes()
    if len(image) > 10 * 1024 * 1024:
        raise ValueError("PNG supérieur à 10 Mo")
    boundary = "vf" + uuid4().hex
    prefix = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"document_type\"\r\n\r\ninvoice\r\n"
              f"--{boundary}\r\nContent-Disposition: form-data; name=\"supplier\"\r\n\r\n{supplier.strip()}\r\n"
              f"--{boundary}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"{image_sha}.png\"\r\n"
              "Content-Type: image/png\r\n\r\n").encode("utf-8")
    body = prefix + image + f"\r\n--{boundary}--\r\n".encode("ascii")
    connection = http.client.HTTPConnection(parsed.hostname, parsed.port or 80, timeout=20)
    try:
        connection.request("POST", "/api/v1/batches", body=body, headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Idempotency-Key": f"capture:{image_sha}",
        })
        response = connection.getresponse()
        raw = response.read(1024 * 1024)
        if response.status not in {200, 202}:
            raise RuntimeError(f"Lot refusé par l'API locale : HTTP {response.status}")
        result = json.loads(raw)
        return {"batch_id": result["id"], "status": result["status"],
                "replayed": result.get("replayed", False), "sha256": image_sha}
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("webcam", "mp4", "manual", "publish", "submit"))
    parser.add_argument("--video", type=Path)
    parser.add_argument("--image", type=Path)
    parser.add_argument("--output", type=Path,
                        default=Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) /
                        "VeriFlowX-P2-product" / "captures")
    parser.add_argument("--inbox", type=Path)
    parser.add_argument("--api-base", default="http://127.0.0.1:18080")
    parser.add_argument("--supplier")
    parser.add_argument("--submit", action="store_true", help="Soumettre chaque capture au lot V2 local")
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--duration", type=float, default=60.0)
    parser.add_argument("--max-captures", type=int, default=10)
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--width", type=int, help="Largeur demandée à la webcam (vérifiée sur la première image reçue)")
    parser.add_argument("--height", type=int, help="Hauteur demandée à la webcam")
    parser.add_argument("--min-dpi", type=float, default=MIN_AUTOMATIC_DPI, help="Rejeter (motif « resolution ») les images automatiques sous cette résolution estimée (défaut mesuré : 90)")
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--manual-only", action="store_true", help="Seule la touche s enregistre")
    args = parser.parse_args()
    if args.submit and (not args.supplier or args.inbox is not None):
        parser.error("--submit exige --supplier et ne se combine pas avec --inbox")
    if args.command == "publish":
        if args.image is None or args.inbox is None:
            parser.error("--image et --inbox requis")
        result = publish_ready(args.image, args.inbox)
    elif args.command == "submit":
        if args.image is None:
            parser.error("--image requis")
        result = submit_local(args.image, args.api_base, args.supplier)
    elif args.command == "manual":
        if args.image is None:
            parser.error("--image requis")
        result = run(None, args.output, manual_file=args.image, inbox=args.inbox,
                     api_base=args.api_base if args.submit else None, supplier=args.supplier)
    elif args.command == "mp4":
        if args.video is None:
            parser.error("--video requis")
        result = run(args.video, args.output, interval=args.interval,
                     duration=args.duration, max_captures=args.max_captures, preview=args.preview,
                     inbox=args.inbox, api_base=args.api_base if args.submit else None, supplier=args.supplier,
                     manual_only=args.manual_only, width=args.width, height=args.height, min_dpi=args.min_dpi)
    else:
        result = run("webcam", args.output, interval=args.interval, duration=args.duration,
                     max_captures=args.max_captures, camera=args.camera, preview=args.preview,
                     inbox=args.inbox, api_base=args.api_base if args.submit else None, supplier=args.supplier,
                     manual_only=args.manual_only, width=args.width, height=args.height, min_dpi=args.min_dpi)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
