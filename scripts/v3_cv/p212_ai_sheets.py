"""Contact sheets for the AI pre-review: crops around each page with the CVAT quadrilateral (green)
and the geometric proposal (magenta, never applied). Negatives are shown whole."""

import argparse
import csv
import json
from pathlib import Path

import cv2
import numpy as np

from scripts.v3_cv.p212_public_v2 import CORPUS, META

CELL = (400, 300)


def cell(corpus, row, quad, proposal, label):
    image = cv2.imread(str(Path(corpus) / row["image"]))
    h, w = image.shape[:2]
    if quad is not None:
        pts = np.asarray(quad, np.float32)
        x0, y0 = pts.min(axis=0)
        x1, y1 = pts.max(axis=0)
        padx, pady = (x1 - x0) * 0.25 + 20, (y1 - y0) * 0.25 + 20
        x0, y0, x1, y1 = int(max(x0 - padx, 0)), int(max(y0 - pady, 0)), int(min(x1 + padx, w)), int(min(y1 + pady, h))
    else:
        x0, y0, x1, y1 = 0, 0, w, h
    crop = image[y0:y1, x0:x1]
    s = min(CELL[0] / crop.shape[1], CELL[1] / crop.shape[0])
    crop = cv2.resize(crop, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    for pts, colour in ((quad, (0, 255, 0)), (proposal, (255, 0, 255))):
        if pts is not None:
            p = ((np.asarray(pts, np.float32) - [x0, y0]) * s).astype(np.int32)
            cv2.polylines(crop, [p], True, colour, 1, cv2.LINE_AA)
    canvas = np.full((CELL[1] + 16, CELL[0], 3), 30, np.uint8)
    canvas[16:16 + crop.shape[0], :crop.shape[1]] = crop
    cv2.putText(canvas, label, (3, 12), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (255, 255, 255), 1, cv2.LINE_AA)
    return canvas


def sheets(ids, output_prefix, per_sheet=12, corpus=CORPUS, meta=META, proposals=None):
    manifest = {r["id"]: r for r in json.loads((meta / "manifest-v2.json").read_text(encoding="utf-8"))["frames"]}
    written = []
    for n in range(0, len(ids), per_sheet):
        batch = ids[n:n + per_sheet]
        cells = []
        for i, id_ in enumerate(batch):
            r = manifest[id_]
            quad = r["annotation"]["corners_tl_tr_br_bl"] if r["positive"] else None
            prop = (proposals or {}).get(id_)
            cells.append(cell(corpus, r, quad, prop, f"{n + i}:{id_[-26:]}"))
        while len(cells) % 4:
            cells.append(np.zeros_like(cells[0]))
        grid = np.vstack([np.hstack(cells[j:j + 4]) for j in range(0, len(cells), 4)])
        path = Path(f"{output_prefix}_{n // per_sheet:02}.jpg")
        cv2.imwrite(str(path), grid, [cv2.IMWRITE_JPEG_QUALITY, 85])
        written.append(str(path))
    return written


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=META / "ai-prereview-geometry-v2.csv")
    parser.add_argument("--split")
    parser.add_argument("--kind", choices=("positive", "negative"), required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--per-sheet", type=int, default=12)
    parser.add_argument("--limit", type=int)
    a = parser.parse_args()
    rows = [r for r in csv.DictReader(a.csv.open(encoding="utf-8"))
            if (not a.split or r["split"] == a.split) and ((r["kind"] == "positive") == (a.kind == "positive"))]
    if a.limit:
        rows = rows[:a.limit]
    props = {r["id"]: [tuple(map(float, p.split(","))) for p in r["proposed_points"].split(";")] for r in rows if r["proposed_points"]}
    print(json.dumps({"ids": [r["id"] for r in rows], "sheets": sheets([r["id"] for r in rows], a.out, a.per_sheet, proposals=props)}))
