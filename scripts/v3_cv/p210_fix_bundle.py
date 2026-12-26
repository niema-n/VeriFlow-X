"""Package verified reference masks and evaluation-only P2.10 resume code."""

import argparse
import hashlib
import json
from pathlib import Path
import zipfile


ORIGINAL_SHA256 = "5362792311f2832d11cdd0d4a7565689d39965c966cd52bf3c79c873f2f00ee2"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def bundle(original_zip, masks_root, scripts_root, destination):
    original_zip, masks_root, scripts_root, destination = map(Path,
        (original_zip, masks_root, scripts_root, destination))
    if destination.exists() or sha(original_zip) != ORIGINAL_SHA256:
        raise ValueError("Archive d'entrée P2.10 absente, différente ou sortie déjà présente")
    records = json.loads((masks_root / "mask-files.json").read_text(encoding="utf-8"))
    if len(records) != 528:
        raise ValueError("Masques DEV incomplets")
    entries = {}
    for name, record in records.items():
        path = masks_root / name
        if not path.is_file() or sha(path) != record["png_sha256"]:
            raise ValueError(f"Masque de référence modifié : {name}")
        entries[f"p210/{name}"] = path
    for name in ("mask-files.json", "generation-env.json"):
        entries[f"p210/{name}"] = masks_root / name
    for name in ("p210_compare.py", "p210_finalize.py", "p210_resume.py", "P210_Colab_resume.ipynb"):
        path = scripts_root / name
        if not path.is_file():
            raise FileNotFoundError(path)
        entries[f"p210/scripts/v3_cv/{name}"] = path
    checks = {name: sha(path) for name, path in entries.items()}
    metadata = dict(original_input_zip_sha256=ORIGINAL_SHA256,
                    historical_dev_manifest_sha256="01d6efade8e805999cc6722524ffe3ffc61e763ca1d80cb5f6876a97de7942b2",
                    new_dev_manifest_sha256="d8ab11af8e0cb2a56013a3e040e86d254a76d8cc26ce2a3953fef40db64460a7",
                    masks=len(records), evaluation_only=True)
    with zipfile.ZipFile(destination, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=5) as out:
        for name, path in entries.items():
            out.write(path, name)
        out.writestr("p210/SHA256-patch.json", json.dumps(checks, indent=2).encode())
        out.writestr("p210/patch-meta.json", json.dumps(metadata, indent=2).encode())
    with zipfile.ZipFile(destination) as archive:
        if any(hashlib.sha256(archive.read(name)).hexdigest() != digest for name, digest in checks.items()):
            raise ValueError("Archive du correctif corrompue")
    summary = dict(zip=str(destination), sha256=sha(destination), bytes=destination.stat().st_size,
                   files=len(entries) + 2, masks=len(records), metadata=metadata)
    destination.with_suffix(".json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("original_zip", "masks_root", "scripts_root", "destination"):
        parser.add_argument(name, type=Path)
    print(json.dumps(bundle(**vars(parser.parse_args())), indent=2))
