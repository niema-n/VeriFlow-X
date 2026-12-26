"""P5.6 — recherche de secrets dans le dépôt SANS jamais afficher leur valeur.

Parcourt les fichiers suivis et non ignorés par Git (et l'arbre du dernier commit), applique des motifs de secrets courants et signale
« fichier:ligne + règle ». Code de sortie 1 s'il reste des occurrences non justifiées. Les faux positifs connus sont listés avec leur
justification dans data/p5/secrets-allowlist.json (jamais d'allowlist silencieuse).

    python scripts/p5_secrets_scan.py [--json data/p5/secrets-scan.json]
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOWLIST = ROOT / "data" / "p5" / "secrets-allowlist.json"
MAX_BYTES = 2 * 1024 * 1024
RULES = {
    "private_key": re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----"),
    "aws_access_key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "google_api_key": re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    "google_oauth_secret": re.compile(r"\bGOCSPX-[0-9A-Za-z_\-]{20,}\b"),
    "github_token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
    "slack_token": re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{10,}\b"),
    "jwt": re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),
    "url_with_password": re.compile(r"\b[a-z][a-z0-9+.\-]*://[^/\s:@'\"]+:[^/\s@'\"]{4,}@[^/\s'\"]+"),
    "assigned_secret": re.compile(
        r"""(?ix)\b(?:password|passwd|secret|api[_-]?key|client[_-]?secret|token|private[_-]?key)\b["']?\s*[:=]\s*["'][^"'\s]{10,}["']"""),
    "fernet_key": re.compile(r"""(?:KEY|key)["']?\s*[:=]\s*["'][A-Za-z0-9_\-]{43}=["']"""),
}
SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".pdf", ".zip", ".onnx", ".pt", ".pth", ".mp4", ".ico", ".woff", ".woff2", ".npy", ".npz", ".lock"}
FORBIDDEN_TRACKED = re.compile(r"(^|/)(\.env(\.[a-z]+)?|.*\.pem|.*\.key|id_rsa|credentials\.json|.*\.p12|.*\.pfx)$")
SAFE_ENV_TEMPLATES = re.compile(r"\.(example|sample|template)$")


def git_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    names = {p for p in out.decode("utf-8", "replace").split("\0") if p}
    return sorted(n for n in names if not any(part.startswith(".venv") or part == "node_modules" for part in n.split("/")))  # environnements virtuels : jamais du code du projet


def scan_text(name: str, text: str, allow: set[tuple[str, str]], findings: list[dict], suppressed: list[dict]) -> None:
    for number, line in enumerate(text.splitlines(), 1):
        if len(line) > 5000:
            continue
        for rule, pattern in RULES.items():
            if pattern.search(line):
                item = {"file": name, "line": number, "rule": rule}  # la valeur n'est volontairement jamais recopiée
                (suppressed if (name, rule) in allow else findings).append(item)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json")
    args = parser.parse_args()
    allow_doc = json.loads(ALLOWLIST.read_text(encoding="utf-8")) if ALLOWLIST.exists() else {"entries": []}
    allow = {(e["file"], e["rule"]) for e in allow_doc["entries"]}
    findings, suppressed, scanned, skipped = [], [], 0, 0
    files = git_files()
    forbidden = [f for f in files if FORBIDDEN_TRACKED.search(f) and not SAFE_ENV_TEMPLATES.search(f)]
    for name in files:
        path = ROOT / name
        if name in ("data/p5/secrets-allowlist.json", "data/p5/secrets-scan.json", "scripts/p5_secrets_scan.py"):
            continue  # la liste de justifications et le scanneur contiennent par nature des motifs
        if not path.is_file() or path.suffix.lower() in SKIP_SUFFIXES or path.stat().st_size > MAX_BYTES:
            skipped += 1
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            skipped += 1
            continue
        scanned += 1
        scan_text(name, text, allow, findings, suppressed)
    # historique : l'arbre complet de chaque commit (le dépôt est petit)
    history = subprocess.run(["git", "rev-list", "--all"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    history_hits = 0
    for rule, pattern in RULES.items():
        if rule in ("assigned_secret", "url_with_password"):
            continue  # trop bruyants sur l'historique ; les motifs de clés réelles suffisent
        for commit in history:
            result = subprocess.run(["git", "grep", "-I", "-l", "-E", pattern.pattern, commit], cwd=ROOT, capture_output=True, text=True)
            history_hits += len([line for line in result.stdout.splitlines() if line])
    report = {"files_scanned": scanned, "files_skipped_binary_or_large": skipped, "commits_scanned": len(history),
              "forbidden_file_names_tracked_or_untracked": forbidden, "findings": findings, "suppressed_with_justification": suppressed,
              "history_key_pattern_hits": history_hits}
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"fichiers analysés : {scanned} (ignorés binaires/volumineux : {skipped}) ; commits : {len(history)}")
    print(f"noms de fichiers sensibles présents : {len(forbidden)} {forbidden[:5]}")
    print(f"occurrences non justifiées : {len(findings)} ; justifiées : {len(suppressed)} ; clés dans l'historique : {history_hits}")
    for item in findings[:40]:
        print(f"  {item['file']}:{item['line']}  [{item['rule']}]")
    return 1 if findings or forbidden or history_hits else 0


if __name__ == "__main__":
    sys.exit(main())
