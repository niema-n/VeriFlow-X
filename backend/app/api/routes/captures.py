"""P4.5 : analyse, redressement et sélection de captures. Mode local uniquement (même garde que les corrections).

Réutilise le pipeline OpenCV existant ; n'écrit rien en base, n'approuve rien : le résultat d'un redressement est une image que l'opérateur
transmet ensuite lui-même à POST /batches (OCR hybride)."""
import json
import os
import tempfile

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse, Response

from backend.app.api.routes.invoices import require_local_corrections
from backend.app.services import capture_service as captures

router = APIRouter(prefix="/captures", tags=["Captures (local)"], dependencies=[Depends(require_local_corrections)])


def _guard(call):
    try:
        return call()
    except captures.CaptureUnavailable:
        raise HTTPException(503, "Le pipeline OpenCV n'est pas disponible dans cet environnement.") from None
    except captures.CaptureError as error:
        raise HTTPException(422, str(error)) from None


async def _read_image(upload: UploadFile):
    data = await upload.read(captures.MAX_IMAGE_BYTES + 1)
    return _guard(lambda: captures.decode_image(data))


@router.post("/analyze", summary="Détecter le document, mesurer la qualité et la résolution d'une image")
async def analyze(image: UploadFile = File(...)):
    frame = await _read_image(image)
    return JSONResponse(_guard(lambda: captures.analyze_image(frame)), headers={"Cache-Control": "no-store"})


@router.post("/rectify", summary="Redresser l'image selon quatre coins confirmés par l'opérateur")
async def rectify(image: UploadFile = File(...), corners: str = Form(..., max_length=2000), upscale: bool = Form(True)):
    frame = await _read_image(image)
    try:
        parsed = json.loads(corners)
    except ValueError:
        raise HTTPException(422, "Coins illisibles (JSON attendu).") from None
    png, info = _guard(lambda: captures.rectify_image(frame, parsed, upscale=upscale))
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store", "X-Capture-Info": json.dumps(info, separators=(",", ":"))})


@router.post("/video", summary="Sélectionner des captures dans un MP4 (qualité, résolution, déduplication)")
def video(file: UploadFile = File(...)):
    handle, path = tempfile.mkstemp(suffix=".mp4", prefix="veriflow-capture-")
    try:
        with os.fdopen(handle, "wb") as out:
            size, head = 0, b""
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > captures.MAX_VIDEO_BYTES:
                    raise HTTPException(413, "Vidéo supérieure à 50 Mo.")
                head = head or chunk[:12]
                out.write(chunk)
        if size == 0 or head[4:8] != b"ftyp":
            raise HTTPException(415, "Seuls les fichiers MP4 sont acceptés.")
        return JSONResponse(_guard(lambda: captures.analyze_video(path)), headers={"Cache-Control": "no-store"})
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
