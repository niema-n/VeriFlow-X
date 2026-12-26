"""P2.13 data: TRAIN-only loader for the public proxy v2 plus the synthetic replay set, geometry
pad_top_left 512, and domain-shift augmentations. DEV and TEST are unreachable by construction: the
loaders accept only TRAIN rows (and VAL rows for a clearly separated report set), honour the exclusion list,
check every hash, and give negatives an all-zero mask (the Open Images object masks are never targets)."""

import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

SIZE = 512
POSITIVE_SEMANTICS = "page extent including the occluded part (official SmartDoc quadrilateral)"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def doc_rank(seed, key):
    return hashlib.sha256(f"{seed}:{key}".encode()).hexdigest()


def pad_top_left(image, mask=None, size=SIZE, interpolation=cv2.INTER_AREA):
    """Long side -> size, black padding right/bottom. Identical to p212_preprocess_diagnostic.prepare."""
    h, w = image.shape[:2]
    s = size / max(h, w)
    sw, sh = round(w * s), round(h * s)
    out = np.zeros((size, size, 3), np.uint8)
    out[:sh, :sw] = cv2.resize(image, (sw, sh), interpolation=interpolation)
    if mask is None:
        return out, None, (0, 0, sw, sh)
    m = np.zeros((size, size), np.uint8)
    m[:sh, :sw] = cv2.resize(mask, (sw, sh), interpolation=cv2.INTER_NEAREST)
    return out, m, (0, 0, sw, sh)


# ------------------------------------------------------------------ item lists
def public_items(manifest_path, root, exclusions_path=None, splits=("TRAIN",)):
    """Rows of manifest-v2 for the allowed splits. 'DEV' and 'TEST' are refused, whatever the caller passes."""
    if set(splits) - {"TRAIN", "VAL"}:
        raise PermissionError(f"split not allowed in P2.13 training/report data: {sorted(set(splits) - {'TRAIN', 'VAL'})}")
    root = Path(root)
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    frames = manifest["frames"] if "frames" in manifest else manifest["rows"]
    gone = set()
    if exclusions_path:
        gone = {e["id"] for e in json.loads(Path(exclusions_path).read_text(encoding="utf-8"))["excluded"]}
    items = []
    for r in frames:
        if r["split"] == "DEV" or r["split"] not in splits or r["id"] in gone:
            continue
        image = root / r["image"]
        if sha(image) != r["image_sha256"]:
            raise ValueError(f"image hash mismatch: {r['id']}")
        if r["positive"] and sha(root / r["mask"]) != r["mask_sha256"]:
            raise ValueError(f"mask hash mismatch: {r['id']}")
        items.append({"id": r["id"], "domain": "public", "split": r["split"], "image": image,
                      "mask": root / r["mask"] if r["positive"] else None, "positive": r["positive"],
                      "source": r["source_id"], "group": r["provenance_group"],
                      "family": "positive" if r["positive"] else r["scenario_candidate"].split("_")[1],
                      "document": r["source_id"] if r["positive"] else None, "background": r.get("background")})
    if not items:
        raise ValueError("no item selected")
    return items


def partition(source_id):
    """Same rule as scripts.v3_cv.synthetic.partition (copied so the Colab package needs no other module)."""
    bucket = int(hashlib.sha256(source_id.encode()).hexdigest()[:8], 16) % 10
    return "TRAIN" if bucket < 7 else "DEV" if bucket < 9 else "TEST"


def synthetic_items(root, manifest_name="manifest.json"):
    root = Path(root)
    rows = json.loads((root / manifest_name).read_text(encoding="utf-8"))
    items = []
    for r in rows:
        if r["split"] != "TRAIN" or partition(r["source_id"]) != "TRAIN":
            raise PermissionError(f"non-TRAIN synthetic row refused: {r['source_id']}")
        if sha(root / r["image"]) != r["image_sha256"] or sha(root / r["mask"]) != r["mask_sha256"]:
            raise ValueError(f"synthetic hash mismatch: {r['image']}")
        sc = r["scenario"]
        items.append({"id": r["image"], "domain": "synthetic", "split": "TRAIN", "image": root / r["image"], "mask": root / r["mask"],
                      "positive": not sc.startswith("negative"), "source": r["source_id"], "group": r["source_id"],
                      "family": sc, "document": r["source_id"], "background": None})
    return items


def internal_split(items, seed="P213-internal-val-2026-12-22"):
    """Validation by source, never by adjacent frame: every 6th public document / negative group by SHA rank,
    every 5th synthetic source (the P2.10 rule)."""
    train, val = [], []
    public = [i for i in items if i["domain"] == "public"]
    docs = sorted({i["document"] for i in public if i["positive"]}, key=lambda d: doc_rank(seed, d))
    negs = sorted({i["group"] for i in public if not i["positive"]}, key=lambda g: doc_rank(seed, g))
    held = set(docs[::6]) | set(negs[::6])
    sources = sorted({i["source"] for i in items if i["domain"] == "synthetic"})
    held_syn = set(sources[::5])
    for i in items:
        is_val = (i["group"] in held or i["document"] in held) if i["domain"] == "public" else i["source"] in held_syn
        (val if is_val else train).append(i)
    return train, val


def synthetic_extent_mask(mask):
    """Synthetic occlusion masks cover the VISIBLE surface (solidity down to 0.6) while SmartDoc masks cover the
    page EXTENT. Converting to the convex hull aligns the synthetic positives with the extent semantics."""
    pts = cv2.findNonZero((mask > 127).astype(np.uint8))
    if pts is None:
        return mask
    out = np.zeros_like(mask)
    cv2.fillConvexPoly(out, cv2.convexHull(pts), 255)
    return out


# ------------------------------------------------------------------ augmentations
def _fill_canvas(image, rng, shape):
    """Background for zoom-out: median colour of the image border + low-frequency light + noise (never a mirror,
    which would invent extra pages)."""
    border = np.concatenate([image[:8].reshape(-1, 3), image[-8:].reshape(-1, 3), image[:, :8].reshape(-1, 3), image[:, -8:].reshape(-1, 3)])
    colour = np.median(border, axis=0)
    h, w = shape
    gx = np.linspace(-1, 1, w)[None, :, None] * rng.uniform(-12, 12)
    gy = np.linspace(-1, 1, h)[:, None, None] * rng.uniform(-12, 12)
    canvas = np.clip(colour[None, None, :] + gx + gy + rng.normal(0, 2.5, (h, w, 3)), 0, 255)
    return canvas.astype(np.uint8)


def affine(image, mask, rng, angle, scale, shift):
    h, w = image.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, scale)
    m[:, 2] += (shift[0] * w, shift[1] * h)
    canvas = _fill_canvas(image, rng, (h, w))
    warped = cv2.warpAffine(image, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    valid = cv2.warpAffine(np.full((h, w), 255, np.uint8), m, (w, h), flags=cv2.INTER_NEAREST, borderValue=0) > 0
    out = np.where(valid[..., None], warped, canvas)
    return out, cv2.warpAffine(mask, m, (w, h), flags=cv2.INTER_NEAREST, borderValue=0)


def photometric(image, rng, strong):
    img = image.astype(np.float32)
    img = img * rng.uniform(.8, 1.2) + rng.uniform(-15, 15)  # the P2.10 augmentation, kept in every arm
    if strong:
        if rng.random() < .5:  # low light
            img = img * rng.uniform(.35, .85)
        gamma = rng.uniform(.7, 1.5)
        img = 255 * (np.clip(img, 0, 255) / 255) ** gamma
        img = img * rng.uniform(.9, 1.1, 3)[None, None, :]  # colour temperature
        if rng.random() < .6:  # low page/background contrast (VAL median is 2.5 grey levels)
            mean = img.mean(axis=(0, 1), keepdims=True)
            img = mean + (img - mean) * rng.uniform(.45, 1.0)
        img = img + rng.normal(0, rng.uniform(0, 8), img.shape)
        if rng.random() < .35:  # motion blur
            k = int(rng.integers(5, 26))
            kernel = np.zeros((k, k), np.float32)
            kernel[k // 2, :] = 1.0 / k
            m = cv2.getRotationMatrix2D((k / 2 - .5, k / 2 - .5), float(rng.uniform(0, 180)), 1)
            kernel = cv2.warpAffine(kernel, m, (k, k))
            img = cv2.filter2D(img, -1, kernel / max(kernel.sum(), 1e-6))
    return np.clip(img, 0, 255).astype(np.uint8)


def blend_background(image, mask, rng):
    """White-on-white simulation: pull the pixels OUTSIDE the page toward the page's own mean colour so that the
    page/surround contrast drops from ~25 grey levels (SmartDoc TRAIN) toward the ~2.5 seen on VAL. Page content untouched."""
    inside = mask > 127
    if not inside.any():
        return image
    page = image[inside].reshape(-1, 3).mean(axis=0)
    soft = cv2.GaussianBlur(inside.astype(np.float32), (0, 0), 3.0)[..., None]
    beta = rng.uniform(.5, .95)
    target = image.astype(np.float32) * (1 - beta) + page[None, None, :] * beta
    return np.clip(image * soft + target * (1 - soft), 0, 255).astype(np.uint8)


def paste_occluders(image, mask, rng):
    """Draw pen-, fruit- and cable-like blobs over the page. The mask is NOT changed: extent semantics."""
    out = image.copy()
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return out
    for _ in range(int(rng.integers(1, 4))):
        cx, cy = int(rng.choice(xs)), int(rng.choice(ys))
        kind = rng.integers(0, 3)
        colour = [(20, 20, 20), (40, 120, 230), (60, 220, 200)][kind]
        if kind == 0:  # cable
            end = (int(cx + rng.integers(-300, 300)), int(cy + rng.integers(-120, 120)))
            cv2.line(out, (cx, cy), end, colour, int(rng.integers(6, 16)), cv2.LINE_AA)
        elif kind == 1:  # round object
            cv2.circle(out, (cx, cy), int(rng.integers(25, 60)), colour, -1, cv2.LINE_AA)
        else:  # marker
            angle = rng.uniform(0, 180)
            box = cv2.boxPoints(((cx, cy), (int(rng.integers(120, 240)), int(rng.integers(22, 40))), angle))
            cv2.fillConvexPoly(out, box.astype(np.int32), colour, cv2.LINE_AA)
    return out


class P213Dataset:
    """Items -> (3x512x512 float tensor, 1x512x512 mask). Deterministic per (seed, epoch, index)."""

    def __init__(self, items, level="base", seed=2613, positive_extent_for_synthetic=True, train=True, size=SIZE):
        if level not in ("none", "base", "full"):
            raise ValueError(level)
        self.items, self.level, self.seed, self.train, self.size = items, level, seed, train, size
        self.extent = positive_extent_for_synthetic
        self.epoch = 0

    def set_epoch(self, epoch):
        self.epoch = epoch

    def __len__(self):
        return len(self.items)

    def load(self, item):
        image = cv2.imread(str(item["image"]), cv2.IMREAD_COLOR)
        if item["mask"] is None:
            mask = np.zeros(image.shape[:2], np.uint8)
        else:
            mask = cv2.imread(str(item["mask"]), cv2.IMREAD_GRAYSCALE)
            if image is None or mask is None or image.shape[:2] != mask.shape:
                raise ValueError(f"bad pair: {item['id']}")
            if item["domain"] == "synthetic" and self.extent:
                mask = synthetic_extent_mask(mask)
        return image, (mask > 127).astype(np.uint8) * 255

    def augment(self, item, image, mask, rng):
        full = self.level == "full"
        if rng.random() < .5:
            image, mask = cv2.flip(image, 1), cv2.flip(mask, 1)
        angle, scale, shift = rng.uniform(-12, 12), 1.0, (0.0, 0.0)
        if full and item["positive"]:
            if item["domain"] == "synthetic" and rng.random() < .6:      # zoom-out: page share 38% -> about 8-25%
                scale, shift = rng.uniform(.45, .8), (rng.uniform(-.12, .12), rng.uniform(-.12, .12))
            elif item["domain"] == "public" and rng.random() < .3:       # zoom-in: widen the 5-40% range
                scale = rng.uniform(1.2, 1.7)
        image, mask = affine(image, mask, rng, angle, scale, shift)
        if full and item["positive"] and rng.random() < .35:
            image = blend_background(image, mask, rng)
        if full and item["positive"] and rng.random() < .4:
            image = paste_occluders(image, mask, rng)
        return photometric(image, rng, strong=full), mask

    def __getitem__(self, index):
        import torch
        item = self.items[index]
        image, mask = self.load(item)
        if self.train and self.level != "none":
            rng = np.random.default_rng([self.seed, self.epoch, index])
            image, mask = self.augment(item, image, mask, rng)
        padded, pmask, _ = pad_top_left(image, mask, self.size)
        rgb = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB)
        return (torch.from_numpy(rgb.copy()).permute(2, 0, 1).float() / 255,
                torch.from_numpy((pmask > 127).copy()).unsqueeze(0).float())
