"""AES-256 Fernet field encryption and SHA-256 payload hashing utilities."""

import base64
from functools import lru_cache
import hashlib
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


def _derive_fernet_key(raw_key: str) -> bytes:
    """Validate an existing Fernet key or deterministically derive a 32-byte url-safe base64 key."""
    candidate = raw_key.strip().encode("utf-8")
    try:
        Fernet(candidate)
        return candidate
    except Exception:
        digest = hashlib.sha256(candidate).digest()
        return base64.urlsafe_b64encode(digest)


@lru_cache
def _get_cipher() -> Fernet:
    settings = get_settings()
    return Fernet(_derive_fernet_key(settings.ENCRYPTION_KEY))


def encrypt_field(plaintext: Optional[str]) -> Optional[str]:
    """Encrypt a sensitive text field with Fernet before persistence."""
    if plaintext is None:
        return None
    return _get_cipher().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_field(ciphertext: Optional[str]) -> Optional[str]:
    """Decrypt a stored Fernet ciphertext at the authorized API response layer."""
    if ciphertext is None:
        return None
    try:
        return _get_cipher().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return "[INTEGRITY_ERROR: INVALID_ENCRYPTION_KEY_OR_CORRUPTED_TOKEN]"


def hash_payload(payload: str | bytes) -> str:
    """Compute canonical SHA-256 hex digest for payload integrity & audit verification."""
    raw = payload.encode("utf-8") if isinstance(payload, str) else payload
    return hashlib.sha256(raw).hexdigest()
