"""Build the self-contained P2.10 Colab ZIP on Windows Desktop without reading TEST."""

import argparse
import hashlib
import json
from pathlib import Path
import zipfile


SCRIPTS = (
    "__init__.py", "baseline.py", "video.py", "synthetic.py", "p25.py", "p29_data.py",
    "p29_hybrid.py", "unet.py", "training.py", "compare.py", "export_onnx.py",
    "p28_pilot.py", "p210_train.py", "p210_compare.py", "p210_run.py", "p210_bundle.py",
    "p210_config.json", "P28_Colab_pilot.ipynb", "P210_Colab_UNet.ipynb",
)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def partition(source_id):
    bucket = int(hashlib.sha256(source_id.encode()).hexdigest()[:8], 16) % 10
    return "TRAIN" if bucket < 7 else "DEV" if bucket < 9 else "TEST"


def bundle(old_train, new_train, old_dev, new_dev, p28_checkpoint, destination, scripts_root=None):
    roots = [Path(path) for path in (old_train, new_train, old_dev, new_dev)]
    p28_checkpoint, destination = Path(p28_checkpoint), Path(destination)
    scripts_root = Path(scripts_root) if scripts_root else Path(__file__).parent
    if destination.exists():
        raise FileExistsError(destination)
    manifests = [json.loads((root / "manifest.json").read_text(encoding="utf-8")) for root in roots]
    groups = [{row["source_id"] for row in rows} for rows in manifests]
    if any(groups[i] & groups[j] for i in range(4) for j in range(i + 1, 4)):
        raise ValueError("Fuite entre partitions")
    if any(row["split"] != split or partition(row["source_id"]) != split
           for rows, split in zip(manifests, ("TRAIN", "TRAIN", "DEV", "DEV")) for row in rows):
        raise ValueError("Partition invalide")
    merged = manifests[0] + manifests[1]
    if len(merged) != 1360 or len(groups[0] | groups[1]) != 170 or len(manifests[2]) != 27 or len(manifests[3]) != 39:
        raise ValueError("Volume de corpus inattendu")
    if len({row["image"] for row in merged}) != len(merged) or len({row["mask"] for row in merged}) != len(merged):
        raise ValueError("Collision de noms TRAIN")
    if sha(p28_checkpoint) != "f88986f4792afde5124ddc108b3d42dfcefc5b209f5f017363e6d93fe95038a4":
        raise ValueError("Checkpoint P2.8 différent")
    entries = {}
    for root, rows in zip(roots[:2], manifests[:2]):
        for row in rows:
            for field in ("image", "mask"):
                name = row[field]
                path = root / name
                if path.name != name or sha(path) != row[field + "_sha256"]:
                    raise ValueError("Paire TRAIN corrompue")
                entries[f"p210/train/{name}"] = path
    for root, rows, label in zip(roots[2:], manifests[2:], ("dev_historical", "dev_new")):
        for row in rows:
            name = row["video"]
            path = root / name
            if path.name != name or sha(path) != row["video_sha256"]:
                raise ValueError("Vidéo DEV corrompue")
            entries[f"p210/{label}/{name}"] = path
        entries[f"p210/{label}/manifest.json"] = root / "manifest.json"
    entries["p210/dev_historical/evaluation.json"] = roots[2] / "evaluation.json"
    entries["p210/reference/p28-best.pt"] = p28_checkpoint
    for name in SCRIPTS:
        path = scripts_root / name
        if not path.is_file() and name != "__init__.py":
            raise FileNotFoundError(path)
        if path.is_file():
            entries[f"p210/scripts/v3_cv/{name}"] = path
    merged_bytes = json.dumps(merged, indent=2).encode("utf-8")
    old_hashes = {label:sha(root / "manifest.json") for label, root in zip(
        ("train_p26", "train_p29", "dev_p25", "dev_p29"), roots)}
    checks = {name: sha(path) for name, path in entries.items()}
    checks["p210/train/manifest.json"] = hashlib.sha256(merged_bytes).hexdigest()
    checks["p210/scripts/__init__.py"] = hashlib.sha256(b"").hexdigest()
    checks["p210/scripts/v3_cv/__init__.py"] = hashlib.sha256(b"").hexdigest()
    checks_bytes = json.dumps(checks, indent=2).encode("utf-8")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=5, allowZip64=True) as out:
        for name, path in entries.items():
            out.write(path, name)
        out.writestr("p210/train/manifest.json", merged_bytes)
        out.writestr("p210/scripts/__init__.py", b"")
        if "p210/scripts/v3_cv/__init__.py" not in entries:
            out.writestr("p210/scripts/v3_cv/__init__.py", b"")
        out.writestr("p210/SHA256.json", checks_bytes)
        out.writestr("p210/source-manifests.json", json.dumps(old_hashes, indent=2).encode())
    with zipfile.ZipFile(destination) as archive:
        if any(hashlib.sha256(archive.read(name)).hexdigest() != digest for name, digest in checks.items()):
            raise ValueError("Archive d'entrée corrompue")
    summary = dict(zip=str(destination), zip_sha256=sha(destination), bytes=destination.stat().st_size,
                   files=len(checks) + 2, train_pairs=len(merged), train_sources=len(groups[0] | groups[1]),
                   historical_dev_frames=sum(len(row["frames"]) for row in manifests[2]),
                   new_dev_frames=sum(len(row["frames"]) for row in manifests[3]),
                   merged_train_manifest_sha256=hashlib.sha256(merged_bytes).hexdigest(),
                   source_manifests=old_hashes, p28_checkpoint_sha256=sha(p28_checkpoint))
    destination.with_suffix(".json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("old_train", "new_train", "old_dev", "new_dev", "p28_checkpoint", "destination"):
        parser.add_argument(name, type=Path)
    print(json.dumps(bundle(**vars(parser.parse_args())), indent=2))
