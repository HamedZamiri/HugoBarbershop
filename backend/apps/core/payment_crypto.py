import json

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


def _fernet():
    key = getattr(settings, "PAYMENT_ENCRYPTION_KEY", "")
    if not key:
        raise ImproperlyConfigured(
            "PAYMENT_ENCRYPTION_KEY is missing from the environment."
        )
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise ImproperlyConfigured(
            "PAYMENT_ENCRYPTION_KEY is invalid."
        ) from exc


def encrypt_credentials(credentials):
    if not isinstance(credentials, dict):
        raise TypeError("Credentials must be a dictionary.")
    payload = json.dumps(
        credentials, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    return _fernet().encrypt(payload).decode("ascii")


def decrypt_credentials(encrypted_value):
    if not encrypted_value:
        return {}
    try:
        payload = _fernet().decrypt(encrypted_value.encode("ascii"))
        result = json.loads(payload.decode("utf-8"))
    except (InvalidToken, ValueError, UnicodeDecodeError) as exc:
        raise ImproperlyConfigured(
            "Gateway credentials could not be decrypted. Check the encryption key."
        ) from exc
    if not isinstance(result, dict):
        raise ImproperlyConfigured("Stored gateway credentials have an invalid format.")
    return result