"""Configuration par environnement (M1) : chaque cas s'exécute dans un nouveau processus, sans connexion réelle."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
VARIABLES = ("DATABASE_URL", "DEBUG", "APP_ENV", "SQL_ECHO", "UPLOAD_DIR", "VERIFLOW_ENV_FILE",
             "ENABLE_LOCAL_INVOICE_CORRECTIONS", "EXPECTED_DATABASE_TARGET", "EXPECTED_DATABASE_ROLE", "AUTH_ENABLED")
PROBE = (
    "import json\n"
    "from backend.app.core.config import settings\n"
    "from backend.app.db import database\n"
    "from backend.app.api.routes import documents\n"
    "print(json.dumps({'debug': settings.DEBUG, 'app_env': settings.APP_ENV, 'sql_echo': settings.SQL_ECHO,\n"
    "    'port': database.engine.url.port, 'echo': database.engine.echo,\n"
    "    'hide': database.engine.hide_parameters, 'upload_dir': str(documents.UPLOAD_DIR)}))\n"
)
SECRET = "mot-de-passe-de-test"


def run(cwd, **variables):
    env = {k: v for k, v in os.environ.items() if k.upper() not in VARIABLES}
    env.update(PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8", **variables)  # messages accentués fiables
    return subprocess.run([sys.executable, "-B", "-c", PROBE], cwd=cwd, env=env, capture_output=True,
                          text=True, encoding="utf-8", timeout=120)


def loaded(result):
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def refused(result, message):
    assert result.returncode != 0
    assert message in result.stderr
    assert SECRET not in result.stderr and SECRET not in result.stdout


def test_safe_defaults(tmp_path):
    values = loaded(run(tmp_path, DATABASE_URL="sqlite+pysqlite:///:memory:"))
    assert values == {"debug": False, "app_env": "production", "sql_echo": False, "port": None, "echo": False,
                      "hide": True, "upload_dir": str(ROOT / "uploads")}


def test_external_file_takes_precedence_over_working_directory_env(tmp_path):
    (tmp_path / ".env").write_text(f"DATABASE_URL=postgresql+psycopg://u:{SECRET}@127.0.0.1:5432/x\n", encoding="utf-8")
    uploads = tmp_path / "depot"
    external = tmp_path / "config" / "api.env"
    external.parent.mkdir()
    external.write_text("APP_ENV=local\nDEBUG=false\n"
                        "DATABASE_URL=postgresql+psycopg://veriflow_dev_app@127.0.0.1:45434/veriflow_dev\n"
                        f"UPLOAD_DIR={uploads}\n", encoding="utf-8")
    values = loaded(run(tmp_path, VERIFLOW_ENV_FILE=str(external)))
    assert (values["app_env"], values["port"], values["upload_dir"], values["debug"]) == \
        ("local", 45434, str(uploads), False)


@pytest.mark.parametrize("port", [5432, 55432, 55433])
@pytest.mark.parametrize("environment", ["production", "local", "test"])
def test_protected_ports_are_refused_without_leaking_the_url(tmp_path, port, environment):
    result = run(tmp_path, APP_ENV=environment,
                 DATABASE_URL=f"postgresql+psycopg://veriflow_user:{SECRET}@localhost:{port}/veriflow_db")
    refused(result, f"port PostgreSQL protégé {port}")


def test_current_project_env_shape_is_refused(tmp_path):
    """Forme du .env actuel (5432, DEBUG=true, sans APP_ENV) : l'application ne démarre plus dessus."""
    (tmp_path / ".env").write_text(
        f"DEBUG=true\nDATABASE_URL=postgresql+psycopg://veriflow_user:{SECRET}@localhost:5432/veriflow_db\n",
        encoding="utf-8")
    refused(run(tmp_path), "port PostgreSQL protégé 5432")


def test_development_cluster_port_is_usable(tmp_path):
    values = loaded(run(tmp_path, APP_ENV="local",
                        DATABASE_URL="postgresql+psycopg://veriflow_dev_app@127.0.0.1:45434/veriflow_dev"))
    assert values["port"] == 45434


@pytest.mark.parametrize("variable", ["DEBUG", "SQL_ECHO"])
def test_debug_and_echo_forbidden_in_production(tmp_path, variable):
    refused(run(tmp_path, DATABASE_URL="sqlite+pysqlite:///:memory:", **{variable: "true"}),
            "interdits en production")


def test_sql_parameters_stay_hidden_even_in_local_debug(tmp_path):
    values = loaded(run(tmp_path, APP_ENV="local", DEBUG="true", DATABASE_URL="sqlite+pysqlite:///:memory:"))
    assert (values["debug"], values["hide"], values["echo"]) == (True, True, False)


@pytest.mark.parametrize("url", [f"postgresql+psycopg://veriflow_user:{SECRET}@localhost/veriflow_db",
                                 f"postgresql://veriflow_user:{SECRET}@127.0.0.1/veriflow_db"])
def test_implicit_postgresql_port_is_treated_as_5432(tmp_path, url):
    refused(run(tmp_path, APP_ENV="local", DATABASE_URL=url), "port PostgreSQL protégé 5432")


P2_TARGET = "postgresql+psycopg://127.0.0.1:45434/veriflow_dev"
P2_APP_URL = "postgresql+psycopg://veriflow_dev_app@127.0.0.1:45434/veriflow_dev"


def test_expected_target_and_role_accepted(tmp_path):
    values = loaded(run(tmp_path, APP_ENV="local", DATABASE_URL=P2_APP_URL,
                        EXPECTED_DATABASE_TARGET=P2_TARGET, EXPECTED_DATABASE_ROLE="veriflow_dev_app"))
    assert values["port"] == 45434


@pytest.mark.parametrize("url, label", [
    ("postgresql+psycopg2://veriflow_dev_app@127.0.0.1:45434/veriflow_dev", "pilote"),
    ("postgresql+psycopg://veriflow_dev_app@localhost:45434/veriflow_dev", "hôte"),
    ("postgresql+psycopg://veriflow_dev_app@127.0.0.1:45435/veriflow_dev", "port"),
    ("postgresql+psycopg://veriflow_dev_app@127.0.0.1:45434/postgres", "base"),
])
def test_expected_target_mismatch_refused(tmp_path, url, label):
    refused(run(tmp_path, APP_ENV="local", DATABASE_URL=url, EXPECTED_DATABASE_TARGET=P2_TARGET,
                EXPECTED_DATABASE_ROLE="veriflow_dev_app"), f"cible imposée ({label})")


@pytest.mark.parametrize("role", ["veriflow_dev_migrator", None])
def test_expected_role_mismatch_or_missing_refused(tmp_path, role):
    variables = {"EXPECTED_DATABASE_ROLE": role} if role else {}
    refused(run(tmp_path, APP_ENV="local", DATABASE_URL=P2_APP_URL, EXPECTED_DATABASE_TARGET=P2_TARGET,
                **variables), "rôle attendu")


def test_password_in_url_refused_in_target_mode(tmp_path):
    refused(run(tmp_path, APP_ENV="local", EXPECTED_DATABASE_TARGET=P2_TARGET, EXPECTED_DATABASE_ROLE="veriflow_dev_app",
                DATABASE_URL=f"postgresql+psycopg://veriflow_dev_app:{SECRET}@127.0.0.1:45434/veriflow_dev"),
            "Mot de passe interdit")


@pytest.mark.parametrize("target", ["postgresql+psycopg://127.0.0.1/veriflow_dev",
                                    "postgresql+psycopg://veriflow_dev_app@127.0.0.1:45434/veriflow_dev"])
def test_expected_target_must_be_explicit_and_without_credentials(tmp_path, target):
    refused(run(tmp_path, APP_ENV="local", DATABASE_URL=P2_APP_URL, EXPECTED_DATABASE_TARGET=target,
                EXPECTED_DATABASE_ROLE="veriflow_dev_app"), "port explicite requis")


def test_expected_role_without_target_refused(tmp_path):
    refused(run(tmp_path, APP_ENV="local", DATABASE_URL=P2_APP_URL, EXPECTED_DATABASE_ROLE="veriflow_dev_app"),
            "exige EXPECTED_DATABASE_TARGET")


@pytest.mark.parametrize("value", ["relatif/api.env", "C:/inexistant/veriflow/api.env"])
def test_external_file_must_exist_and_be_absolute(tmp_path, value):
    refused(run(tmp_path, VERIFLOW_ENV_FILE=value, DATABASE_URL="sqlite+pysqlite:///:memory:"),
            "VERIFLOW_ENV_FILE")


def test_relative_upload_dir_refused(tmp_path):
    refused(run(tmp_path, DATABASE_URL="sqlite+pysqlite:///:memory:", UPLOAD_DIR="uploads"),
            "UPLOAD_DIR doit être un chemin absolu")


def test_invalid_url_refused_without_echoing_it(tmp_path):
    refused(run(tmp_path, DATABASE_URL=f"pas-une-url-{SECRET}"), "DATABASE_URL invalide")
