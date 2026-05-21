"""Shared pytest fixtures for deterministic, offline-friendly tests."""

from __future__ import annotations

from typing import Any

import pytest

from bot.client import clear_exchange_info_cache


@pytest.fixture(autouse=True)
def _reset_exchange_info_cache() -> Any:
    """Isolate tests that touch the process-wide exchange info cache."""

    clear_exchange_info_cache()
    yield
    clear_exchange_info_cache()


SAMPLE_EXCHANGE_INFO: dict[str, Any] = {
    "timezone": "UTC",
    "symbols": [
        {
            "symbol": "BTCUSDT",
            "status": "TRADING",
            "filters": [
                {
                    "filterType": "LOT_SIZE",
                    "minQty": "0.001",
                    "maxQty": "1000",
                    "stepSize": "0.001",
                },
                {
                    "filterType": "PRICE_FILTER",
                    "minPrice": "0.10",
                    "maxPrice": "1000000",
                    "tickSize": "0.10",
                },
            ],
        }
    ],
}


@pytest.fixture
def sample_exchange_info() -> dict[str, Any]:
    """Minimal exchange metadata for BTCUSDT filter validation tests."""

    return SAMPLE_EXCHANGE_INFO.copy()
