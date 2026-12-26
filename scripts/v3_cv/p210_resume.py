"""Resume P2.10 after training: DEV comparison, ONNX export and final archive only."""

import argparse
import hashlib
import json
from pathlib import Path
import platform
import shutil

import cv2
import numpy as np
import torch

from scripts.v3_cv.export_onnx import export, benchmark
from scripts.v3_cv.p210_compare import compare
from scripts.v3_cv.p210_finalize import package, parity


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify_patch(root):
    records = json.loads((root / "mask-files.json").read_text(encoding="utf-8"))
    if len(records) != 528:
        raise ValueError("Nombre de masques de référence incomplet")
    sources = json.loads((root / "source-manifests.json").read_text(encoding="utf-8"))
    if (sha(root / "dev_historical/manifest.json") != sources["dev_p25"] or
            sha(root / "dev_new/manifest.json") != sources["dev_p29"]):
        raise ValueError("Manifestes DEV originaux modifiés")
    expected = {}
    for label, directory in (("historical", "dev_historical"), ("new", "dev_new")):
        for item in json.loads((root / directory / "manifest.json").read_text(encoding="utf-8")):
            for frame in item["frames"]:
                name = f"{directory}/masks/{item['source_id']}-{frame['index']:02}.png"
                expected[name] = frame["mask_sha256"]
    if set(expected) != set(records):
        raise ValueError("Masques DEV incomplets ou supplémentaires")
    for name, entry in records.items():
        path = root / name
        if not path.is_file() or sha(path) != entry["png_sha256"]:
            raise ValueError(f"Masque de référence corrompu : {name}")
        mask = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
        if (mask is None or mask.dtype != np.uint8 or mask.shape != (480, 640) or
                mask.max() > 1 or hashlib.sha256(mask.tobytes()).hexdigest() != expected[name] or
                entry["raw_mask_sha256"] != expected[name]):
            raise ValueError(f"Masque de référence différent du manifeste DEV : {name}")
    return records


def resume(bundle_root, output):
    root, output = Path(bundle_root), Path(output)
    verify_patch(root)
    if not output.is_dir() or (output / "P210-results.zip").exists():
        raise ValueError("Dossier de résultats absent ou déjà archivé")
    config = json.loads((root / "scripts/v3_cv/p210_config.json").read_text(encoding="utf-8"))
    if json.loads((output / "config.json").read_text(encoding="utf-8")) != config:
        raise ValueError("Configuration d'entraînement différente")
    decision = json.loads((output / "training/selection.json").read_text(encoding="utf-8"))
    if decision["train_manifest_sha256"] != sha(root / "train/manifest.json"):
        raise ValueError("TRAIN fusionné différent")
    selected = output / "training" / decision["selected_checkpoint"]
    checkpoint = output / "unet-p210.pt"
    if not selected.is_file() or not checkpoint.is_file() or sha(selected) != sha(checkpoint):
        raise ValueError("Checkpoint P2.10 sauvegardé différent de la sélection TRAIN")
    for seed in config["seeds"]:
        seed_root = output / "training" / f"seed-{seed}"
        history = json.loads((seed_root / "history.json").read_text(encoding="utf-8"))
        if len(history) < config["min_epochs_per_seed"] or not (seed_root / "last.pt").is_file():
            raise ValueError(f"Campagne de la graine {seed} incomplète")
    old_checkpoint = root / "reference/p28-best.pt"
    if sha(old_checkpoint) != "f88986f4792afde5124ddc108b3d42dfcefc5b209f5f017363e6d93fe95038a4":
        raise ValueError("Checkpoint P2.8 différent")
    for name in ("mask-files.json", "generation-env.json", "SHA256-patch.json"):
        shutil.copy2(root / name, output / name)
    (output / "resume-env.json").write_text(json.dumps(dict(
        python=platform.python_version(), opencv=cv2.__version__, numpy=np.__version__,
        torch=torch.__version__, training_restarted=False), indent=2), encoding="utf-8")
    reports = {}
    old_dev, new_dev = root / "dev_historical", root / "dev_new"
    for corpus, dev in (("historical", old_dev), ("new", new_dev)):
        report = compare(dev, corpus, old_checkpoint, checkpoint, output / f"comparison-{corpus}.json")
        reports[corpus] = {name: {key: value for key, value in metrics.items() if key != "scenarios"}
                           for name, metrics in report["methods"].items()}
    for name, model in (("p28", old_checkpoint), ("p210", checkpoint)):
        graph = output / f"unet-{name}-512.onnx"
        export(model, graph, size=512)
        parity_result = parity(model, graph, (old_dev, new_dev), size=512)
        if (parity_result["frames"] != 528 or
                parity_result["max_abs_difference"] > config["onnx_parity_tolerance"]):
            raise RuntimeError("Concordance ONNX insuffisante")
        parity_result["cpu_onnx_512"] = benchmark(graph, size=512, repetitions=50)
        (output / f"onnx-{name}-verification.json").write_text(
            json.dumps(parity_result, indent=2), encoding="utf-8")
    (output / "summary.json").write_text(json.dumps(dict(selection=decision, dev=reports,
        mask_reference="frozen_manifest_sha256"), indent=2), encoding="utf-8")
    archive, digest = package(output)
    return dict(checkpoint_sha256=sha(checkpoint), archive=str(archive), sha256=digest,
                training_restarted=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle_root", type=Path)
    parser.add_argument("output", type=Path)
    print(json.dumps(resume(**vars(parser.parse_args())), indent=2))
