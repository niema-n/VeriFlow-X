"""Validation commune des fichiers importés et limites de décodage."""

import logging
import math
import re
import warnings
from pathlib import Path
from uuid import uuid4

import pymupdf
from PIL import Image, ImageOps
from starlette.concurrency import run_in_threadpool


MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000
MAX_IMAGE_DIMENSION = 10_000
MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}
DEFAULT_UPLOAD_DIR = Path(__file__).resolve().parents[3] / "uploads"
STORED_FILENAME = re.compile(r"[0-9a-f]{32}\.(?:pdf|jpg|jpeg|png)")
IMAGE_FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG"}


class InvalidDocument(ValueError):
    """Le fichier ne respecte pas les formats ou limites autorisés."""


class UploadTooLarge(InvalidDocument):
    """Le fichier dépasse la limite fixée pour un import."""


ACTIVE_CONTENT = re.compile(r"/S\s*/(?:JavaScript|Launch|SubmitForm|ImportData)(?![A-Za-z])|/JS(?![A-Za-z])")
PDF_STRINGS = re.compile(r"\((?:\\.|[^\\()])*\)")  # le texte entre parenthèses n'est pas de la structure


def resolve_stored_file(upload_dir: Path, filename: str) -> Path:
    if not STORED_FILENAME.fullmatch(filename):
        raise FileNotFoundError("Aucun fichier importé associé.")
    root = upload_dir.resolve()
    path = root / filename
    if path.resolve().parent != root or not path.is_file():
        raise FileNotFoundError("Fichier introuvable.")
    return path


def check_image_size(width: int, height: int) -> None:
    if (
        min(width, height) <= 0
        or max(width, height) > MAX_IMAGE_DIMENSION
        or width * height > MAX_IMAGE_PIXELS
    ):
        raise InvalidDocument("Dimensions d'image non autorisées.")


def load_document_image(file_path: Path) -> Image.Image:
    """Vérifie l'intégrité puis décode une image RGB indépendante du fichier."""
    expected_format = IMAGE_FORMATS.get(file_path.suffix.lower())
    if expected_format is None:
        raise InvalidDocument("Format d'image non autorisé.")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(file_path) as source:
                if source.format != expected_format:
                    raise InvalidDocument("Le contenu ne correspond pas à l'extension.")
                check_image_size(*source.size)
                if getattr(source, "n_frames", 1) != 1:
                    raise InvalidDocument("Les images animées ne sont pas autorisées.")
                source.verify()

            # verify() ne décode pas tous les pixels, notamment pour JPEG.
            with Image.open(file_path) as source:
                source.load()
                oriented = ImageOps.exif_transpose(source)
                try:
                    # Les scans transparents sont composés sur un fond blanc.
                    if "A" in oriented.getbands() or "transparency" in oriented.info:
                        with oriented.convert("RGBA") as rgba:
                            result = Image.new("RGB", rgba.size, "white")
                            with rgba.getchannel("A") as alpha:
                                result.paste(rgba, mask=alpha)
                            return result
                    return oriented.convert("RGB")
                finally:
                    oriented.close()
    except InvalidDocument:
        raise
    except Exception as error:
        raise InvalidDocument("Image invalide ou corrompue.") from error


def validate_pdf(file_path: Path) -> None:
    try:
        with file_path.open("rb") as source:
            if source.read(5) != b"%PDF-":
                raise InvalidDocument("Signature PDF invalide.")
        # Sur Windows, une ouverture MuPDF avortée peut retenir le handle natif.
        # Le tampon (10 Mo maximum à l'importation) permet toujours le nettoyage.
        with pymupdf.open(stream=file_path.read_bytes(), filetype="pdf") as document:
            if (
                not document.is_pdf
                or document.needs_pass
                or document.is_repaired
                or document.page_count == 0
            ):
                raise InvalidDocument("PDF invalide, corrompu ou protégé par mot de passe.")
            if document.embfile_count():
                raise InvalidDocument("Les PDF avec pièces jointes ne sont pas autorisés.")
            # Ne pas accepter d'actions exécutables ou de contenu JavaScript.
            for xref in range(1, document.xref_length()):
                if document.xref_get_key(xref, "S")[1] in {
                    "/JavaScript", "/Launch", "/SubmitForm", "/ImportData",
                } or document.xref_get_key(xref, "JS")[0] != "null":
                    raise InvalidDocument("Contenu actif PDF non autorisé.")
                # une action écrite en ligne (dans le catalogue, une page…) n'a pas d'objet propre
                if ACTIVE_CONTENT.search(PDF_STRINGS.sub("()", document.xref_object(xref, compressed=True))):
                    raise InvalidDocument("Contenu actif PDF non autorisé.")
            for page in document:
                if not all(math.isfinite(v) and v > 0 for v in (page.rect.width, page.rect.height)):
                    raise InvalidDocument("Dimensions de page PDF invalides.")
                page.get_text("text")
    except InvalidDocument:
        raise
    except Exception as error:
        raise InvalidDocument("PDF invalide ou corrompu.") from error


def validate_document_file(file_path: Path) -> None:
    if file_path.suffix.lower() == ".pdf":
        validate_pdf(file_path)
    else:
        with load_document_image(file_path):
            pass


def upload_extension(filename: str | None) -> str:
    extension = Path(filename or "").suffix.lower()
    if extension not in MEDIA_TYPES:
        raise InvalidDocument("Seuls les fichiers PDF, JPG, JPEG et PNG sont autorisés.")
    return extension


async def store_upload(upload, upload_dir: Path) -> Path:
    """Store and validate an upload using an exclusive server-generated name."""
    extension = upload_extension(upload.filename)
    upload_dir.mkdir(parents=True, exist_ok=True)
    path = upload_dir / (uuid4().hex + extension)
    created = False
    try:
        size = 0
        with path.open("xb") as output:
            created = True
            while chunk := await upload.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_FILE_SIZE:
                    raise UploadTooLarge("Le fichier dépasse 10 Mo.")
                output.write(chunk)
        if size == 0:
            raise InvalidDocument("Le fichier est vide.")
        await run_in_threadpool(validate_document_file, path)
        return path
    except BaseException:
        if created:
            discard_upload(path)
        raise


def discard_upload(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logging.getLogger(__name__).error("Échec du nettoyage d'un fichier d'importation.")
