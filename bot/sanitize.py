"""Defensive redaction helpers for logs (keys only; never log secrets on purpose)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

_SENSITIVE_KEY_FRAGMENTS: tuple[str, ...] = (
    "secret",
    "apikey",
    "api_key",
    "password",
    "passphrase",
    "token",
    "authorization",
    "listenkey",
    "listen_key",
)


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower().replace("-", "_")
    return any(fragment in lowered for fragment in _SENSITIVE_KEY_FRAGMENTS)


def redact_mapping(mapping: Mapping[str, Any]) -> dict[str, Any]:
    """
    Return a shallow copy of ``mapping`` with obviously sensitive keys redacted.

    This is a safety net for accidental logging mistakes, not a substitute for never
    logging credentials in the first place.
    """

    redacted: dict[str, Any] = {}
    for key, value in mapping.items():
        if _is_sensitive_key(str(key)):
            redacted[str(key)] = "[REDACTED]"
        else:
            redacted[str(key)] = value
    return redacted
