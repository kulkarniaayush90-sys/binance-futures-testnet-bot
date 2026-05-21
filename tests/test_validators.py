"""Unit tests for domain validation and exchange filter rules."""

from __future__ import annotations

import pytest

from bot.exceptions import ValidationError
from bot.models import OrderRequest
from bot.validators import (
    extract_symbol_filters,
    validate_lot_size,
    validate_order_coherence,
    validate_order_exchange_filters,
    validate_price_filter,
    validate_quantity,
    validate_symbol,
)

from tests.conftest import SAMPLE_EXCHANGE_INFO


def test_validate_symbol_accepts_usdt_pair() -> None:
    assert validate_symbol("btcusdt") == "BTCUSDT"


def test_validate_symbol_rejects_non_usdt_suffix() -> None:
    with pytest.raises(ValidationError, match="must end with USDT"):
        validate_symbol("BTCUSD")


def test_validate_quantity_accepts_positive_decimal() -> None:
    assert validate_quantity("0.001") == "0.001"


def test_validate_quantity_rejects_zero() -> None:
    with pytest.raises(ValidationError, match="greater than zero"):
        validate_quantity("0")


def test_market_order_cannot_include_price() -> None:
    with pytest.raises(ValidationError, match="must not include --price"):
        validate_order_coherence("MARKET", price="100", stop_price=None)


def test_stop_limit_requires_stop_price() -> None:
    with pytest.raises(ValidationError, match="require --stop-price"):
        validate_order_coherence("STOP_LIMIT", price="100", stop_price=None)


def test_extract_symbol_filters_parses_btcusdt(sample_exchange_info: dict) -> None:
    filters = extract_symbol_filters(sample_exchange_info, "BTCUSDT")
    assert filters.step_size == "0.001"
    assert filters.tick_size == "0.10"


def test_unknown_symbol_raises(sample_exchange_info: dict) -> None:
    with pytest.raises(ValidationError, match="Unknown futures symbol: BTCABC"):
        extract_symbol_filters(sample_exchange_info, "BTCABC")


def test_lot_size_step_violation(sample_exchange_info: dict) -> None:
    filters = extract_symbol_filters(sample_exchange_info, "BTCUSDT")
    with pytest.raises(ValidationError, match="stepSize=0.001"):
        validate_lot_size("0.0015", filters)


def test_price_filter_tick_violation(sample_exchange_info: dict) -> None:
    filters = extract_symbol_filters(sample_exchange_info, "BTCUSDT")
    with pytest.raises(ValidationError, match="tickSize=0.10"):
        validate_price_filter("95000.05", filters)


def test_validate_order_exchange_filters_accepts_valid_market() -> None:
    request = OrderRequest(
        symbol="BTCUSDT",
        side="BUY",
        order_type="MARKET",
        quantity="0.001",
    )
    validate_order_exchange_filters(request, SAMPLE_EXCHANGE_INFO)
