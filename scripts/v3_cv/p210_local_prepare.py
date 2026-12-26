"""Restore and verify P2.10 input, partial checkpoints and DEV fix without ML dependencies."""

import argparse
import hashlib
import json
from pathlib import Path
import zipfile


EXPECTED_INPUT = "5362792311f2832d11cdd0d4a7565689d39965c966cd52bf3c79c873f2f00ee2"
EXPECTED_PATCH = "6ad26b8d7984831f812b5b4e164b0d26ddfefb2e98b2a6ab2ad7577a6bb62c6a"


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def check_archive(archive):
    for name in archive.namelist():
        parts = Path(name).parts
        if name.startswith("/") or ".." in parts or ":" in name:
            raise ValueError(f"Chemin ZIP invalide : {name}")
    damaged = archive.testzip()
    if damaged is not None:
        raise ValueError(f"Entrée ZIP corrompue : {damaged}")


def checked_files(root, checks_path):
    checks = json.loads(checks_path.read_text(encoding="utf-8"))
    for name, expected in checks.items():
        path = root / name
        if not path.is_file() or sha(path) != expected:
            raise ValueError(f"Empreinte différente : {name}")
    return len(checks)


def prepare(original, backup, patch, destination):
    original, backup, patch, destination = map(Path, (original, backup, patch, destination))
    if destination.exists():
        raise FileExistsError(destination)
    hashes = dict(input=sha(original), backup=sha(backup), patch=sha(patch))
    if hashes["input"] != EXPECTED_INPUT or hashes["patch"] != EXPECTED_PATCH:
        raise ValueError("Archive P2.10 ou correctif différent")
    destination.mkdir(parents=True)
    with zipfile.ZipFile(original) as archive:
        check_archive(archive)
        archive.extractall(destination)
    root = destination / "p210"
    original_count = checked_files(destination, root / "SHA256.json")
    results = destination / "P210-results"
    results.mkdir()
    with zipfile.ZipFile(backup) as archive:
        check_archive(archive)
        if not any(name.endswith("training/selection.json") for name in archive.namelist()):
            raise ValueError("Sélection TRAIN absente de la sauvegarde")
        archive.extractall(results)
    if not (results / "training/selection.json").is_file():
        raise ValueError("Structure de sauvegarde inattendue")
    with zipfile.ZipFile(patch) as archive:
        check_archive(archive)
        archive.extractall(destination)
    patch_count = checked_files(destination, root / "SHA256-patch.json")
    config = json.loads((root / "scripts/v3_cv/p210_config.json").read_text(encoding="utf-8"))
    if json.loads((results / "config.json").read_text(encoding="utf-8")) != config:
        raise ValueError("Configuration de la sauvegarde différente")
    selection = json.loads((results / "training/selection.json").read_text(encoding="utf-8"))
    selected = results / "training" / selection["selected_checkpoint"]
    checkpoint = results / "unet-p210.pt"
    if not selected.is_file() or not checkpoint.is_file() or sha(selected) != sha(checkpoint):
        raise ValueError("Checkpoint sauvegardé différent de la sélection")
    summary = dict(archives_sha256=hashes, original_files_verified=original_count,
                   patch_files_verified=patch_count, selected_checkpoint_sha256=sha(checkpoint),
                   selection=selection, config=config, output=str(destination))
    (destination / "local-prepare.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("original", "backup", "patch", "destination"):
        parser.add_argument(name, type=Path)
    print(json.dumps(prepare(**vars(parser.parse_args())), indent=2))
