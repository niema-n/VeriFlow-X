"""P5.6 — inventaire des dépendances (Python, npm, Node.js) et des vulnérabilités connues.

Interroge les bases publiques (PyPI/OSV via pip-audit, registre npm via « npm audit », index nodejs.org) ; si une source est injoignable,
le champ correspondant vaut « non exécuté » avec la raison : aucune valeur n'est inventée.

    python scripts/p5_dependency_inventory.py --json data/p5/dependency-inventory.json
"""

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "frontend" / "app"
LOCAL = Path(os.environ.get("LOCALAPPDATA", ""))
NODE_HOME = LOCAL / "VeriFlowX-Node" / "node-v26.15.1-win-x64"
TOOLS = LOCAL / "VeriFlowX-P5" / "tools"


def run(command, **kwargs):
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", **kwargs)


def python_inventory() -> dict:
    listing = json.loads(run([sys.executable, "-m", "pip", "list", "--format", "json"]).stdout or "[]")
    installed = {p["name"].lower().replace("_", "-"): p["version"] for p in listing}
    pinned, unpinned, mismatched = {}, [], []
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.\-]+)==([^\s;]+)", line)
        if not match:
            unpinned.append(line)
            continue
        name, version = match.group(1).lower().replace("_", "-"), match.group(2)
        pinned[name] = version
        if name in installed and installed[name] != version:
            mismatched.append({"package": name, "pinned": version, "installed": installed[name]})
    result = {"installed_packages": len(installed), "pinned_in_requirements": len(pinned), "unpinned_lines": unpinned,
              "pinned_but_different_installed_version": mismatched, "installed_but_not_in_requirements": sorted(set(installed) - set(pinned))[:60]}
    audit = {"status": "non exécuté", "reason": "pip-audit absent (installer dans %LOCALAPPDATA%\\VeriFlowX-P5\\tools)"}
    if TOOLS.exists():
        site = Path(sys.executable).parents[1] / "Lib" / "site-packages"
        env = {**os.environ, "PYTHONPATH": str(TOOLS), "PYTHONIOENCODING": "utf-8"}
        done = run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, sys.argv[1]); from pip_audit._cli import audit; sys.argv = ['pip-audit', '--path', sys.argv[2], '-f', 'json', '--progress-spinner', 'off']; audit()",
                    str(TOOLS), str(site)], env=env, timeout=900)
        try:
            data = json.loads(done.stdout)
            vulnerable = [{"package": d["name"], "version": d["version"], "vulnerabilities": [{"id": v["id"], "fix_versions": v.get("fix_versions", []), "aliases": v.get("aliases", [])[:3]} for v in d["vulns"]]}
                          for d in data["dependencies"] if d.get("vulns")]
            audit = {"status": "exécuté", "source": "pip-audit (PyPI/OSV)", "dependencies_checked": len(data["dependencies"]),
                     "vulnerable_packages": vulnerable, "skipped": [d for d in data["dependencies"] if "skip_reason" in d][:20]}
        except (ValueError, KeyError):
            audit = {"status": "non exécuté", "reason": (done.stderr or done.stdout)[-300:].strip() or "sortie illisible"}
    result["audit"] = audit
    return result


def npm_inventory() -> dict:
    env = {**os.environ, "PATH": f"{NODE_HOME};{os.environ['PATH']}"}
    npm = str(NODE_HOME / "npm.cmd")
    package = json.loads((APP / "package.json").read_text(encoding="utf-8"))
    lock = (APP / "package-lock.json").exists()
    listed = json.loads(run([npm, "ls", "--all", "--json"], cwd=APP, env=env).stdout or "{}")

    def count(node):
        return 1 + sum(count(child) for child in node.get("dependencies", {}).values())

    total = sum(count(child) for child in listed.get("dependencies", {}).values())
    result = {"direct_dependencies": len(package.get("dependencies", {})), "direct_dev_dependencies": len(package.get("devDependencies", {})),
              "installed_packages_total": total, "package_lock_present": lock,
              "versions_with_range_operators": sorted(k for k, v in {**package.get("dependencies", {}), **package.get("devDependencies", {})}.items() if v[:1] in "^~><*")}
    done = run([npm, "audit", "--json"], cwd=APP, env=env, timeout=300)
    try:
        data = json.loads(done.stdout)
        meta = data.get("metadata", {}).get("vulnerabilities", {})
        advisories = [{"package": name, "severity": v["severity"], "fix_available": bool(v["fixAvailable"]), "direct": v["isDirect"],
                       "via": [x["title"] if isinstance(x, dict) else x for x in v["via"]][:3]} for name, v in data.get("vulnerabilities", {}).items()]
        result["audit"] = {"status": "exécuté", "source": "npm audit (registre npm)", "counts": meta, "advisories": advisories}
    except (ValueError, KeyError):
        result["audit"] = {"status": "non exécuté", "reason": (done.stderr or done.stdout)[-300:].strip() or "sortie illisible"}
    return result


def node_status() -> dict:
    env = {**os.environ, "PATH": f"{NODE_HOME};{os.environ['PATH']}"}
    version = run([str(NODE_HOME / "node.exe"), "--version"], env=env).stdout.strip()
    result = {"installed": version, "install": "portable, SHA-256 vérifié à l'installation (P4.1)"}
    try:
        with urllib.request.urlopen("https://nodejs.org/dist/index.json", timeout=30) as response:
            index = json.load(response)
        entry = next((e for e in index if e["version"] == version), None)
        latest_same_major = next((e["version"] for e in index if e["version"].startswith(version.split(".")[0] + ".")), None)
        result.update({"known_to_nodejs_org": entry is not None, "lts_codename": (entry or {}).get("lts") or None, "released": (entry or {}).get("date"),
                       "latest_in_same_major": latest_same_major, "up_to_date_in_major": latest_same_major == version,
                       "source": "https://nodejs.org/dist/index.json"})
    except Exception as error:  # noqa: BLE001 - réseau indisponible : on le dit
        result["status"] = f"non vérifié en ligne ({type(error).__name__})"
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", required=True)
    args = parser.parse_args()
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "python_runtime": sys.version.split()[0], "python": python_inventory(),
              "node": node_status(), "npm": npm_inventory()}
    Path(args.json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.json).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    py, npm = report["python"], report["npm"]
    print(f"Python : {py['installed_packages']} paquets installés ; audit {py['audit']['status']} ; vulnérables : {len(py['audit'].get('vulnerable_packages', []))}")
    print(f"npm : {npm['installed_packages_total']} paquets ; audit {npm['audit']['status']} ; {npm['audit'].get('counts')}")
    print(f"Node : {report['node']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
