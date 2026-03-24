"""Hashing helpers."""

from __future__ import annotations

import hashlib
import hmac


def sha256_hexdigest(value: str) -> str:
    """Return a stable SHA-256 hex digest."""

    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def hmac_hexdigest(secret: str, value: str, length: int = 12) -> str:
    """Return a truncated HMAC digest."""

    digest = hmac.new(secret.encode("utf-8"), value.encode("utf-8"), hashlib.sha256)
    return digest.hexdigest()[:length]

