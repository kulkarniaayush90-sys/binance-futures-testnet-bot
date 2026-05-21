"""Unit tests for terminal formatting helpers."""

from __future__ import annotations

import pytest

from bot.terminal import format_kv_table, horizontal_rule


def test_horizontal_rule_default_width() -> None:
    assert horizontal_rule() == "-" * 64


def test_horizontal_rule_custom_char_and_width() -> None:
    assert horizontal_rule("=", width=10) == "=========="


def test_horizontal_rule_rejects_multi_character() -> None:
    with pytest.raises(ValueError, match="single character"):
        horizontal_rule("---")


def test_format_kv_table_aligns_columns() -> None:
    rendered = format_kv_table([("Symbol", "BTCUSDT"), ("Side", "BUY")])
    assert "Symbol" in rendered
    assert "BTCUSDT" in rendered
    assert rendered.index("Symbol") < rendered.index("Side")
