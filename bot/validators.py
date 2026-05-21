"""Input validation helpers used by CLI and order orchestration."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from typing import Any

from bot.exceptions import ValidationError
from bot.logging_config import get_logger
from bot.models import OrderRequest, SymbolExchangeFilters

logger = get_logger(__name__)

_ALLOWED_SIDES = frozenset({"BUY", "SELL"})
_ALLOWED_TYPES = frozenset({"MARKET", "LIMIT", "STOP_LIMIT"})


def validate_symbol(symbol: str) -> str:
    """
    Validate and normalize a futures symbol.

    Rules:
        - Must be non-empty after stripping whitespace.
        - Must be uppercase USDT margined futures symbols ending with USDT.

    Args:
        symbol: Raw symbol supplied by operators.

    Returns:
        Normalized uppercase symbol.

    Raises:
        ValidationError: When symbol rules are violated.
    """

    normalized = symbol.strip().upper()
    if not normalized:
        raise ValidationError("Symbol cannot be empty.")
    if not normalized.endswith("USDT"):
        raise ValidationError("Symbol must end with USDT for USDT-M futures.")
    return normalized


def validate_side(side: str) -> str:
    """
    Validate order side values.

    Args:
        side: Raw side input.

    Returns:
        Normalized uppercase side.

    Raises:
        ValidationError: When side is not BUY or SELL.
    """

    normalized = side.strip().upper()
    if normalized not in _ALLOWED_SIDES:
        raise ValidationError(f"Side must be one of {sorted(_ALLOWED_SIDES)}.")
    return normalized


def validate_order_type(order_type: str) -> str:
    """
    Validate high-level CLI order types prior to Binance mapping.

    Args:
        order_type: MARKET, LIMIT, or STOP_LIMIT.

    Returns:
        Normalized uppercase order type token.

    Raises:
        ValidationError: When order_type is unsupported.
    """

    normalized = order_type.strip().upper()
    if normalized not in _ALLOWED_TYPES:
        raise ValidationError(f"Type must be one of {sorted(_ALLOWED_TYPES)}.")
    return normalized


def validate_quantity(quantity: str) -> str:
    """
    Validate quantity using Decimal semantics to reduce float drift.

    Args:
        quantity: Stringified decimal quantity.

    Returns:
        Canonical string representation suitable for logging/API payloads.

    Raises:
        ValidationError: When parsing fails or quantity is non-positive.
    """

    cleaned = quantity.strip()
    if not cleaned:
        raise ValidationError("Quantity cannot be empty.")
    try:
        value = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValidationError("Quantity must be a positive decimal number.") from exc
    if value <= 0:
        raise ValidationError("Quantity must be greater than zero.")
    return format(value.normalize(), "f")


def validate_price(price: str | None, *, required: bool) -> str | None:
    """
    Validate limit/stop-limit prices.

    Args:
        price: Raw price input from CLI or downstream callers.
        required: Whether absence should be treated as an error.

    Returns:
        Canonical decimal string when provided.

    Raises:
        ValidationError: When constraints fail.
    """

    if price is None or not str(price).strip():
        if required:
            raise ValidationError("Price is required for LIMIT and STOP_LIMIT orders.")
        return None

    cleaned = str(price).strip()
    try:
        value = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValidationError("Price must be a positive decimal number.") from exc
    if value <= 0:
        raise ValidationError("Price must be greater than zero.")
    return format(value.normalize(), "f")


def validate_stop_price(stop_price: str | None, *, required: bool) -> str | None:
    """
    Validate STOP_LIMIT trigger prices mapped to Binance ``stopPrice``.

    Args:
        stop_price: Raw stop price argument from CLI.
        required: Whether absence should fail validation.

    Returns:
        Canonical decimal string when provided.

    Raises:
        ValidationError: When parsing fails or stop price is non-positive.
    """

    if stop_price is None or not str(stop_price).strip():
        if required:
            raise ValidationError("Stop price is required for STOP_LIMIT orders.")
        return None

    cleaned = str(stop_price).strip()
    try:
        value = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValidationError("Stop price must be a positive decimal number.") from exc
    if value <= 0:
        raise ValidationError("Stop price must be greater than zero.")
    return format(value.normalize(), "f")


def validate_order_coherence(order_type: str, price: str | None, stop_price: str | None) -> None:
    """
    Ensure ancillary arguments align with selected order types.

    Args:
        order_type: Normalized MARKET/LIMIT/STOP_LIMIT selection.
        price: Validated optional price string.
        stop_price: Validated optional stop price string.

    Raises:
        ValidationError: When redundant parameters appear or prerequisites missing.
    """

    if order_type == "MARKET":
        if price is not None:
            raise ValidationError("MARKET orders must not include --price.")
        if stop_price is not None:
            raise ValidationError("MARKET orders must not include --stop-price.")
    elif order_type == "LIMIT":
        if stop_price is not None:
            raise ValidationError("LIMIT orders must not include --stop-price.")
        if price is None:
            raise ValidationError("LIMIT orders require --price.")
    elif order_type == "STOP_LIMIT":
        if price is None:
            raise ValidationError("STOP_LIMIT orders require --price.")
        if stop_price is None:
            raise ValidationError("STOP_LIMIT orders require --stop-price.")


def _to_decimal(value: str, *, field_name: str) -> Decimal:
    """Parse a numeric string into ``Decimal`` with a consistent validation error."""

    try:
        return Decimal(value)
    except InvalidOperation as exc:
        raise ValidationError(f"{field_name} must be a valid decimal.") from exc


def _is_step_multiple(value: Decimal, step: Decimal) -> bool:
    """
    Return True when ``value`` is an integer multiple of ``step``.

    Binance LOT_SIZE / PRICE_FILTER rules require quantities and prices to align to
    ``stepSize`` / ``tickSize``. Using ``Decimal`` avoids floating-point residue bugs.
    """

    if step <= 0:
        return True
    quotient = value / step
    return quotient == quotient.to_integral_value()


def extract_symbol_filters(exchange_info: Mapping[str, Any], symbol: str) -> SymbolExchangeFilters:
    """
    Locate a symbol in exchange metadata and parse LOT_SIZE + PRICE_FILTER constraints.

    Args:
        exchange_info: Payload returned by ``futures_exchange_info``.
        symbol: Normalized uppercase symbol (e.g., BTCUSDT).

    Returns:
        Parsed filter snapshot for downstream validation helpers.

    Raises:
        ValidationError: When the symbol is missing or required filters are absent.
    """

    symbols = exchange_info.get("symbols", [])
    if not isinstance(symbols, list):
        raise ValidationError("Exchange info payload is missing a symbols list.")

    for entry in symbols:
        if not isinstance(entry, dict):
            continue
        if entry.get("symbol") != symbol:
            continue

        filters = entry.get("filters", [])
        if not isinstance(filters, list):
            break

        lot: dict[str, str] | None = None
        price: dict[str, str] | None = None
        for raw_filter in filters:
            if not isinstance(raw_filter, dict):
                continue
            filter_type = raw_filter.get("filterType")
            if filter_type == "LOT_SIZE":
                lot = raw_filter
            elif filter_type == "PRICE_FILTER":
                price = raw_filter

        if lot is None or price is None:
            raise ValidationError(f"Symbol {symbol} is missing LOT_SIZE or PRICE_FILTER metadata.")

        return SymbolExchangeFilters(
            symbol=symbol,
            min_qty=str(lot["minQty"]),
            max_qty=str(lot["maxQty"]),
            step_size=str(lot["stepSize"]),
            min_price=str(price["minPrice"]),
            max_price=str(price["maxPrice"]),
            tick_size=str(price["tickSize"]),
        )

    raise ValidationError(f"Unknown futures symbol: {symbol}")


def validate_lot_size(quantity: str, filters: SymbolExchangeFilters) -> None:
    """
    Validate quantity against LOT_SIZE min/max and stepSize.

    Math:
        minQty <= quantity <= maxQty
        (quantity - minQty) must be divisible by stepSize (equivalently quantity % stepSize == 0
        when minQty is itself aligned, which Binance guarantees).

    Raises:
        ValidationError: When quantity violates LOT_SIZE constraints.
    """

    qty = _to_decimal(quantity, field_name="Quantity")
    min_qty = _to_decimal(filters.min_qty, field_name="minQty")
    max_qty = _to_decimal(filters.max_qty, field_name="maxQty")
    step = _to_decimal(filters.step_size, field_name="stepSize")

    if qty < min_qty or qty > max_qty:
        logger.warning(
            "LOT_SIZE range violation symbol=%s quantity=%s min=%s max=%s",
            filters.symbol,
            quantity,
            filters.min_qty,
            filters.max_qty,
        )
        raise ValidationError(
            f"Quantity must be between {filters.min_qty} and {filters.max_qty} (LOT_SIZE)."
        )

    if not _is_step_multiple(qty, step):
        logger.warning(
            "LOT_SIZE step violation symbol=%s quantity=%s stepSize=%s",
            filters.symbol,
            quantity,
            filters.step_size,
        )
        raise ValidationError(f"Quantity does not satisfy LOT_SIZE stepSize={filters.step_size}")


def validate_price_filter(price: str, filters: SymbolExchangeFilters, *, field_label: str = "Price") -> None:
    """
    Validate a price against PRICE_FILTER min/max and tickSize.

    Math:
        minPrice <= price <= maxPrice
        price must be an integer multiple of tickSize.

    Raises:
        ValidationError: When price violates PRICE_FILTER constraints.
    """

    value = _to_decimal(price, field_name=field_label)
    min_price = _to_decimal(filters.min_price, field_name="minPrice")
    max_price = _to_decimal(filters.max_price, field_name="maxPrice")
    tick = _to_decimal(filters.tick_size, field_name="tickSize")

    if value < min_price or value > max_price:
        logger.warning(
            "PRICE_FILTER range violation symbol=%s %s=%s min=%s max=%s",
            filters.symbol,
            field_label,
            price,
            filters.min_price,
            filters.max_price,
        )
        raise ValidationError(
            f"{field_label} must be between {filters.min_price} and {filters.max_price} (PRICE_FILTER)."
        )

    if not _is_step_multiple(value, tick):
        logger.warning(
            "PRICE_FILTER tick violation symbol=%s %s=%s tickSize=%s",
            filters.symbol,
            field_label,
            price,
            filters.tick_size,
        )
        raise ValidationError(f"{field_label} violates PRICE_FILTER tickSize={filters.tick_size}")


def validate_order_exchange_filters(request: OrderRequest, exchange_info: Mapping[str, Any]) -> None:
    """
    Validate an order against Binance-published symbol filters.

    Args:
        request: Normalized order intent after CLI/domain validation.
        exchange_info: Cached ``futures_exchange_info`` mapping.

    Raises:
        ValidationError: When symbol, quantity, or prices violate exchange filters.
    """

    filters = extract_symbol_filters(exchange_info, request.symbol)
    validate_lot_size(request.quantity, filters)

    if request.price is not None:
        validate_price_filter(request.price, filters, field_label="Price")

    if request.stop_price is not None:
        validate_price_filter(request.stop_price, filters, field_label="Stop price")
