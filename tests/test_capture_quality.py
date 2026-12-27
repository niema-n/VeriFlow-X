"""CAM.05 — ombre, document coupé, trop loin, incliné : signalés ; une bonne image ne l'est pas."""

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

from backend.app.services import capture_service as captures  # noqa: E402


def scene(corners, shadow=False):
    image = np.full((1440, 1920, 3), 60, np.uint8)
    sheet = np.full((1440, 1920, 3), 235, np.uint8)
    for row in range(260, 1100, 70):
        cv2.putText(sheet, "Facture  Total TTC 120,00  TVA 20,00", (560, row), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (20, 20, 20), 2)
    mask = np.zeros(image.shape[:2], np.uint8)
    cv2.fillConvexPoly(mask, np.array(corners, np.int32), 1)
    image[mask == 1] = sheet[mask == 1]
    if shadow:
        light = np.clip(1.0 - (np.arange(1920) - 700) / 900, 0.4, 1.0)  # pénombre progressive
        image = (image * light[None, :, None]).astype(np.uint8)
    return image


GOOD = [[460, 120], [1460, 120], [1460, 1320], [460, 1320]]


def warnings(image):
    return captures.analyze_image(image)["warnings"]


def test_clean_sheet_has_no_shadow_or_framing_warning():
    assert not {"shadows", "document_cut", "too_far", "tilted"} & set(warnings(scene(GOOD)))


def test_shadow_across_the_sheet_is_reported():
    assert "shadows" in warnings(scene(GOOD, shadow=True))


def test_framing_problems_are_reported():
    assert "document_cut" in warnings(scene([[0, 120], [1000, 120], [1000, 1320], [0, 1320]])) or \
        "no_document_detected" in warnings(scene([[0, 120], [1000, 120], [1000, 1320], [0, 1320]]))
    assert "too_far" in warnings(scene([[700, 400], [1150, 400], [1150, 1000], [700, 1000]]))
    assert "tilted" in warnings(scene([[700, 150], [1550, 500], [1150, 1350], [300, 1000]]))


def test_hard_shadow_never_allows_automatic_capture():
    image = scene(GOOD)
    image[:, 960:] = (image[:, 960:] * 0.45).astype(np.uint8)
    assert captures.analyze_image(image)["automatic_capture"]["would_be_accepted"] is False
