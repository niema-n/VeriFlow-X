"""CAM.BUG.04 — le contour est celui de la FEUILLE (jamais d'un tableau interne), sur des scènes synthétiques variées."""

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from backend.app.services import capture_service as captures  # noqa: E402


def scene(corners, size=(1440, 1920), background=60, table=True, glare=False, colour=None):
    height, width = size
    image = np.full((height, width, 3), background, np.uint8)
    if colour is not None:
        image[:] = colour
    noise = np.random.default_rng(3).integers(-6, 7, image.shape)
    image = np.clip(image.astype(int) + noise, 0, 255).astype(np.uint8)
    sheet = np.full((1400, 1000, 3), 236, np.uint8)  # feuille à plat avec un grand tableau encadré, puis projetée
    for row in range(120, 420, 45):
        cv2.putText(sheet, "Facture FA-2026/001  Fournisseur", (80, row), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (25, 25, 25), 2)
    if table:
        for y in range(520, 1140, 90):
            cv2.line(sheet, (80, y), (920, y), (20, 20, 20), 3)
        cv2.rectangle(sheet, (80, 520), (920, 1150), (20, 20, 20), 4)
        cv2.rectangle(sheet, (80, 520), (920, 610), (90, 60, 40), -1)
    matrix = cv2.getPerspectiveTransform(np.float32([[0, 0], [999, 0], [999, 1399], [0, 1399]]), np.float32(corners))
    warped = cv2.warpPerspective(sheet, matrix, (width, height))
    mask = cv2.warpPerspective(np.full(sheet.shape[:2], 255, np.uint8), matrix, (width, height))
    image[mask > 127] = warped[mask > 127]
    if glare:
        spot = np.zeros(image.shape[:2], np.float32)
        cv2.circle(spot, tuple(int(v) for v in np.mean(corners, axis=0)), 180, 1.0, -1)
        spot = cv2.GaussianBlur(spot, (0, 0), 70)
        image = np.clip(image + spot[:, :, None] * 60, 0, 255).astype(np.uint8)
    return image


def error(found, corners):
    return max(min(np.hypot(*(np.array(point) - np.array(other))) for other in found[0]) for point in corners)


PORTRAIT = [[520, 110], [1420, 130], [1440, 1350], [500, 1330]]
CASES = {
    "portrait": dict(corners=PORTRAIT),
    "perspective": dict(corners=[[640, 160], [1330, 210], [1520, 1300], [430, 1240]]),
    "rotation": dict(corners=[[760, 120], [1560, 520], [1100, 1340], [320, 920]]),
    "paysage": dict(corners=[[220, 260], [1700, 280], [1690, 1200], [230, 1180]]),
    "ticket": dict(corners=[[780, 90], [1150, 100], [1140, 1360], [770, 1350]]),
    "fond clair": dict(corners=PORTRAIT, background=165),
    "fond coloré": dict(corners=PORTRAIT, colour=(60, 110, 160)),
    "reflet": dict(corners=PORTRAIT, glare=True),
    "vidéo verticale": dict(corners=[[130, 350], [950, 370], [960, 1550], [120, 1540]], size=(1920, 1080)),
}


@pytest.mark.parametrize("name", CASES)
def test_outer_sheet_is_found_not_the_table(name):
    case = CASES[name]
    found = captures.find_document(scene(**case))
    assert found is not None, name
    assert error(found, case["corners"]) < 30, (name, found[0])


def test_sheet_filling_the_frame_never_returns_the_inner_table():
    found = captures.find_document(scene([[-60, -60], [1980, -60], [1980, 1500], [-60, 1500]]))
    assert found is None or found[1] > 0.9


def test_partly_visible_sheet_never_allows_automatic_capture_of_the_table():
    analysis = captures.analyze_image(scene([[-250, 120], [700, 130], [690, 1340], [-260, 1330]]))
    assert analysis["automatic_capture"]["would_be_accepted"] is False or "document_cut" in analysis["warnings"]


def test_empty_desk_gives_nothing():
    assert captures.find_document(scene([[-10, -10], [-9, -10], [-9, -9], [-10, -9]], table=False)) is None
