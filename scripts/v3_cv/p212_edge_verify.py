"""Full-resolution edge verification of a quadrilateral against the image (no model, no GT change).

For every edge: oriented derivative along the normal (sigma 1.5 px at native 1920 px), strong peaks within
+-24 px of the edge, fraction of samples with a peak within +-5 px, compared with control offsets (+-18 px shifted
edges) to rule out plain texture. An unverified edge may get a candidate line from the dominant alternative
offset. Candidates are evidence for the human reviewer only; nothing is written back to any annotation.
"""

import numpy as np
import cv2

SEARCH = 24
TOL = 5
MIN_PEAK = 7.0           # gray levels per pixel after smoothing
STEP = 8                 # px between samples along an edge
OFFS = np.arange(-SEARCH, SEARCH + 1, dtype=np.float32)


def derivative_profiles(gray, p0, p1, normal, margin=0.06):
    length = float(np.linalg.norm(p1 - p0))
    ts = np.linspace(margin, 1 - margin, max(int(length / STEP), 10))
    profiles, bases = [], []
    for t in ts:
        base = p0 + (p1 - p0) * t
        xs = (base[0] + normal[0] * OFFS).astype(np.float32)
        ys = (base[1] + normal[1] * OFFS).astype(np.float32)
        if xs.min() < 1 or ys.min() < 1 or xs.max() >= gray.shape[1] - 1 or ys.max() >= gray.shape[0] - 1:
            continue
        profile = cv2.remap(gray, xs[None], ys[None], cv2.INTER_LINEAR)[0]
        profiles.append(np.abs(np.gradient(profile)))
        bases.append(base)
    return np.array(profiles), np.array(bases)


def peaks(profile):
    idx = [i for i in range(1, len(profile) - 1) if profile[i] >= MIN_PEAK and profile[i] >= profile[i - 1] and profile[i] > profile[i + 1]]
    return [float(OFFS[i]) for i in idx]


def edge_report(gray, quad):
    quad = np.asarray(quad, np.float32)
    centre = quad.mean(axis=0)
    result = []
    for i in range(4):
        p0, p1 = quad[i], quad[(i + 1) % 4]
        d = (p1 - p0) / np.linalg.norm(p1 - p0)
        n = np.array([d[1], -d[0]])
        if np.dot(n, (p0 + p1) / 2 - centre) < 0:
            n = -n
        prof, bases = derivative_profiles(gray, p0, p1, n)
        if len(prof) < 8:
            result.append({"verified": False, "fraction": 0.0, "control": 0.0, "median_offset": None, "candidate": None})
            continue
        sample_peaks = [peaks(p) for p in prof]
        near = lambda shift: np.mean([any(abs(o - shift) <= TOL for o in pk) for pk in sample_peaks])
        fraction = float(near(0))
        control = float(max(near(-18), near(18)))
        offsets = [min(pk, key=abs) for pk in sample_peaks if any(abs(o) <= TOL for o in pk)]
        # dominant alternative position, 4 px bins, over all peaks
        flat = [o for pk in sample_peaks for o in pk]
        hist = np.histogram(flat, bins=np.arange(-SEARCH - 2, SEARCH + 6, 4))[0] if flat else np.array([0])
        cand = None
        if flat:
            b = int(np.argmax(hist))
            centre_off = -SEARCH - 2 + 4 * b + 2
            members = [(base, [o for o in pk if abs(o - centre_off) <= 3]) for base, pk in zip(bases, sample_peaks)]
            pts = [base + n * min(os_, key=lambda o: abs(o - centre_off)) for base, os_ in members if os_]
            if len(pts) >= 0.4 * len(prof) and len(pts) >= 8:
                vx, vy, x0, y0 = cv2.fitLine(np.array(pts, np.float32), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
                cand = {"offset": float(centre_off), "fraction": len(pts) / len(prof), "line": (np.array([x0, y0]), np.array([vx, vy]))}
        result.append({"verified": fraction >= 0.5 and fraction >= 1.5 * max(control, 0.05),
                       "fraction": fraction, "control": control,
                       "median_offset": float(np.median(offsets)) if offsets else None, "candidate": cand})
    return result


def line_intersection(a, b):
    (p, d), (q, e) = a, b
    m = np.array([[d[0], -e[0]], [d[1], -e[1]]])
    if abs(np.linalg.det(m)) < 1e-6:
        return None
    return p + np.linalg.solve(m, q - p)[0] * d


def candidate_quad(quad, report):
    """Replace only unverified edges having a supported alternative line; keep verified edges as they are."""
    quad = np.asarray(quad, np.float32)
    lines = []
    for i, e in enumerate(report):
        p0, p1 = quad[i], quad[(i + 1) % 4]
        if e["verified"] or e["candidate"] is None:
            lines.append((p0, (p1 - p0) / np.linalg.norm(p1 - p0)))
        else:
            lines.append(e["candidate"]["line"])
    corners = [line_intersection(lines[(i - 1) % 4], lines[i]) for i in range(4)]
    if any(c is None for c in corners):
        return None
    corners = np.array(corners)
    if np.max(np.linalg.norm(corners - quad, axis=1)) > 3 * SEARCH or not cv2.isContourConvex(corners.reshape(-1, 1, 2)):
        return None
    return corners


def verify(image, quad):
    gray = cv2.GaussianBlur(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), (0, 0), 1.5).astype(np.float32)
    report = edge_report(gray, quad)
    status = [e["verified"] for e in report]
    changed = any((not e["verified"]) and e["candidate"] is not None for e in report)
    cand = candidate_quad(quad, report) if changed else None
    if cand is not None:  # the candidate is only worth showing if it verifies better than the original
        again = edge_report(gray, cand)
        if sum(e["verified"] for e in again) <= sum(status):
            cand = None
    return {"edges": report, "verified_count": sum(status), "candidate": cand}
