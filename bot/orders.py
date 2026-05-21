"""Order orchestration bridging validators, models, and the futures client."""

from __future__ import annotations

from bot.client import BinanceFuturesClient, resolve_exchange_info
from bot.exceptions import BinanceClientError, OrderExecutionError, ValidationError
from bot.logging_config import get_logger
from bot.models import (
    OrderRequest,
    OrderResponse,
    order_request_to_exchange_payload,
    order_response_from_payload,
)
from bot.validators import (
    validate_order_coherence,
    validate_order_exchange_filters,
    validate_order_type,
    validate_price,
    validate_quantity,
    validate_side,
    validate_stop_price,
    validate_symbol,
)

logger = get_logger(__name__)


class OrderService:
    """
    Encapsulates domain validation and Binance futures routing rules.

    Args:
        client: Authenticated futures wrapper for live orders; optional when only dry-running.
    """

    def __init__(self, client: BinanceFuturesClient | None = None) -> None:
        self._client = client

    def build_request(
        self,
        *,
        symbol: str,
        side: str,
        order_type: str,
        quantity: str,
        price: str | None,
        stop_price: str | None,
        check_exchange_filters: bool = True,
    ) -> OrderRequest:
        """
        Validate CLI inputs and construct an immutable OrderRequest.

        Args:
            check_exchange_filters: When True, validate LOT_SIZE / PRICE_FILTER using exchange info.

        Raises:
            ValidationError: When inputs violate documented constraints or exchange filters.
        """

        normalized_symbol = validate_symbol(symbol)
        normalized_side = validate_side(side)
        normalized_type = validate_order_type(order_type)

        validated_quantity = validate_quantity(quantity)

        requires_price = normalized_type in {"LIMIT", "STOP_LIMIT"}
        requires_stop = normalized_type == "STOP_LIMIT"

        validated_price = validate_price(price, required=requires_price)
        validated_stop = validate_stop_price(stop_price, required=requires_stop)

        validate_order_coherence(normalized_type, validated_price, validated_stop)

        request = OrderRequest(
            symbol=normalized_symbol,
            side=normalized_side,
            order_type=normalized_type,
            quantity=validated_quantity,
            price=validated_price,
            stop_price=validated_stop,
        )

        if check_exchange_filters:
            self._validate_exchange_filters(request)

        return request

    def _validate_exchange_filters(self, request: OrderRequest) -> None:
        """
        Apply Binance-published symbol filters before any submission or dry-run preview.

        Exchange metadata is fetched once per process and cached in ``bot.client``.
        """

        try:
            exchange_info = resolve_exchange_info(self._client)
        except BinanceClientError as exc:
            raise ValidationError(f"Unable to load exchange filters: {exc}") from exc

        logger.info("Validating exchange filters symbol=%s", request.symbol)
        try:
            validate_order_exchange_filters(request, exchange_info)
        except ValidationError:
            logger.warning(
                "Exchange filter validation failed symbol=%s type=%s",
                request.symbol,
                request.order_type,
            )
            raise
        logger.info("Exchange filter validation passed symbol=%s", request.symbol)

    def execute(self, request: OrderRequest, *, dry_run: bool = False) -> OrderResponse:
        """
        Dispatch validated orders to concrete client operations, or preview without submitting.

        Args:
            request: Immutable OrderRequest produced by ``build_request``.
            dry_run: When True, build the exchange payload and return without calling Binance.

        Returns:
            Normalized OrderResponse for downstream formatting layers.

        Raises:
            OrderExecutionError: When routing fails unexpectedly after validation.
        """

        if dry_run:
            return self._execute_dry_run(request)

        if self._client is None:
            raise OrderExecutionError("Live execution requires an authenticated Binance client.")

        logger.info(
            "Executing order symbol=%s side=%s type=%s qty=%s price=%s stop=%s",
            request.symbol,
            request.side,
            request.order_type,
            request.quantity,
            request.price,
            request.stop_price,
        )

        try:
            if request.order_type == "MARKET":
                payload = self._client.place_market_order(request.symbol, request.side, request.quantity)
            elif request.order_type == "LIMIT":
                if request.price is None:
                    raise ValidationError("LIMIT orders require price after validation.")
                payload = self._client.place_limit_order(
                    request.symbol,
                    request.side,
                    request.quantity,
                    request.price,
                )
            elif request.order_type == "STOP_LIMIT":
                if request.price is None or request.stop_price is None:
                    raise ValidationError("STOP_LIMIT orders require price and stop price.")
                payload = self._client.place_stop_limit_order(
                    request.symbol,
                    request.side,
                    request.quantity,
                    request.price,
                    request.stop_price,
                )
            else:
                raise OrderExecutionError(f"Unsupported routed order type: {request.order_type}")
        except BinanceClientError as exc:
            raise OrderExecutionError(str(exc)) from exc
        except ValidationError:
            raise
        except Exception as exc:
            logger.exception("Unhandled failure executing order: %s", exc)
            raise OrderExecutionError(str(exc)) from exc

        return order_response_from_payload(payload)

    def _execute_dry_run(self, request: OrderRequest) -> OrderResponse:
        """
        Validate routing and return the simulated exchange payload without REST submission.

        Args:
            request: Immutable OrderRequest produced by ``build_request``.

        Returns:
            OrderResponse with ``status='DRY_RUN'`` and ``raw`` set to the preview payload.
        """

        payload = order_request_to_exchange_payload(request)
        logger.info(
            "DRY_RUN mode=preview symbol=%s side=%s cli_type=%s payload=%s",
            request.symbol,
            request.side,
            request.order_type,
            payload,
        )
        return OrderResponse(
            order_id=None,
            client_order_id=None,
            symbol=request.symbol,
            status="DRY_RUN",
            raw=payload,
        )


def summarize_request(request: OrderRequest) -> dict[str, str | None]:
    """
    Produce a CLI-friendly dictionary snapshot for banners and summaries.

    Args:
        request: Immutable OrderRequest presented to operators.

    Returns:
        Mapping of human-readable labels to values suitable for printing.
    """

    return {
        "Symbol": request.symbol,
        "Side": request.side,
        "Type": request.order_type,
        "Quantity": request.quantity,
        "Price": request.price,
        "Stop Price": request.stop_price,
    }
