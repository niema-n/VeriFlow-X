"""Build and verify a self-contained P2.8 input ZIP without reading TEST."""

import argparse
import hashlib
import json
from pathlib import Path
import zipfile

SCRIPTS = ("__init__.py", "baseline.py", "video.py", "synthetic.py", "p25.py", "unet.py",
           "training.py", "compare.py", "export_onnx.py", "p28_pilot.py", "p28_bundle.py",
           "p28_config.json", "P27_Colab_UNet_MobileSmall.ipynb", "P28_Colab_pilot.ipynb")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def partition(source_id):
    # Same deterministic split as synthetic.py; packaging needs no CV libraries.
    bucket = int(hashlib.sha256(source_id.encode()).hexdigest()[:8], 16) % 10
    return "TRAIN" if bucket < 7 else "DEV" if bucket < 9 else "TEST"


def checked(root, filename, expected):
    path = root / filename
    if path.name != filename or not path.is_file():
        raise ValueError(f"Fichier absent ou chemin invalide : {filename}")
    data = path.read_bytes()
    if sha(data) != expected:
        raise ValueError(f"Empreinte invalide : {filename}")
    return data


def bundle(train_root, dev_root, destination, scripts_root=None):
    train_root, dev_root, destination = map(Path, (train_root, dev_root, destination))
    scripts_root = Path(scripts_root) if scripts_root else Path(__file__).parent
    train_manifest = json.loads((train_root / "manifest.json").read_bytes())
    dev_manifest = json.loads((dev_root / "manifest.json").read_bytes())
    train_sources = {row["source_id"] for row in train_manifest}
    dev_sources = {row["source_id"] for row in dev_manifest}
    if train_sources & dev_sources or not train_sources or not dev_sources:
        raise ValueError("Fuite ou partition vide")
    if any(row["split"] != "TRAIN" or partition(row["source_id"]) != "TRAIN" for row in train_manifest):
        raise ValueError("Partition TRAIN invalide")
    if any(row["split"] != "DEV" or partition(row["source_id"]) != "DEV" for row in dev_manifest):
        raise ValueError("Partition DEV invalide")
    files = {}
    for row in train_manifest:
        for name in ("image", "mask"):
            key = f"pilot/train/{row[name]}"
            files[key] = checked(train_root, row[name], row[name + "_sha256"])
    for row in dev_manifest:
        files[f"pilot/dev/{row['video']}"] = checked(dev_root, row["video"], row["video_sha256"])
    for root, label in ((train_root, "train"), (dev_root, "dev")):
        files[f"pilot/{label}/manifest.json"] = (root / "manifest.json").read_bytes()
    files["pilot/dev/evaluation.json"] = (dev_root / "evaluation.json").read_bytes()
    for name in SCRIPTS:
        path = scripts_root / name
        files[f"pilot/scripts/v3_cv/{name}"] = path.read_bytes() if path.is_file() else b""
    if not all(files[f"pilot/scripts/v3_cv/{name}"] for name in SCRIPTS if name != "__init__.py"):
        raise ValueError("Script du pilote absent")
    files["pilot/scripts/__init__.py"] = b""
    checks = {name: sha(data) for name, data in sorted(files.items())}
    files["pilot/SHA256.json"] = json.dumps(checks, indent=2).encode()
    if destination.exists():
        raise FileExistsError(destination)
    with zipfile.ZipFile(destination, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=5,
                         allowZip64=True) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    with zipfile.ZipFile(destination) as archive:
        for name, expected in checks.items():
            if sha(archive.read(name)) != expected:
                raise ValueError(f"ZIP corrompu : {name}")
    summary = dict(zip=str(destination), zip_sha256=sha(destination.read_bytes()), files=len(files),
                   train_frames=len(train_manifest), train_sources=len(train_sources),
                   dev_videos=len(dev_manifest), dev_frames=sum(len(item["frames"]) for item in dev_manifest),
                   train_manifest_sha256=sha(files["pilot/train/manifest.json"]),
                   dev_manifest_sha256=sha(files["pilot/dev/manifest.json"]))
    destination.with_suffix(".json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("train_root", type=Path)
    parser.add_argument("dev_root", type=Path)
    parser.add_argument("destination", type=Path)
    print(json.dumps(bundle(**vars(parser.parse_args())), indent=2))
