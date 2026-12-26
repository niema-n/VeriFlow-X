"""Materialize frozen DEV masks in their source environment for portable evaluation."""

import argparse
import hashlib
import json
from pathlib import Path
import platform

import cv2
import numpy as np

from scripts.v3_cv.p25 import render as render_old
from scripts.v3_cv.p29_data import render as render_new


FROZEN = {
    "historical": "01d6efade8e805999cc6722524ffe3ffc61e763ca1d80cb5f6876a97de7942b2",
    "new": "d8ab11af8e0cb2a56013a3e040e86d254a76d8cc26ce2a3953fef40db64460a7",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def materialize(old_dev, new_dev, destination):
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    destination.mkdir(parents=True)
    records = {}
    for corpus, root, render in (("historical", Path(old_dev), render_old),
                                 ("new", Path(new_dev), render_new)):
        raw_manifest = (root / "manifest.json").read_bytes()
        if sha(raw_manifest) != FROZEN[corpus]:
            raise ValueError(f"Manifeste DEV {corpus} modifié")
        rows = json.loads(raw_manifest)
        masks_root = destination / ("dev_historical" if corpus == "historical" else "dev_new") / "masks"
        masks_root.mkdir(parents=True)
        count = 0
        for item in rows:
            for label in item["frames"]:
                _, mask, corners = render(item["source_id"], item["scenario"], label["index"])
                if mask.dtype != np.uint8 or sha(mask.tobytes()) != label["mask_sha256"]:
                    raise ValueError(f"Masque source différent : {corpus}/{item['source_id']}/{label['index']}")
                if (corners is None) != (label["corners"] is None):
                    raise ValueError("Coins source incohérents")
                path = masks_root / f"{item['source_id']}-{label['index']:02}.png"
                if not cv2.imwrite(str(path), mask):
                    raise OSError(path)
                restored = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
                if restored is None or sha(restored.tobytes()) != label["mask_sha256"]:
                    raise ValueError(f"Encodage PNG non fidèle : {path.name}")
                records[str(path.relative_to(destination)).replace("\\", "/")] = dict(
                    png_sha256=sha(path.read_bytes()), raw_mask_sha256=label["mask_sha256"])
                count += 1
        if count != (216 if corpus == "historical" else 312):
            raise ValueError("Nombre de masques inattendu")
    (destination / "generation-env.json").write_text(json.dumps(dict(
        python=platform.python_version(), opencv=cv2.__version__, numpy=np.__version__,
        source_manifest_sha256=FROZEN, masks=len(records)), indent=2), encoding="utf-8")
    (destination / "mask-files.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
    return dict(masks=len(records), environment=json.loads((destination / "generation-env.json").read_text()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("old_dev", "new_dev", "destination"):
        parser.add_argument(name, type=Path)
    print(json.dumps(materialize(**vars(parser.parse_args())), indent=2))
