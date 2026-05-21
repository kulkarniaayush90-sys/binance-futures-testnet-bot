"""Request-scoped context for logging correlation (lightweight, stdlib-only)."""

from __future__ import annotations

import contextvars
from collections.abc import Iterator
from contextlib import contextmanager

_request_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)


def get_request_id() -> str | None:
    """Return the active request correlation id, if any."""

    return _request_id.get()


def set_request_id(value: str | None) -> contextvars.Token[str | None]:
    """Bind ``value`` as the active request id; returns a token for optional reset."""

    return _request_id.set(value)


def reset_request_id(token: contextvars.Token[str | None]) -> None:
    """Restore the previous request id using a token from ``set_request_id``."""

    _request_id.reset(token)


@contextmanager
def request_id_scope(value: str) -> Iterator[None]:
    """Context manager that binds a request id for a scope."""

    token = set_request_id(value)
    try:
        yield
    finally:
        reset_request_id(token)
