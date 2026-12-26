"""P6.10 — état du dépôt avant publication : fichiers livrés (suivis ou non ignorés), poids, types risqués, secrets, répertoires volumineux.
    python scripts/p6_repo_audit.py -> data/p6/repo-audit.json (aucune valeur secrète n'est lue ni écrite)
"""
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RISKY = {".zip", ".onnx", ".pt", ".pth", ".mp4", ".avi", ".db", ".sqlite", ".sqlite3", ".log", ".pem", ".key", ".pfx", ".dump", ".bak", ".7z", ".npy", ".npz"}
LIMIT = 5 * 1024 * 1024


def main() -> int:
    out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    files = sorted({p for p in out.decode("utf-8", "replace").split("\0") if p and (ROOT / p).is_file()})
    sizes = {p: (ROOT / p).stat().st_size for p in files}
    by_dir = defaultdict(int)
    for p, s in sizes.items():
        by_dir[p.split("/")[0]] += s
    risky = sorted(p for p in files if Path(p).suffix.lower() in RISKY)
    ignored_dirs = subprocess.run(["git", "status", "--short", "--ignored"], cwd=ROOT, capture_output=True, text=True).stdout.splitlines()
    report = {
        "files_delivered": len(files), "total_mb": round(sum(sizes.values()) / 1048576, 1),
        "largest": [{"file": p, "mb": round(s / 1048576, 2)} for p, s in sorted(sizes.items(), key=lambda kv: -kv[1])[:12]],
        "over_5mb": [p for p, s in sizes.items() if s > LIMIT], "risky_extensions": risky,
        "size_by_top_level_mb": {k: round(v / 1048576, 1) for k, v in sorted(by_dir.items(), key=lambda kv: -kv[1])},
        "extensions": dict(Counter(Path(p).suffix.lower() or "(aucune)" for p in files).most_common(12)),
        "ignored_entries_sample": [l[3:] for l in ignored_dirs if l.startswith("!!")][:25],
        "env_files_delivered": [p for p in files if Path(p).name.startswith(".env") and not p.endswith((".example", ".sample"))],
        "license_file_present": any(Path(p).name.upper().startswith(("LICENSE", "LICENCE", "COPYING")) and "/" not in p for p in files),
    }
    (ROOT / "data" / "p6").mkdir(parents=True, exist_ok=True)
    (ROOT / "data" / "p6" / "repo-audit.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("files_delivered", "total_mb", "over_5mb", "env_files_delivered", "license_file_present")}, ensure_ascii=False))
    print("par dossier (Mo) :", report["size_by_top_level_mb"])
    print("extensions à risque livrées :", len(risky), risky[:15])
    return 0


if __name__ == "__main__":
    sys.exit(main())
