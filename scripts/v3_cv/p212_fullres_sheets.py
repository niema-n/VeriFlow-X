"""Native-resolution crops (no downscale) around the page, quadrilateral drawn with a 1 px line.
Used for the residual ambiguous cases after the AI pre-review. Evidence only, never a decision."""

import argparse
import csv
import json
from pathlib import Path

import cv2
import numpy as np

from scripts.v3_cv.p212_public_v2 import CORPUS, META


def crop(corpus, row, extra=None, pad=45, zoom=1.0, draw=True):
    image = cv2.imread(str(Path(corpus) / row["image"]))
    h, w = image.shape[:2]
    if row["positive"]:
        quad = np.asarray(row["annotation"]["corners_tl_tr_br_bl"], np.float32)
        x0, y0 = np.maximum(quad.min(axis=0) - pad, 0).astype(int)
        x1, y1 = np.minimum(quad.max(axis=0) + pad, [w, h]).astype(int)
    else:
        quad, (x0, y0, x1, y1) = None, (0, 0, w, h)
    out = image[y0:y1, x0:x1].copy()
    if zoom != 1.0:
        out = cv2.resize(out, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    if draw:
        for pts, colour in ((quad, (0, 255, 0)), (extra, (255, 0, 255))):
            if pts is not None:
                p = ((np.asarray(pts, np.float32) - [x0, y0]) * zoom).astype(np.int32)
                cv2.polylines(out, [p], True, colour, 1, cv2.LINE_AA)
    return out, (x0, y0, zoom)


def sheet(ids, prefix, per=3, **kw):
    manifest = {r["id"]: r for r in json.loads((META / "manifest-v2.json").read_text(encoding="utf-8"))["frames"]}
    props = {r["id"]: [tuple(map(float, p.split(","))) for p in r["proposed_points"].split(";")]
             for r in csv.DictReader((META / "ai-prereview-v2.csv").open(encoding="utf-8")) if r["proposed_points"]}
    paths = []
    for n in range(0, len(ids), per):
        crops = []
        for i, id_ in enumerate(ids[n:n + per]):
            c, _ = crop(CORPUS, manifest[id_], props.get(id_), **kw)
            cv2.putText(c, f"{n + i}:{id_[9:]}", (4, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 255), 1, cv2.LINE_AA)
            crops.append(c)
        height = max(c.shape[0] for c in crops)
        row = [cv2.copyMakeBorder(c, 0, height - c.shape[0], 0, 4, cv2.BORDER_CONSTANT, value=(30, 30, 30)) for c in crops]
        p = f"{prefix}_{n // per:02}.jpg"
        cv2.imwrite(p, np.hstack(row), [cv2.IMWRITE_JPEG_QUALITY, 92])
        paths.append(p)
    return paths


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", required=True)
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--out", required=True)
    ap.add_argument("--per", type=int, default=3)
    a = ap.parse_args()
    ids = a.ids or [r["id"] for r in csv.DictReader((META / "ai-prereview-v2.csv").open(encoding="utf-8"))
                    if r["split"] == a.split and r["kind"] == "positive"]
    print(json.dumps({"ids": ids, "sheets": sheet(ids, a.out, a.per)}))


def edge_tiles(row, corpus=CORPUS, half=70, zoom=2.5, positions=(0.3, 0.7), extra=None):
    """For each quad edge, tiles centred on the edge at 30% and 70% of its length (x2.5): 8 tiles per image,
    quad edge in green. Evidence for a human eye on one edge at a time."""
    image = cv2.imread(str(Path(corpus) / row["image"]))
    quad = np.asarray(row["annotation"]["corners_tl_tr_br_bl"], np.float32)
    names = ("top", "right", "bottom", "left")
    rows = []
    for i in range(4):
        p0, p1 = quad[i], quad[(i + 1) % 4]
        tiles = []
        for t in positions:
            c = p0 + (p1 - p0) * t
            x0, y0 = int(max(c[0] - half, 0)), int(max(c[1] - half, 0))
            x1, y1 = int(min(c[0] + half, image.shape[1])), int(min(c[1] + half, image.shape[0]))
            tile = cv2.resize(image[y0:y1, x0:x1], None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
            for pts, colour in ((quad, (0, 255, 0)), (extra, (255, 0, 255))):
                if pts is not None:
                    q = ((np.asarray(pts, np.float32) - [x0, y0]) * zoom).astype(np.int32)
                    cv2.polylines(tile, [q], True, colour, 1, cv2.LINE_AA)
            canvas = np.full((int(2 * half * zoom), int(2 * half * zoom), 3), 30, np.uint8)
            canvas[:tile.shape[0], :tile.shape[1]] = tile
            cv2.putText(canvas, f"{names[i]} {int(t * 100)}%", (4, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1, cv2.LINE_AA)
            tiles.append(canvas)
        rows.append(np.hstack(tiles))
    return np.vstack([np.hstack([rows[0], rows[1]]), np.hstack([rows[2], rows[3]])])
