
import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


# Clusters PostgreSQL que l'application ne doit jamais joindre :
# principal (5432, données historiques), laboratoire Keycloak (55432) et laboratoire de qualification (55433).
# Seul le cluster de développement (45434) est destiné à l'application.
PROTECTED_DATABASE_PORTS = frozenset({5432, 55432, 55433})
DEFAULT_POSTGRESQL_PORT = 5432  # port retenu par libpq quand l'URL n'en indique aucun
# Fichier de configuration local, externe au projet (chemin absolu).
ENV_FILE_VARIABLE = "VERIFLOW_ENV_FILE"


class ConfigurationError(RuntimeError):
    """Message sûr : ne reprend jamais la valeur de DATABASE_URL."""


class Settings(BaseSettings):
    APP_NAME: str = "VeriFlow X"
    APP_VERSION: str = "0.3.0"
    DEBUG: bool = False
    API_PREFIX: str = "/api/v1"
    APP_ENV: Literal["production", "local", "test"] = "production"
    ENABLE_LOCAL_INVOICE_CORRECTIONS: bool = False
    SQL_ECHO: bool = False
    UPLOAD_DIR: Path | None = None
    # P7 : « p7 » = représentation spatiale, OCR adaptatif et contrôles renforcés ; « legacy » = chaîne antérieure.
    DOCUMENT_ENGINE: Literal["legacy", "p7"] = "legacy"
    # P3 : dossier externe (hors projet et hors OneDrive) des clients OAuth et des jetons des connecteurs ; jamais dans la base.
    CONNECTOR_SECRETS_DIR: Path | None = None
    CONNECTOR_SCHEDULER_ENABLED: bool = False  # P3.11 : désactivé par défaut ; chaque connecteur doit en plus avoir un intervalle
    CONNECTOR_SCHEDULER_TICK_SECONDS: int = 60
    BATCH_MAX_FILES: int = Field(default=20, ge=1)
    BATCH_MAX_TOTAL_BYTES: int = Field(default=50 * 1024 * 1024, ge=1)
    # Cible imposée (ex. P2) : « driver://hôte:port/base » sans identifiants, et rôle attendu.
    EXPECTED_DATABASE_TARGET: str | None = None
    EXPECTED_DATABASE_ROLE: str | None = None

    # P5.1 : authentification. Le mode désactivé n'existe que pour le développement local et les tests historiques (refusé hors local/test).
    AUTH_ENABLED: bool = True
    SESSION_IDLE_MINUTES: int = Field(default=30, ge=1, le=1440)
    SESSION_ABSOLUTE_HOURS: int = Field(default=8, ge=1, le=72)
    SESSION_COOKIE_SECURE: bool = False  # à activer derrière HTTPS
    LOGIN_MAX_FAILURES: int = Field(default=5, ge=1, le=50)
    LOGIN_LOCKOUT_MINUTES: int = Field(default=15, ge=1, le=1440)
    LOGIN_IP_MAX_PER_MINUTE: int = Field(default=60, ge=1, le=1000)  # derrière le relais local, tous les clients partagent une adresse : limite globale
    HEAVY_REQUESTS_PER_MINUTE: int = Field(default=60, ge=1, le=10000)  # imports, OCR forcé, captures vidéo : par compte et par minute
    APPROVAL_FOUR_EYES: bool = True  # l'auteur de la dernière correction ne peut pas approuver la même facture
    # P5.3 : clé de chiffrement des jetons OAuth au repos (Fernet). Sinon fichier de clé ; jamais dans la base ni dans le dépôt.
    CONNECTOR_TOKEN_KEY: SecretStr | None = None
    CONNECTOR_TOKEN_KEY_FILE: Path | None = None

    DATABASE_URL: str

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        hide_input_in_errors=True,
    )


def configuration_file() -> str:
    """VERIFLOW_ENV_FILE s'il est défini, sinon le .env du répertoire courant."""
    configured = os.environ.get(ENV_FILE_VARIABLE)
    if configured is None:
        return ".env"
    path = Path(configured)
    if not path.is_absolute() or not path.is_file():
        raise ConfigurationError(
            f"{ENV_FILE_VARIABLE} doit désigner un fichier existant par un chemin absolu."
        )
    return str(path)


def effective_port(url):
    """Port réellement joint : une URL PostgreSQL sans port vise 5432."""
    if url.port is None and url.get_backend_name() == "postgresql":
        return DEFAULT_POSTGRESQL_PORT
    return url.port


def check_expected_target(settings: Settings, url) -> None:
    if settings.EXPECTED_DATABASE_TARGET is None:
        if settings.EXPECTED_DATABASE_ROLE is not None:
            raise ConfigurationError("EXPECTED_DATABASE_ROLE exige EXPECTED_DATABASE_TARGET.")
        return
    try:
        expected = make_url(settings.EXPECTED_DATABASE_TARGET)
    except Exception:
        raise ConfigurationError("EXPECTED_DATABASE_TARGET invalide.") from None
    if expected.username or expected.password or expected.port is None:
        raise ConfigurationError("EXPECTED_DATABASE_TARGET : port explicite requis, aucun identifiant.")
    if url.password is not None:
        raise ConfigurationError("Mot de passe interdit dans DATABASE_URL : utiliser une saisie masquée.")
    for label, actual, wanted in (("pilote", url.drivername, expected.drivername), ("hôte", url.host, expected.host),
                                  ("port", url.port, expected.port), ("base", url.database, expected.database)):
        if actual != wanted:
            raise ConfigurationError(f"DATABASE_URL ne correspond pas à la cible imposée ({label}).")
    if settings.EXPECTED_DATABASE_ROLE is None or url.username != settings.EXPECTED_DATABASE_ROLE:
        raise ConfigurationError("DATABASE_URL ne correspond pas au rôle attendu.")


def check_settings(settings: Settings) -> Settings:
    try:
        url = make_url(settings.DATABASE_URL)
        port = effective_port(url)
    except Exception:
        raise ConfigurationError("DATABASE_URL invalide.") from None
    if port in PROTECTED_DATABASE_PORTS:
        raise ConfigurationError(f"Connexion refusée au port PostgreSQL protégé {port}.")
    check_expected_target(settings, url)
    if settings.APP_ENV == "production" and (settings.DEBUG or settings.SQL_ECHO):
        raise ConfigurationError("DEBUG et SQL_ECHO sont interdits en production.")
    if not settings.AUTH_ENABLED and settings.APP_ENV == "production":
        raise ConfigurationError("AUTH_ENABLED=false est interdit en production.")
    if settings.CONNECTOR_TOKEN_KEY_FILE is not None and not settings.CONNECTOR_TOKEN_KEY_FILE.is_absolute():
        raise ConfigurationError("CONNECTOR_TOKEN_KEY_FILE doit être un chemin absolu.")
    if settings.UPLOAD_DIR is not None and not settings.UPLOAD_DIR.is_absolute():
        raise ConfigurationError("UPLOAD_DIR doit être un chemin absolu.")
    return settings


@lru_cache
def get_settings() -> Settings:
    return check_settings(Settings(_env_file=configuration_file()))


settings = get_settings()
