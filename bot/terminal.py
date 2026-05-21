"""Small terminal formatting helpers (keeps ``cli.py`` readable)."""

from __future__ import annotations

import os
import sys
from collections.abc import Iterable

from colorama import Style


def supports_color() -> bool:
    """Return False when operators disable ANSI styling."""

    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("TERM") == "dumb":
        return False
    return sys.stdout.isatty()


def dim(text: str) -> str:
    """Dim styling for secondary lines (best-effort; respects ``NO_COLOR``)."""

    if not supports_color():
        return text
    return f"{Style.DIM}{text}{Style.RESET_ALL}"


def horizontal_rule(char: str = "-", width: int = 64) -> str:
    """Return a single-line rule for visual section separation."""

    if len(char) != 1:
        raise ValueError("Rule character must be a single character.")
    return char * max(width, 1)


def format_kv_table(rows: Iterable[tuple[str, str]]) -> str:
    """Render aligned key/value rows as a multi-line string."""

    materialized = list(rows)
    if not materialized:
        return ""
    width = max(len(label) for label, _ in materialized)
    lines = [f"  {label.ljust(width)} : {value}" for label, value in materialized]
    return "\n".join(lines)


def status_prefix(kind: str) -> str:
    """Return a short bracketed prefix for machine-friendly grepping."""

    normalized = kind.strip().upper()
    return f"[{normalized}]"
