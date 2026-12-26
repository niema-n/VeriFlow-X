"""Sauvegarde locale complète et vérifiée (hors OneDrive) : code et documentation d'une part, artefacts expérimentaux d'autre part.

  1. source/veriflowx-source.zip : fichiers livrables du dépôt (suivis ou non ignorés par Git) — aucun secret, aucun .env réel.
  2. experimental/ : points de contrôle, ONNX, corpus DEV et paquet Colab nécessaires à la reproductibilité (copiés tels quels).
  3. SHA256SUMS.txt (tous les fichiers) puis VÉRIFICATION : relecture et recalcul de chaque empreinte, test du zip,
     comparaison de chaque membre du zip avec le fichier source actuel.
Aucune suppression, aucune écriture dans le dépôt ni dans les dossiers sources.

    python scripts/p6_backup.py
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL = Path(os.environ["LOCALAPPDATA"])
STAMP = datetime.now().strftime("%Y%m%d-%H%M")
DEST = LOCAL / "VeriFlowX-Sauvegardes" / f"P6-final-{STAMP}"

EXPERIMENTAL = [  # (source, nom dans la sauvegarde) — tout ce qui permet de rejouer les tests P2.10 et d'auditer la campagne P2.14
    (LOCAL / "VeriFlowX-P210-local" / "p210" / "reference", "P210/reference"),
    (LOCAL / "VeriFlowX-P210-local" / "p210" / "dev_historical", "P210/dev_historical"),
    (LOCAL / "VeriFlowX-P210-local" / "p210" / "dev_new", "P210/dev_new"),
    (LOCAL / "VeriFlowX-P210-local" / "P210-results" / "unet-p28-512.onnx", "P210/P210-results/unet-p28-512.onnx"),
    (LOCAL / "VeriFlowX-P210-local" / "P210-results" / "unet-p210-512.onnx", "P210/P210-results/unet-p210-512.onnx"),
    (LOCAL / "VeriFlowX-P210-local" / "P210-results" / "unet-p210.pt", "P210/P210-results/unet-p210.pt"),
    (LOCAL / "VeriFlowX-P210-resume-test" / "p210", "P210/resume-test-p210"),
    (LOCAL / "VeriFlowX-P214" / "extract" / "campaign", "P214/campaign"),
    (LOCAL / "VeriFlowX-P28-results", "P28-results"),
    (LOCAL / "VeriFlowX-P215" / "P215-colab-input.zip", "P215/P215-colab-input.zip"),
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def deliverable_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    names = sorted({p for p in out.decode("utf-8", "replace").split("\0") if p and (ROOT / p).is_file()})
    forbidden = [n for n in names if Path(n).name.startswith(".env") and not n.endswith((".example", ".sample"))]
    if forbidden:
        raise SystemExit(f"Refusé : fichier d'environnement réel parmi les livrables : {forbidden}")
    return names


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if "onedrive" in str(DEST).lower():
        raise SystemExit("La sauvegarde doit être hors OneDrive.")
    (DEST / "source").mkdir(parents=True)
    names = deliverable_files()
    archive = DEST / "source" / "veriflowx-source.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
        for name in names:
            bundle.write(ROOT / name, f"VeriFlow X/{name}")
    print(f"source : {len(names)} fichiers → {archive.stat().st_size / 1048576:.1f} Mo")

    copied, missing = [], []
    for source, target in EXPERIMENTAL:
        destination = DEST / "experimental" / target
        if not source.exists():
            missing.append(str(source))
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, destination)
        else:
            shutil.copy2(source, destination)
        copied.append(target)
    print(f"expérimental : {len(copied)} éléments copiés, {len(missing)} absents {missing}")

    # protocole de rejeu des 5 tests P2.10 (chemins relatifs à la sauvegarde)
    (DEST / "experimental" / "REJOUER-TESTS-P210.ps1").write_text(
        '# Rejeu des 5 tests P2.10 depuis cette sauvegarde (aucun téléchargement). À lancer depuis la racine du dépôt restauré.\n'
        '$b = "$PSScriptRoot"\n'
        '$env:P210_CPU_P28 = "$b\\P210\\reference\\p28-best.pt"; $env:P210_FIX_P28 = $env:P210_CPU_P28\n'
        '$env:P210_CPU_ONNX = "$b\\P210\\P210-results\\unet-p28-512.onnx"\n'
        '$env:P210_FIX_OLD_DEV = "$b\\P210\\dev_historical"; $env:P210_FIX_NEW_DEV = "$b\\P210\\dev_new"\n'
        '# P210_FIX_MASKS : dossier contenant dev_historical\\masks et dev_new\\masks -> ici le dossier P210 (liens à créer si besoin)\n'
        '$env:P210_FIX_MASKS = "$b\\P210"; $env:P210_PATCH_ROOT = "$b\\P210\\resume-test-p210"\n'
        '# P210_CPU_DEV : sous-ensemble de 16 images (vidéos reference + negative_plain de dev_historical) à reconstruire avec docs/v3/P6-recette-finale.md §1\n'
        'python -m pytest scripts/v3_cv/test_p210_cpu_resume.py scripts/v3_cv/test_p210_dev_fix.py scripts/v3_cv/test_p210_resume.py -q\n', encoding="utf-8")

    # manifeste d'empreintes
    files = sorted(p for p in DEST.rglob("*") if p.is_file())
    sums = {p.relative_to(DEST).as_posix(): sha256(p) for p in files}
    (DEST / "SHA256SUMS.txt").write_text("".join(f"{h}  {n}\n" for n, h in sums.items()), encoding="utf-8")
    print(f"empreintes : {len(sums)} fichiers")

    # ---- vérification indépendante : relecture complète -------------------------------------------------------------------------
    bad = [n for n, h in sums.items() if sha256(DEST / n) != h]
    with zipfile.ZipFile(archive) as bundle:
        corrupted = bundle.testzip()
        drift = []
        for info in bundle.infolist():
            live = ROOT / info.filename.removeprefix("VeriFlow X/")
            with bundle.open(info) as member:
                inner = hashlib.sha256(member.read()).hexdigest()
            if not live.exists() or sha256(live) != inner:
                drift.append(info.filename)
        members = len(bundle.infolist())
    # écarts avec les sources expérimentales
    exp_drift = []
    for source, target in EXPERIMENTAL:
        if not source.exists():
            continue
        pairs = [(source, DEST / "experimental" / target)] if source.is_file() else [(f, DEST / "experimental" / target / f.relative_to(source)) for f in source.rglob("*") if f.is_file()]
        exp_drift += [str(a) for a, b in pairs if not b.exists() or a.stat().st_size != b.stat().st_size]
    report = {"destination": str(DEST), "created": STAMP, "source_files": len(names), "zip_members": members, "zip_integrity_error": corrupted,
              "hash_mismatches_after_reread": bad, "zip_members_differing_from_live_source": drift, "experimental_copied": copied, "experimental_missing": missing,
              "experimental_size_mismatch": exp_drift, "files_hashed": len(sums), "total_mb": round(sum(p.stat().st_size for p in files) / 1048576, 1),
              "verified": not bad and corrupted is None and not drift and not exp_drift}
    (DEST / "VERIFICATION.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "experimental_copied"}, ensure_ascii=False))
    print("archive SHA-256 :", sums["source/veriflowx-source.zip"])
    return 0 if report["verified"] else 1


if __name__ == "__main__":
    sys.exit(main())
