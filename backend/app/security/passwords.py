"""Hachage de mots de passe avec scrypt (bibliothèque standard, éprouvé), sel aléatoire par mot de passe, comparaison à temps constant."""

import base64
import hashlib
import hmac
import secrets
import unicodedata

SCRYPT_LOG_N = 15  # 32 768 itérations mémoire-dures (~32 Mio) ; les tests le réduisent
SCRYPT_R, SCRYPT_P, SALT_BYTES, KEY_BYTES = 8, 1, 16, 32
MIN_LENGTH, MAX_LENGTH = 12, 128
COMMON = frozenset({
    "password1234", "motdepasse123", "123456789012", "azertyuiop12", "qwertyuiop12", "administrator", "changeme1234",
    "welcome12345", "veriflowx1234", "letmein12345", "passw0rd1234", "iloveyou1234",
})


class PasswordPolicyError(ValueError):
    pass


def _norm(password: str) -> bytes:
    return unicodedata.normalize("NFKC", password).encode("utf-8")


def check_policy(password, username: str = "") -> None:
    if not isinstance(password, str) or not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        raise PasswordPolicyError(f"Le mot de passe doit comporter entre {MIN_LENGTH} et {MAX_LENGTH} caractères.")
    if "\x00" in password:
        raise PasswordPolicyError("Mot de passe invalide.")
    lowered = password.lower()
    if lowered in COMMON or len(set(lowered)) < 5:
        raise PasswordPolicyError("Mot de passe trop courant ou trop répétitif.")
    if username and username.lower() in lowered:
        raise PasswordPolicyError("Le mot de passe ne doit pas contenir l'identifiant.")


def _derive(password: str, salt: bytes, log_n: int, r: int, p: int) -> bytes:
    n = 2 ** log_n
    return hashlib.scrypt(_norm(password), salt=salt, n=n, r=r, p=p, dklen=KEY_BYTES, maxmem=128 * n * r + 1024 * 1024)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    key = _derive(password, salt, SCRYPT_LOG_N, SCRYPT_R, SCRYPT_P)
    b64 = lambda raw: base64.b64encode(raw).decode("ascii")
    return f"scrypt${SCRYPT_LOG_N}${SCRYPT_R}${SCRYPT_P}${b64(salt)}${b64(key)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, log_n, r, p, salt, key = stored.split("$")
        if scheme != "scrypt" or not 10 <= int(log_n) <= 20:
            return False
        expected = base64.b64decode(key)
        candidate = _derive(password, base64.b64decode(salt), int(log_n), int(r), int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate, expected)


_DUMMY = None


def verify_dummy(password: str) -> None:
    """Dépense le même temps qu'une vérification réelle pour un identifiant inconnu (anti-énumération par le temps)."""
    global _DUMMY
    if _DUMMY is None or int(_DUMMY.split("$")[1]) != SCRYPT_LOG_N:
        _DUMMY = hash_password(secrets.token_urlsafe(16))
    verify_password(password, _DUMMY)
