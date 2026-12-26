"""AI-assisted pre-review of the P2.12 public proxy v2: geometric checks and contact sheets.

Pure image geometry: no U-Net output is read and no ground truth is modified. For every positive the
four quadrilateral edges are compared with the strongest local intensity transition along their normal
(sub-pixel sampling at 960 px width). The output is an AI pre-review CSV that is NEVER a human decision.
"""

import argparse
import csv
import json
import math
import os
from pathlib import Path

import cv2
import numpy as np

from scripts.v3_cv.p212_public_v2 import CORPUS, META, train_sample

OFFSETS = np.arange(-14, 15, dtype=np.float32)
MIN_STRENGTH = 6.0          # gray levels over 2 px
CONFORM_OFFSET = 2.5        # px at 960 px width
CONFORM_SUPPORT = 0.5
EDGE_NAMES = ("top", "right", "bottom", "left")
FIELDS = ["id", "split", "kind", "task", "ai_verdict", "ai_reason", "convex", "area_share", "min_support",
          "max_abs_offset_px", "top_offset", "right_offset", "bottom_offset", "left_offset", "top_support",
          "right_support", "bottom_support", "left_support", "proposed_points", "proposal_max_corner_shift_px",
          "dataset_flag", "ai_note", "human_decision_required"]


def line_fit(points):
    vx, vy, x0, y0 = cv2.fitLine(np.asarray(points, np.float32), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
    return np.array([x0, y0]), np.array([vx, vy])


def intersect(a, b):
    (p, d), (q, e) = a, b
    m = np.array([[d[0], -e[0]], [d[1], -e[1]]])
    if abs(np.linalg.det(m)) < 1e-6:
        return None
    t = np.linalg.solve(m, q - p)
    return p + t[0] * d


def edge_analysis(gray, quad):
    """Per edge: median signed offset of the strongest transition, support and the fitted line."""
    centre = quad.mean(axis=0)
    out = []
    for i in range(4):
        p0, p1 = quad[i], quad[(i + 1) % 4]
        length = float(np.linalg.norm(p1 - p0))
        direction = (p1 - p0) / length
        normal = np.array([direction[1], -direction[0]])
        if np.dot(normal, (p0 + p1) / 2 - centre) < 0:
            normal = -normal
        count = max(int(length / 6), 8)
        ts = np.linspace(0.08, 0.92, count)
        offsets, strengths, hits = [], [], []
        for t in ts:
            base = p0 + (p1 - p0) * t
            xs = (base[0] + normal[0] * OFFSETS).astype(np.float32)
            ys = (base[1] + normal[1] * OFFSETS).astype(np.float32)
            valid = (xs >= 1) & (xs < gray.shape[1] - 2) & (ys >= 1) & (ys < gray.shape[0] - 2)
            if valid.sum() < len(OFFSETS):
                continue
            profile = cv2.remap(gray, xs[None], ys[None], cv2.INTER_LINEAR)[0]
            grad = np.abs(profile[2:] - profile[:-2])
            k = int(np.argmax(grad))
            offsets.append(float(OFFSETS[k + 1]))
            strengths.append(float(grad[k]))
            hits.append(base + normal * OFFSETS[k + 1])
        if not offsets:
            out.append({"offset": None, "support": 0.0, "line": None})
            continue
        offsets, strengths = np.array(offsets), np.array(strengths)
        strong = strengths >= MIN_STRENGTH
        median = float(np.median(offsets[strong])) if strong.any() else 0.0
        agree = strong & (np.abs(offsets - median) <= 2.0)
        support = float(agree.sum() / len(offsets))
        line = line_fit([h for h, a in zip(hits, agree) if a]) if agree.sum() >= 5 else None
        out.append({"offset": median, "support": support, "line": line})
    return out


def analyse(image, quad_full):
    scale = 960 / image.shape[1]
    gray = cv2.GaussianBlur(cv2.cvtColor(cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA),
                                         cv2.COLOR_BGR2GRAY), (0, 0), 1.0).astype(np.float32)
    quad = np.asarray(quad_full, np.float32) * scale
    convex = bool(cv2.isContourConvex(quad.astype(np.float32).reshape(-1, 1, 2)))
    edges = edge_analysis(gray, quad)
    proposal = None
    if convex and all(e["line"] is not None for e in edges):
        corners = [intersect(edges[(i - 1) % 4]["line"], edges[i]["line"]) for i in range(4)]
        if all(c is not None for c in corners):
            proposal = np.array(corners) / scale
    area = cv2.contourArea(quad) / (gray.shape[0] * gray.shape[1])
    return {"scale": scale, "convex": convex, "edges": edges, "proposal": proposal, "area": area}


def verdict(a, quad_full):
    supports = [e["support"] for e in a["edges"]]
    offsets = [abs(e["offset"]) if e["offset"] is not None else 99 for e in a["edges"]]
    if not a["convex"]:
        return "human_decision", "non-convex quadrilateral", None
    if min(supports) < CONFORM_SUPPORT:
        weak = [n for n, s in zip(EDGE_NAMES, supports) if s < CONFORM_SUPPORT]
        return "human_decision", f"weak edge evidence ({', '.join(weak)}): low contrast, occlusion or clutter", None
    shift = None
    if a["proposal"] is not None:
        shift = float(np.max(np.linalg.norm(a["proposal"] - np.asarray(quad_full, np.float32), axis=1)))
    if max(offsets) <= CONFORM_OFFSET:
        return "conform", "all four edges sit on a strong transition", shift
    if shift is not None and max(offsets) <= 12:
        return "correction_proposed", f"edge offset up to {max(offsets):.1f} px at 960 px width", shift
    return "human_decision", f"edges far from any transition ({max(offsets):.1f} px)", shift


def run(corpus=CORPUS, meta=META):
    manifest = json.loads((meta / "manifest-v2.json").read_text(encoding="utf-8"))
    sample = train_sample(manifest["frames"])
    tasks = {"DEV": 50, "VAL": 51, "TRAIN": 52}
    rows, detail = [], {}
    for r in manifest["frames"]:
        if r["split"] == "TRAIN" and r["positive"] and r["id"] not in sample:
            continue
        flag = r.get("prescreen", {}).get("action", "")
        row = dict.fromkeys(FIELDS, "")
        row.update({"id": r["id"], "split": r["split"], "task": tasks[r["split"]],
                    "kind": "positive" if r["positive"] else r["scenario_candidate"],
                    "dataset_flag": flag, "ai_note": r.get("prescreen", {}).get("note", "")})
        if r["positive"]:
            image = cv2.imread(str(Path(corpus) / r["image"]))
            quad = r["annotation"]["corners_tl_tr_br_bl"]
            a = analyse(image, quad)
            v, why, shift = verdict(a, quad)
            row.update({"ai_verdict": v, "ai_reason": why, "convex": a["convex"], "area_share": round(a["area"], 3),
                        "min_support": round(min(e["support"] for e in a["edges"]), 2),
                        "max_abs_offset_px": round(max(abs(e["offset"]) for e in a["edges"] if e["offset"] is not None), 1)})
            for n, e in zip(EDGE_NAMES, a["edges"]):
                row[f"{n}_offset"] = "" if e["offset"] is None else round(e["offset"], 1)
                row[f"{n}_support"] = round(e["support"], 2)
            if a["proposal"] is not None and v == "correction_proposed":
                row["proposed_points"] = ";".join(f"{x:.2f},{y:.2f}" for x, y in a["proposal"])
                row["proposal_max_corner_shift_px"] = round(shift, 1)
            detail[r["id"]] = {"proposal": None if a["proposal"] is None else a["proposal"].tolist()}
        else:
            row.update({"ai_verdict": "pending_visual", "ai_reason": "absence of a target document needs visual confirmation"})
        row["human_decision_required"] = "yes"
        rows.append(row)
    return rows, detail


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=META / "ai-prereview-geometry-v2.csv")
    args = parser.parse_args()
    rows, _ = run()
    with args.output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    counts = {}
    for r in rows:
        counts.setdefault((r["split"], r["ai_verdict"]), 0)
        counts[(r["split"], r["ai_verdict"])] += 1
    print(json.dumps({f"{k[0]}:{k[1]}": v for k, v in sorted(counts.items())}, indent=1))
