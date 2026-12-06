import base64
import binascii
import hashlib
import hmac
import json
import time
from uuid import uuid4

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
    return _create_token({"sub": user_id}, settings.access_token_ttl_seconds)


def create_evaluator_token() -> tuple[str, int]:
    settings = get_settings()
    return _create_token({"aud": "academic-evaluator", "instance": str(settings.demo_instance_id), "jti": str(uuid4())},
                         settings.evaluator_session_ttl_seconds)


def _create_token(claims: dict, ttl: int) -> tuple[str, int]:
    settings = get_settings()
    claims["exp"] = int(time.time()) + ttl
    payload = _b64encode(json.dumps(claims, separators=(",", ":")).encode())
    signature = hmac.new(
        settings.auth_secret.get_secret_value().encode(), payload.encode(), hashlib.sha256
    ).digest()
    return f"{payload}.{_b64encode(signature)}", ttl


def decode_access_token(token: str) -> int | None:
    payload = _decode_token(token)
    if not payload or "aud" in payload:
        return None
    subject = payload.get("sub")
    return subject if type(subject) is int and subject > 0 else None


def is_evaluator_token(token: str) -> bool:
    settings = get_settings()
    if not settings.evaluator_access:
        return False
    payload = _decode_token(token)
    return bool(payload and payload.get("aud") == "academic-evaluator"
                and payload.get("instance") == str(settings.demo_instance_id))


def _decode_token(token: str) -> dict | None:
    try:
        payload_part, signature_part = token.split(".", maxsplit=1)
        settings = get_settings()
        expected = hmac.new(
            settings.auth_secret.get_secret_value().encode(), payload_part.encode(), hashlib.sha256
        ).digest()
        if not hmac.compare_digest(expected, _b64decode(signature_part)):
            return None
        payload = json.loads(_b64decode(payload_part))
        if not isinstance(payload, dict):
            return None
        expiration = payload.get("exp")
        if type(expiration) is not int or expiration <= int(time.time()):
            return None
        return payload
    except (ValueError, TypeError, binascii.Error, UnicodeDecodeError, json.JSONDecodeError):
        return None
