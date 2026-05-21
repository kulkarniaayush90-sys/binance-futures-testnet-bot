"""Typed domain models shared across validation, orders, and CLI formatting."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class SymbolExchangeFilters:
    """
    Parsed LOT_SIZE and PRICE_FILTER constraints for a single futures symbol.

    Values originate from ``futures_exchange_info`` and are stored as ``Decimal``-friendly
    strings at the boundary; validators convert to ``Decimal`` for arithmetic checks.
    """

    symbol: str
    min_qty: str
    max_qty: str
    step_size: str
    min_price: str
    max_price: str
    tick_size: str


@dataclass(frozen=True)
class OrderRequest:
    """
    Represents a normalized futures order submission intent.

    Attributes:
        symbol: Trading pair symbol (e.g., BTCUSDT).
        side: Order side (BUY or SELL).
        order_type: MARKET, LIMIT, or STOP_LIMIT (maps to Binance STOP).
        quantity: Order quantity expressed as a positive decimal string for API safety.
        price: Limit price (required for LIMIT and STOP_LIMIT).
        stop_price: Trigger price for STOP_LIMIT (Binance STOP orders).
    """

    symbol: str
    side: str
    order_type: str
    quantity: str
    price: str | None = None
    stop_price: str | None = None


@dataclass(frozen=True)
class OrderResponse:
    """
    Normalized snapshot of an exchange acknowledgement for terminal output/logging.

    Attributes:
        order_id: Exchange-assigned identifier when present.
        client_order_id: Client-supplied identifier when present.
        symbol: Trading pair symbol.
        status: Reported order lifecycle status when present.
        raw: Untouched payload returned by the exchange client.
    """

    order_id: str | None
    client_order_id: str | None
    symbol: str | None
    status: str | None
    raw: Mapping[str, Any] = field(default_factory=dict)


def order_request_to_exchange_payload(request: OrderRequest) -> dict[str, str]:
    """
    Build the futures_create_order parameter mapping that would be sent to Binance.

    Mirrors the payloads assembled in ``BinanceFuturesClient`` so dry-run previews match
    live submissions. CLI-facing ``order_type`` STOP_LIMIT maps to exchange type ``STOP``.

    Args:
        request: Validated order intent.

    Returns:
        String-keyed payload suitable for logging and terminal preview.

    Raises:
        ValueError: When ``order_type`` is not supported for payload construction.
    """

    if request.order_type == "MARKET":
        return {
            "symbol": request.symbol,
            "side": request.side,
            "type": "MARKET",
            "quantity": request.quantity,
        }
    if request.order_type == "LIMIT":
        if request.price is None:
            raise ValueError("LIMIT orders require a price for exchange payload construction.")
        return {
            "symbol": request.symbol,
            "side": request.side,
            "type": "LIMIT",
            "timeInForce": "GTC",
            "quantity": request.quantity,
            "price": request.price,
        }
    if request.order_type == "STOP_LIMIT":
        if request.price is None or request.stop_price is None:
            raise ValueError("STOP_LIMIT orders require price and stop price for payload construction.")
        return {
            "symbol": request.symbol,
            "side": request.side,
            "type": "STOP",
            "timeInForce": "GTC",
            "quantity": request.quantity,
            "price": request.price,
            "stopPrice": request.stop_price,
        }
    raise ValueError(f"Unsupported order_type for exchange payload: {request.order_type}")


def order_response_from_payload(payload: Mapping[str, Any]) -> OrderResponse:
    """
    Convert a python-binance futures response mapping into OrderResponse.

    Args:
        payload: Mapping returned by futures order endpoints.

    Returns:
        OrderResponse populated with best-effort fields for UX formatting.
    """

    order_id = payload.get("orderId") or payload.get("order_id")
    return OrderResponse(
        order_id=str(order_id) if order_id is not None else None,
        client_order_id=str(payload["clientOrderId"]) if payload.get("clientOrderId") else None,
        symbol=str(payload["symbol"]) if payload.get("symbol") else None,
        status=str(payload["status"]) if payload.get("status") else None,
        raw=dict(payload),
    )
