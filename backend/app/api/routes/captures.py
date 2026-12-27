"""P4.5 : analyse, redressement et sélection de captures. Mode local uniquement (même garde que les corrections).

Réutilise le pipeline OpenCV existant ; n'écrit rien en base, n'approuve rien : le résultat d'un redressement est une image que l'opérateur
transmet ensuite lui-même à POST /batches (OCR hybride)."""
import json
import os
import tempfile
import threading

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from fastapi.responses import JSONResponse, Response

from backend.app.api.routes.invoices import require_local_corrections
from backend.app.db.database import get_db
from backend.app.security import audit
from backend.app.security.deps import actor_name, client_ip, current_principal
from backend.app.services import capture_service as captures

router = APIRouter(prefix="/captures", tags=["Captures (local)"], dependencies=[Depends(require_local_corrections)])


# --- téléphone : l'API authentifie et délègue à la passerelle, démarrée à la demande ---------------------------

def _gateway(path: str, body: dict) -> dict:
    base = os.environ.get("MOBILE_GATEWAY_URL", "")
    unavailable = HTTPException(503, "La connexion téléphone n'est pas démarrée (scripts\\p7_demo.ps1 phone).")
    if not base:
        raise unavailable
    try:
        response = httpx.post(base + path, json=body, timeout=5, trust_env=False)
    except httpx.HTTPError:
        raise unavailable from None
    if response.status_code >= 400:
        raise HTTPException(response.status_code, response.json().get("detail", "Appairage refusé."))
    return response.json()


def _owner(request: Request) -> str:
    return actor_name(request) or "local"


class PairingAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    offer_id: int = Field(ge=1)
    sdp: str = Field(min_length=3, max_length=48_000)


SESSION_ID = Path(..., pattern="^[0-9a-f]{16}$")


@router.post("/pairing", summary="Créer un appairage téléphone temporaire (QR Code)")
def create_pairing(request: Request, db: Session = Depends(get_db)):
    result = _gateway("/sessions", {"owner": _owner(request)})
    audit.record(db, "capture.phone_pairing", "success", actor=current_principal(request), client_ip=client_ip(request))
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


@router.get("/pairing/{session_id}", summary="État de l'appairage et offre du téléphone")
def read_pairing(request: Request, session_id: str = SESSION_ID):
    return JSONResponse(_gateway(f"/sessions/{session_id}/state", {"owner": _owner(request)}),
                        headers={"Cache-Control": "no-store"})


@router.get("/pairing/{session_id}/photo", summary="Dernière photo pleine résolution envoyée par le téléphone")
def pairing_photo(request: Request, session_id: str = SESSION_ID):
    base = os.environ.get("MOBILE_GATEWAY_URL", "")
    try:
        response = httpx.post(f"{base}/sessions/{session_id}/photo", json={"owner": _owner(request)}, timeout=30,
                              trust_env=False) if base else None
    except httpx.HTTPError:
        response = None
    if response is None:
        raise HTTPException(503, "La connexion téléphone n'est pas démarrée.")
    if response.status_code != 200:
        raise HTTPException(response.status_code, "Photo indisponible.")
    return Response(response.content, media_type=response.headers["content-type"], headers={"Cache-Control": "no-store"})


@router.post("/pairing/{session_id}/answer", summary="Répondre à l'offre WebRTC du téléphone")
def answer_pairing(body: PairingAnswer, request: Request, session_id: str = SESSION_ID):
    return _gateway(f"/sessions/{session_id}/answer",
                    {"owner": _owner(request), "offer_id": body.offer_id, "sdp": body.sdp})


@router.post("/pairing/{session_id}/close", summary="Terminer l'appairage")
def close_pairing(request: Request, session_id: str = SESSION_ID):
    return _gateway(f"/sessions/{session_id}/close", {"owner": _owner(request)})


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


PREVIEW_MAX_BYTES = 1_500_000
_PREVIEW_SLOTS = threading.BoundedSemaphore(2)   # contre-pression : au plus deux aperçus analysés en même temps


@router.post("/preview", summary="Aperçu en direct : contour et qualité d'une image réduite (sans OCR)")
def preview(image: UploadFile = File(...)):
    data = image.file.read(PREVIEW_MAX_BYTES + 1)
    if len(data) > PREVIEW_MAX_BYTES:
        raise HTTPException(413, "Image d'aperçu trop grande.")
    if not _PREVIEW_SLOTS.acquire(blocking=False):
        raise HTTPException(429, "Analyse occupée.", headers={"Retry-After": "1"})
    try:
        frame = _guard(lambda: captures.decode_image(data))
        return JSONResponse(_guard(lambda: captures.analyze_image(frame)), headers={"Cache-Control": "no-store"})
    finally:
        _PREVIEW_SLOTS.release()


@router.post("/rectify", summary="Redresser l'image selon quatre coins confirmés par l'opérateur")
async def rectify(image: UploadFile = File(...), corners: str = Form(..., max_length=2000), upscale: bool = Form(True)):
    frame = await _read_image(image)
    try:
        parsed = json.loads(corners)
    except ValueError:
        raise HTTPException(422, "Coins illisibles (JSON attendu).") from None
    png, info = _guard(lambda: captures.rectify_image(frame, parsed, upscale=upscale))
    return Response(png, media_type="image/png" if png[:4] == b"\x89PNG" else "image/jpeg", headers={"Cache-Control": "no-store", "X-Capture-Info": json.dumps(info, separators=(",", ":"))})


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
