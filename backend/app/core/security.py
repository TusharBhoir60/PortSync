import base64
import binascii
import hashlib
import hmac
import json
import time

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import get_settings

_password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    try:
        return _password_hasher.verify(encoded, password)
    except (InvalidHashError, VerifyMismatchError):
        return False


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def create_access_token(user_id: int) -> tuple[str, int]:
    settings = get_settings()
    expires_at = int(time.time()) + settings.access_token_ttl_seconds
    payload = _b64encode(json.dumps({"sub": user_id, "exp": expires_at}, separators=(",", ":")).encode())
    signature = hmac.new(
        settings.auth_secret.get_secret_value().encode(), payload.encode(), hashlib.sha256
    ).digest()
    return f"{payload}.{_b64encode(signature)}", settings.access_token_ttl_seconds


def decode_access_token(token: str) -> int | None:
    try:
        payload_part, signature_part = token.split(".", maxsplit=1)
        settings = get_settings()
        expected = hmac.new(
            settings.auth_secret.get_secret_value().encode(), payload_part.encode(), hashlib.sha256
        ).digest()
        if not hmac.compare_digest(expected, _b64decode(signature_part)):
            return None
        payload = json.loads(_b64decode(payload_part))
        subject = payload.get("sub")
        expiration = payload.get("exp")
        if not isinstance(subject, int) or not isinstance(expiration, int) or expiration <= int(time.time()):
            return None
        return subject
    except (ValueError, TypeError, binascii.Error, UnicodeDecodeError, json.JSONDecodeError):
        return None
