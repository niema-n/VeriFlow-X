"""P4.5 : analyse, redressement et sélection de captures (pipeline OpenCV existant). Images et vidéos SYNTHÉTIQUES : aucun essai webcam physique."""
import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.api.routes import captures as routes
from backend.app.api.routes.invoices import require_local_corrections

POSE = [(560, 60), (1360, 90), (1330, 1030), (590, 1000)]  # TL, TR, BR, BL dans une image 1920x1080


def page(width=900, height=1273):
    img = np.full((height, width, 3), 250, np.uint8)
    for i in range(30):
        cv2.putText(img, f"Ligne {i:02d} Reference A-{100 + i} 250 0,12 30,00", (40, 60 + i * 38), cv2.FONT_HERSHEY_SIMPLEX, .8, (20, 20, 20), 2, cv2.LINE_AA)
    return img


def scene(size=(1920, 1080), pose=POSE, gain=1.0, blur=0, empty=False):
    w, h = size
    desk = np.full((h, w, 3), (38, 52, 66), np.uint8)
    desk = np.clip(desk + np.random.default_rng(7).normal(0, 6, desk.shape), 0, 255).astype(np.uint8)
    if not empty:
        src = page()
        ph, pw = src.shape[:2]
        k = h / 1080
        quad = np.float32([[x * k + (w - 1920 * k) / 2, y * k] for x, y in pose])
        m = cv2.getPerspectiveTransform(np.float32([[0, 0], [pw, 0], [pw, ph], [0, ph]]), quad)
        warped = cv2.warpPerspective(src, m, (w, h), flags=cv2.INTER_AREA)
        mask = cv2.warpPerspective(np.full((ph, pw), 255, np.uint8), m, (w, h))
        desk[mask > 0] = warped[mask > 0]
    if blur:
        desk = cv2.GaussianBlur(desk, (0, 0), blur)
    return np.clip(desk.astype(np.float32) * gain, 0, 255).astype(np.uint8)


def png(image):
    return cv2.imencode(".png", image)[1].tobytes()


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(routes.router, prefix="/api/v1")
    app.dependency_overrides[require_local_corrections] = lambda: None
    with TestClient(app) as c:
        yield c


def analyze(client, image):
    r = client.post("/api/v1/captures/analyze", files={"image": ("x.png", png(image), "image/png")})
    assert r.status_code == 200, r.text
    return r.json()


def test_clear_scene_is_detected_with_corners_close_to_the_true_page(client):
    out = analyze(client, scene())
    assert out["corners"] and out["automatic_capture"] == {"would_be_accepted": True, "reason": "accepted"}
    truth = np.float32(POSE)
    error = np.linalg.norm(np.float32(out["corners"]) - truth, axis=1).mean()
    assert error < 6 and out["review_required"] is True and out["financial_approval"] is False
    assert out["estimated_dpi"] > 90 and out["width"] == 1920 and out["height"] == 1080


def test_empty_desk_dark_and_low_resolution_scenes_give_explicit_warnings(client):
    empty = analyze(client, scene(empty=True))
    assert empty["corners"] is None and "no_document_detected" in empty["warnings"] and empty["automatic_capture"]["reason"] == "no_document"
    dark = analyze(client, scene(gain=.08))
    assert "too_dark" in dark["warnings"] and dark["automatic_capture"]["reason"] == "quality"
    small = analyze(client, scene(size=(1280, 720)))
    assert "below_automatic_minimum" in small["warnings"] and small["automatic_capture"]["reason"] == "resolution"
    blurred = analyze(client, scene(blur=7))
    assert "low_sharpness" in blurred["warnings"] and blurred["automatic_capture"]["reason"] == "quality"


def test_rectify_returns_a_png_and_applies_the_demonstrated_upscale_only_between_90_and_120_dpi(client):
    image = scene()
    corners = analyze(client, image)["corners"]
    r = client.post("/api/v1/captures/rectify", files={"image": ("x.png", png(image), "image/png")}, data={"corners": json.dumps(corners)})
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    info = json.loads(r.headers["x-capture-info"])
    out = cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR)
    assert out.shape[1] == info["width"] and info["review_required"] is True and info["financial_approval"] is False
    assert 90 <= info["estimated_dpi"] < 120 and info["upscale_factor"] == 1.5
    refused = client.post("/api/v1/captures/rectify", files={"image": ("x.png", png(image), "image/png")}, data={"corners": json.dumps(corners), "upscale": "false"})
    assert json.loads(refused.headers["x-capture-info"])["upscale_factor"] == 1.0
    # sous 90 DPI : jamais d'agrandissement (il fabriquerait des valeurs fausses), avertissement seulement
    low = scene(size=(1280, 720))
    low_corners = analyze(client, low)["corners"]
    low_info = json.loads(client.post("/api/v1/captures/rectify", files={"image": ("x.png", png(low), "image/png")}, data={"corners": json.dumps(low_corners)}).headers["x-capture-info"])
    assert low_info["upscale_factor"] == 1.0 and low_info["below_automatic_minimum"] is True


@pytest.mark.parametrize("corners", ["not json", "[[0,0],[1,1]]", "[[0,0],[10,0],[10,10],[0,NaN]]", "[[-500,0],[10,0],[10,10],[0,10]]",
                                      "[[0,0],[1,0],[1,1],[0,1]]", "[[0,0],[100,0],[0,0],[100,0]]", "[[0,0],[500,0],[1000,0],[250,0]]"])
def test_invalid_or_degenerate_corners_are_refused(client, corners):
    r = client.post("/api/v1/captures/rectify", files={"image": ("x.png", png(scene()), "image/png")}, data={"corners": corners})
    assert r.status_code == 422, (corners, r.text)


def test_non_images_and_oversized_inputs_are_refused(client):
    assert client.post("/api/v1/captures/analyze", files={"image": ("x.png", b"not an image", "image/png")}).status_code == 422
    assert client.post("/api/v1/captures/analyze", files={"image": ("x.gif", b"GIF89a" + b"0" * 100, "image/gif")}).status_code == 422
    assert client.post("/api/v1/captures/analyze", files={"image": ("x.png", b"", "image/png")}).status_code == 422


def make_video(path, frames):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 5, (1920, 1080))
    for frame, seconds in frames:
        for _ in range(int(seconds * 5)):
            writer.write(frame)
    writer.release()


def test_video_selection_keeps_good_distinct_frames_and_reports_rejections(client, tmp_path):
    pose_b = [(960, 40), (1760, 110), (1720, 1050), (930, 1000)]  # même taille, page décalée à droite : image perceptuellement distincte
    path = tmp_path / "bureau.mp4"
    make_video(path, [(scene(), 3), (scene(blur=7), 2), (scene(gain=.08), 2), (scene(pose=pose_b), 3), (scene(empty=True), 2)])
    r = client.post("/api/v1/captures/video", files={"file": ("bureau.mp4", path.read_bytes(), "video/mp4")})
    assert r.status_code == 200, r.text
    out = r.json()
    assert len(out["candidates"]) == 2  # une capture par pose distincte : doublons, flou, noir et bureau vide écartés
    assert set(out["rejections"]) >= {"duplicate", "quality", "no_document"}
    first = out["candidates"][0]
    assert first["corners"] and first["image_jpeg_base64"] and out["review_required"] is True and out["financial_approval"] is False
    # le candidat se redresse ensuite comme n'importe quelle image
    import base64
    jpeg = base64.b64decode(first["image_jpeg_base64"])
    again = client.post("/api/v1/captures/rectify", files={"image": ("f.jpg", jpeg, "image/jpeg")}, data={"corners": json.dumps(first["corners"])})
    assert again.status_code == 200


def test_video_rejects_non_mp4_and_too_long_videos(client, tmp_path, monkeypatch):
    assert client.post("/api/v1/captures/video", files={"file": ("x.mp4", b"\x00" * 64, "video/mp4")}).status_code == 415
    path = tmp_path / "v.mp4"
    make_video(path, [(scene(), 2)])
    monkeypatch.setattr(routes.captures, "MAX_VIDEO_SECONDS", 1)
    assert client.post("/api/v1/captures/video", files={"file": ("v.mp4", path.read_bytes(), "video/mp4")}).status_code == 422
    monkeypatch.setattr(routes.captures, "MAX_VIDEO_BYTES", 10)
    assert client.post("/api/v1/captures/video", files={"file": ("v.mp4", path.read_bytes(), "video/mp4")}).status_code == 413


def test_routes_are_hidden_without_the_local_guard():
    app = FastAPI()
    app.include_router(routes.router, prefix="/api/v1")
    with TestClient(app) as c:
        assert c.post("/api/v1/captures/analyze", files={"image": ("x.png", b"x", "image/png")}).status_code == 404
