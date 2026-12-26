"""P5.6 / P5.8 / P5.9 — outils de contrôle : détection de secrets sans fuite de valeur, configuration Compose, workflow CI."""

import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("p5_secrets_scan", ROOT / "scripts" / "p5_secrets_scan.py")
scanner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scanner)

FAKE_AWS = "AKIA" + "ABCDEFGHIJKLMNOP"
FAKE_PRIVATE = "-----BEGIN " + "PRIVATE KEY-----"
FAKE_URL = "postgresql://runner:" + "Tr0ub4dor-secret@db.example/app"
FAKE_ASSIGNED = 'api_key = "' + "sk-live-abcdefghijklmnop" + '"'


def test_scanner_flags_each_secret_kind_without_ever_recording_the_value():
    findings, suppressed = [], []
    text = "\n".join(["ok = 1", FAKE_AWS, FAKE_PRIVATE, FAKE_URL, FAKE_ASSIGNED, "token = os.environ['X']"])
    scanner.scan_text("exemple.py", text, set(), findings, suppressed)
    assert {f["rule"] for f in findings} == {"aws_access_key", "private_key", "url_with_password", "assigned_secret"}
    flat = json.dumps(findings)
    for secret in (FAKE_AWS, "Tr0ub4dor-secret", "sk-live-abcdefghijklmnop"):
        assert secret not in flat  # le rapport ne contient ni la valeur ni un extrait de la ligne
    assert all(set(f) == {"file", "line", "rule"} for f in findings)


def test_scanner_allowlist_requires_file_and_rule_and_stays_visible():
    findings, suppressed = [], []
    scanner.scan_text("tests/x.py", FAKE_URL, {("tests/x.py", "url_with_password")}, findings, suppressed)
    assert findings == [] and len(suppressed) == 1  # la suppression reste comptée, jamais silencieuse
    findings, suppressed = [], []
    scanner.scan_text("tests/y.py", FAKE_URL, {("tests/x.py", "url_with_password")}, findings, suppressed)
    assert len(findings) == 1  # autre fichier : non couvert


def test_every_allowlist_entry_carries_a_justification():
    entries = json.loads((ROOT / "data" / "p5" / "secrets-allowlist.json").read_text(encoding="utf-8"))["entries"]
    assert entries and all(e["justification"].strip() and e["file"] and e["rule"] in scanner.RULES for e in entries)


def test_repository_has_no_unjustified_secret_and_no_sensitive_file():
    report = json.loads((ROOT / "data" / "p5" / "secrets-scan.json").read_text(encoding="utf-8"))
    assert report["findings"] == [] and report["forbidden_file_names_tracked_or_untracked"] == [] and report["history_key_pattern_hits"] == 0


def test_compose_v3_is_isolated_and_authenticated():
    text = (ROOT / "compose.v3.yaml").read_text(encoding="utf-8")
    assert 'AUTH_ENABLED: "true"' in text and "name: veriflowx-v3" in text
    assert text.count("\n    ports:\n") == 1  # un seul service publie un port
    ports = re.findall(r'^\s+- "([^"]+)"$', text, re.M)
    assert ports == ["127.0.0.1:${UI_PORT:-18082}:${UI_PORT:-18082}"]  # seul port publié, sur la boucle locale de l'hôte
    assert 'network_mode: "service:api"' in text  # l'interface partage la boucle locale de l'API : garde « local » conservée
    assert "5432" not in re.sub(r"5432\d", "", text.replace("l'application refuse 5432 par conception", ""))  # port PostgreSQL protégé jamais utilisé
    assert "veriflowx-demo_" not in text and "pgdata:" in text  # aucun volume de la démonstration
    for secret in ("POSTGRES_PASSWORD", "CONNECTOR_TOKEN_KEY"):
        assert f"${{{secret}:?" in text  # obligatoire, sans valeur par défaut
    example = (ROOT / ".env.v3.example").read_text(encoding="utf-8")
    assert re.search(r"^POSTGRES_PASSWORD=$", example, re.M) and re.search(r"^CONNECTOR_TOKEN_KEY=$", example, re.M)


def test_compose_v3_does_not_use_the_demo_ports_or_default_credentials():
    text = (ROOT / "compose.v3.yaml").read_text(encoding="utf-8")
    assert "18080" not in text and "55440" not in text
    assert not re.search(r"(?i)(password|secret|key)\s*:\s*['\"]?(admin|password|changeme|veriflow)\b", text)


def test_ci_workflow_is_prepared_but_explicit_about_not_being_validated_on_github():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "JAMAIS été exécuté sur GitHub" in workflow
    for step in ("npm run typecheck", "npm run lint", "npm test", "npm run build", "npm audit", "pytest tests", "p5_secrets_scan.py", "pip-audit", "alembic upgrade head"):
        assert step in workflow
    assert "contents: read" in workflow and "pull_request_target" not in workflow  # privilèges minimaux, pas de déclencheur à risque
    assert not re.search(r"secrets\.[A-Z_]+", workflow)  # aucun secret requis


def test_frontend_scripts_match_what_ci_calls():
    scripts = json.loads((ROOT / "frontend" / "app" / "package.json").read_text(encoding="utf-8"))["scripts"]
    assert {"typecheck", "lint", "test", "build"} <= set(scripts)
    assert (ROOT / "frontend" / "app" / "package-lock.json").exists()  # installation reproductible (npm ci)


@pytest.mark.parametrize("name", ["requirements.txt"])
def test_python_requirements_are_pinned_and_include_the_p5_packages(name):
    lines = [l.strip() for l in (ROOT / name).read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith(("#", "--"))]
    assert all("==" in line for line in lines), [l for l in lines if "==" not in l]
    pins = dict(l.split("==", 1) for l in lines)
    assert pins["cryptography"] == "51.0.1" and pins["dnspython"] == "2.9.2"
