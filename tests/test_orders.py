"""Unit tests for order orchestration and client routing."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from bot.exceptions import BinanceClientError, OrderExecutionError, ValidationError
from bot.models import OrderRequest
from bot.orders import OrderService

from tests.conftest import SAMPLE_EXCHANGE_INFO


@pytest.fixture
def mock_client() -> MagicMock:
    client = MagicMock()
    client.get_exchange_info.return_value = SAMPLE_EXCHANGE_INFO
    client.place_market_order.return_value = {
        "orderId": 1,
        "clientOrderId": "abc",
        "symbol": "BTCUSDT",
        "status": "NEW",
    }
    client.place_limit_order.return_value = {
        "orderId": 2,
        "clientOrderId": "def",
        "symbol": "BTCUSDT",
        "status": "NEW",
    }
    client.place_stop_limit_order.return_value = {
        "orderId": 3,
        "clientOrderId": "ghi",
        "symbol": "BTCUSDT",
        "status": "NEW",
    }
    return client


def test_market_order_routes_to_place_market_order(mock_client: MagicMock) -> None:
    service = OrderService(mock_client)
    request = OrderRequest(
        symbol="BTCUSDT",
        side="BUY",
        order_type="MARKET",
        quantity="0.001",
    )

    response = service.execute(request)

    mock_client.place_market_order.assert_called_once_with("BTCUSDT", "BUY", "0.001")
    mock_client.place_limit_order.assert_not_called()
    assert response.order_id == "1"


def test_limit_order_routes_to_place_limit_order(mock_client: MagicMock) -> None:
    service = OrderService(mock_client)
    request = OrderRequest(
        symbol="BTCUSDT",
        side="SELL",
        order_type="LIMIT",
        quantity="0.001",
        price="95000.0",
    )

    service.execute(request)

    mock_client.place_limit_order.assert_called_once_with("BTCUSDT", "SELL", "0.001", "95000.0")


def test_stop_limit_order_routes_to_place_stop_limit_order(mock_client: MagicMock) -> None:
    service = OrderService(mock_client)
    request = OrderRequest(
        symbol="BTCUSDT",
        side="BUY",
        order_type="STOP_LIMIT",
        quantity="0.001",
        price="91000.0",
        stop_price="91500.0",
    )

    service.execute(request)

    mock_client.place_stop_limit_order.assert_called_once_with(
        "BTCUSDT", "BUY", "0.001", "91000.0", "91500.0"
    )


def test_binance_client_error_becomes_order_execution_error(mock_client: MagicMock) -> None:
    mock_client.place_market_order.side_effect = BinanceClientError("API down")
    service = OrderService(mock_client)
    request = OrderRequest(
        symbol="BTCUSDT",
        side="BUY",
        order_type="MARKET",
        quantity="0.001",
    )

    with pytest.raises(OrderExecutionError, match="API down"):
        service.execute(request)


def test_build_request_skips_exchange_filters_when_disabled(mock_client: MagicMock) -> None:
    service = OrderService(mock_client)
    request = service.build_request(
        symbol="BTCUSDT",
        side="BUY",
        order_type="MARKET",
        quantity="0.001",
        price=None,
        stop_price=None,
        check_exchange_filters=False,
    )
    assert request.symbol == "BTCUSDT"
    mock_client.get_exchange_info.assert_not_called()


def test_build_request_applies_exchange_filters(mock_client: MagicMock) -> None:
    service = OrderService(mock_client)
    with pytest.raises(ValidationError, match="stepSize"):
        service.build_request(
            symbol="BTCUSDT",
            side="BUY",
            order_type="MARKET",
            quantity="0.0015",
            price=None,
            stop_price=None,
            check_exchange_filters=True,
        )
    mock_client.get_exchange_info.assert_called_once()


def test_dry_run_does_not_call_order_endpoints(mock_client: MagicMock) -> None:
    service = OrderService(mock_client)
    request = OrderRequest(
        symbol="BTCUSDT",
        side="BUY",
        order_type="MARKET",
        quantity="0.001",
    )

    response = service.execute(request, dry_run=True)

    mock_client.place_market_order.assert_not_called()
    assert response.status == "DRY_RUN"
