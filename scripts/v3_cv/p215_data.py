"""P2.15 data preparation: the real cluttered background (background05) comes from the 24 TRAIN/VAL documents
whose videos P2.12 discarded as off-diagonal pairs; the 6 DEV documents are never read (DEV is sealed and was scored
once in P2.14). Also: leave-one-background-out folds, a rectangular-distractor bank, and the distractor augmentation.

Everything here is preparation: it extracts frames from the archive that is already on disk (no download) and
builds manifests; it never trains."""

import json
import os
from pathlib import Path

import cv2
import numpy as np

from scripts.v3_cv.p213_data import P213Dataset, doc_rank, public_items

BACKGROUNDS = ("background01", "background02", "background03", "background04", "background05")
LOCAL = Path(os.environ.get("LOCALAPPDATA", ".")) / "VeriFlowX-P212-public"
SEED = "P212-public-proxy-v2-2026-12-21"  # same seed as protocol-v2.1: frame choice stays comparable


# ----------------------------------------------------------------------------- extraction + manifest
def needed_pairs(plan):
    """Videos of the 24 TRAIN/VAL documents not yet extracted (background-crossed pairs). DEV documents: never."""
    doc_split, bg_split = plan["doc_split"], plan["bg_split"]
    members = json.loads((LOCAL / "smartdoc-full" / "inventory-members.json").read_text(encoding="utf-8"))["members"]
    import re
    out = []
    for m in members:
        if m["name"].endswith(".avi"):
            bg, doc = re.search(r"(background\d+)/", m["name"])[1], re.search(r"/([a-z]+\d+)\.avi", m["name"])[1]
            if doc_split[doc] in ("TRAIN", "VAL") and bg_split[bg] != doc_split[doc]:
                out.append((bg, doc))
    assert len(out) == 60 and not any(doc_split[d] == "DEV" for _, d in out)
    return sorted(out)


def build_extra_rows(extract_dir, corpus, plan, base_rows):
    """Frames for the new pairs with the frozen protocol-v2.1 selection; per-document de-duplication is seeded with the
    frames already kept, so earlier selections never change."""
    from scripts.v3_cv import p212_public_v2 as v2
    extract_dir, corpus = Path(extract_dir), Path(corpus)
    names = [p.relative_to(extract_dir).as_posix() for p in extract_dir.rglob("*") if p.is_file()]
    pairs = v2.layout(names)
    hashes = {}
    for r in base_rows:
        if r["positive"] and "dhash256" in r:
            hashes.setdefault(r["document"], []).append(int(r["dhash256"], 16))
    (corpus / "frames").mkdir(parents=True, exist_ok=True)
    (corpus / "page_masks").mkdir(exist_ok=True)
    rows = []
    for bg, doc in sorted(pairs, key=lambda p: v2.doc_rank(p[1] + p[0])):
        item = pairs[(bg, doc)]
        seen = hashes.setdefault(doc, [])
        chosen, (w, h, count, n_valid) = v2.process_video(extract_dir / item["video"], v2.read_gt(extract_dir / item["gt"]), seen)
        for c in chosen:
            seen.append(c["dhash"])
            stem = f"smartdoc_{doc}_{bg}_{c['index']:04}"
            quad = c["gt"]["quad"]
            cv2.imwrite(str(corpus / "frames" / f"{stem}.png"), c["image"])
            cv2.imwrite(str(corpus / "page_masks" / f"{stem}.png"), v2.rasterize(quad, h, w))
            rows.append({"id": stem, "dataset": "SmartDoc2015Challenge1_full", "positive": True, "document_kind": v2.DOC_RE.match(doc)["kind"],
                         "source_id": f"smartdoc_{doc}", "document": f"smartdoc_{doc}", "session_id": f"smartdoc_{doc}_{bg}",
                         "provenance_group": f"smartdoc_{doc}", "background": bg, "split": plan["doc_split"][doc],
                         "image": f"frames/{stem}.png", "image_sha256": v2.sha_file(corpus / "frames" / f"{stem}.png"),
                         "mask": f"page_masks/{stem}.png", "mask_sha256": v2.sha_file(corpus / "page_masks" / f"{stem}.png"),
                         "width": w, "height": h, "video": item["video"], "frame_index_1_based": c["index"], "temporal_bin": c["bin"],
                         "dhash256": f"{c['dhash']:064x}", "annotation": {"type": "source_quadrilateral", "corners_tl_tr_br_bl": quad},
                         "license": "CC-BY-4.0", "origin": "p215_off_diagonal_pair"})
    return rows


# ----------------------------------------------------------------------------- folds
def fold_items(items, held_background=None):
    """Leave-one-background-out. Training = TRAIN documents on the other backgrounds (+ negatives and synthetic replay);
    report = VAL documents on the held-out background. Documents AND background are disjoint between the two.
    held_background=None gives the final split: train on all five backgrounds, report on VAL documents on all five."""
    train = [i for i in items if i["split"] == "TRAIN" and (i["positive"] is False or held_background is None or i["background"] != held_background)]
    report = [i for i in items if i["split"] == "VAL" and (not i["positive"] or held_background is None or i["background"] == held_background)]
    if held_background is not None:
        assert not {i["document"] for i in train if i["positive"]} & {i["document"] for i in report if i["positive"]}
        assert all(i["background"] != held_background for i in train if i["positive"])
    return train, report


# ----------------------------------------------------------------------------- distractors
def build_distractor_bank(manifest_rows, corpus, destination, max_objects=40):
    """Cut rectangular-ish objects (books, boxes, tablets, laptops) out of TRAIN-split Open Images negatives with their
    source object masks. Only TRAIN authors; VAL/DEV authors and excluded images never enter."""
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    out = []
    for r in manifest_rows:
        if r["positive"] or r["split"] != "TRAIN":
            continue
        image = cv2.imread(str(Path(corpus) / r["image"]))
        mask = cv2.imread(str(Path(corpus) / r["object_mask"]), cv2.IMREAD_GRAYSCALE)
        ys, xs = np.nonzero(mask)
        if len(xs) < 2000:
            continue
        x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
        crop, alpha = image[y0:y1, x0:x1], mask[y0:y1, x0:x1]
        if min(crop.shape[:2]) < 40 or crop.shape[0] * crop.shape[1] < 0.15 * image.shape[0] * image.shape[1] * 0.2:
            continue
        name = f"{r['id']}.png"
        cv2.imwrite(str(destination / name), np.dstack([crop, alpha]))
        out.append({"file": name, "source": r["id"], "author_group": r["provenance_group"], "family": r["scenario_candidate"]})
        if len(out) >= max_objects:
            break
    (destination / "bank.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


def paste_distractors(image, mask, bank, rng):
    """Paste 1-3 rectangular objects around the page, never on it; mask unchanged. Teaches the model that books,
    boxes, tablets and screens next to the page are background (the historical negative_distractor failure)."""
    if not bank:
        return image
    out = image.copy()
    h, w = image.shape[:2]
    page = mask > 127
    keep_out = cv2.dilate(page.astype(np.uint8), np.ones((15, 15), np.uint8)) > 0  # feathering bleeds a few px
    ys, xs = np.nonzero(page)
    page_h = (ys.max() - ys.min()) if len(ys) else h // 3
    for _ in range(int(rng.integers(1, 4))):
        obj = bank[int(rng.integers(0, len(bank)))]
        scale = float(rng.uniform(.3, 1.1)) * page_h / max(obj.shape[0], 1)
        o = cv2.resize(obj, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
        angle = float(rng.uniform(-25, 25))
        mat = cv2.getRotationMatrix2D((o.shape[1] / 2, o.shape[0] / 2), angle, 1)
        o = cv2.warpAffine(o, mat, (o.shape[1], o.shape[0]), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0, 0))
        if o.shape[0] >= h - 4 or o.shape[1] >= w - 4:
            continue
        for _try in range(12):
            x, y = int(rng.integers(0, w - o.shape[1])), int(rng.integers(0, h - o.shape[0]))
            region = keep_out[y:y + o.shape[0], x:x + o.shape[1]]
            if not (region & (o[..., 3] > 127)).any():
                a = cv2.GaussianBlur(o[..., 3].astype(np.float32), (0, 0), 1.5)[..., None] / 255.0
                out[y:y + o.shape[0], x:x + o.shape[1]] = (out[y:y + o.shape[0], x:x + o.shape[1]] * (1 - a) + o[..., :3] * a).astype(np.uint8)
                break
    return out


class P215Dataset(P213Dataset):
    """P213Dataset plus the distractor augmentation (level 'full_clutter')."""

    def __init__(self, items, level="base", seed=2615, bank=None, **kw):
        super().__init__(items, "full" if level == "full_clutter" else level, seed=seed, **kw)
        self.clutter = level == "full_clutter"
        self.bank = bank or []

    def augment(self, item, image, mask, rng):
        image, mask = super().augment(item, image, mask, rng)
        if self.clutter and item["positive"] and rng.random() < .5:
            image = paste_distractors(image, mask, self.bank, rng)
        return image, mask


def load_bank(package_root):
    root = Path(package_root) / "distractors"
    if not (root / "bank.json").exists():
        return []
    out = []
    for r in json.loads((root / "bank.json").read_text(encoding="utf-8")):
        out.append(cv2.imread(str(root / r["file"]), cv2.IMREAD_UNCHANGED))
    return out
