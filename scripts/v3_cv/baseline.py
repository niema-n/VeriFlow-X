"""Contour-based document capture, separate from the application backend."""

from dataclasses import dataclass

import cv2
import numpy as np


def order_corners(points):
    points = np.asarray(points, np.float32).reshape(4, 2)
    center = points.mean(axis=0)
    angles = np.arctan2(points[:, 1] - center[1], points[:, 0] - center[0])
    ordered = points[np.argsort(angles)]
    return np.roll(ordered, -np.argmin(ordered.sum(axis=1)), axis=0)


@dataclass
class Detection:
    corners: np.ndarray
    mask: np.ndarray
    area_ratio: float


def detect(image):
    height, width = image.shape[:2]
    scale = min(1.0, 960 / max(height, width))
    small = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else image
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    smooth = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(smooth, 40, 120)
    edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:12]:
        area = cv2.contourArea(contour)
        if not .08 <= area / (small.shape[0] * small.shape[1]) <= .92:
            continue
        perimeter = cv2.arcLength(contour, True)
        polygon = cv2.approxPolyDP(contour, .025 * perimeter, True)
        if len(polygon) != 4 or not cv2.isContourConvex(polygon):
            continue
        corners = order_corners(polygon[:, 0] / scale)
        mask = np.zeros((height, width), np.uint8)
        cv2.fillConvexPoly(mask, np.rint(corners).astype(np.int32), 1)
        return Detection(corners, mask, float(mask.mean()))
    return None


def rectify(image, corners):
    top_left, top_right, bottom_right, bottom_left = order_corners(corners)
    width = max(1, round(max(np.linalg.norm(top_right - top_left), np.linalg.norm(bottom_right - bottom_left))))
    height = max(1, round(max(np.linalg.norm(bottom_left - top_left), np.linalg.norm(bottom_right - top_right))))
    target = np.float32([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]])
    transform = cv2.getPerspectiveTransform(np.float32([top_left, top_right, bottom_right, bottom_left]), target)
    return cv2.warpPerspective(image, transform, (width, height))


@dataclass
class Capture:
    index: int
    corners: np.ndarray
    image: np.ndarray
    score: float
    track: int


class CaptureSelector:
    """Associate nearby quadrilaterals and keep one best frame per visible document."""

    def __init__(self, duplicate_iou=.7, max_gap=3):
        self.duplicate_iou = duplicate_iou
        self.max_gap = max_gap
        self.track = 0
        self.last_index = None
        self.last_mask = None
        self.best = {}

    def update(self, frame, detection):
        if detection is None:
            return None
        same = False
        if self.last_mask is not None and frame.index - self.last_index <= self.max_gap:
            intersection = np.count_nonzero((self.last_mask > 0) & (detection.mask > 0))
            union = np.count_nonzero((self.last_mask > 0) | (detection.mask > 0))
            same = union > 0 and intersection / union >= self.duplicate_iou
        if not same:
            self.track += 1
        self.last_mask = detection.mask
        self.last_index = frame.index
        brightness = 1 - abs(frame.brightness - 155) / 155
        stability = 1 if frame.stability is None else frame.stability
        score = (min(frame.sharpness / 700, 1) * .55
                 + max(0, brightness) * .25 + stability * .20)
        capture = Capture(frame.index, detection.corners, rectify(frame.image, detection.corners),
                          score, self.track)
        if self.track not in self.best or score > self.best[self.track].score:
            self.best[self.track] = capture
        return capture

    def selections(self):
        return list(self.best.values())
