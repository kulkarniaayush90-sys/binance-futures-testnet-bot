"""Thin wrapper around python-binance futures endpoints with observability and retries."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from typing import Any, TypeVar

from binance.client import Client
from binance.exceptions import BinanceAPIException, BinanceRequestException

from bot.exceptions import BinanceClientError
from bot.logging_config import get_logger
from bot.sanitize import redact_mapping

logger = get_logger(__name__)

TESTNET_FUTURES_BASE_URL = "https://testnet.binancefuture.com/fapi"

# Process-wide cache so multiple client instances and dry-run paths share one snapshot.
_exchange_info_cache: Mapping[str, Any] | None = None

_T = TypeVar("_T")


class BinanceFuturesClient:
    """
    Futures Testnet-aware client focused on USDT-M order placement.

    This wrapper centralizes HTTP concerns (timeouts, retries, logging) while preserving
    python-binance ergonomics for downstream orchestration layers.

    Attributes:
        timeout_seconds: Underlying HTTP timeout forwarded to python-binance requests.
        max_retries: Maximum attempts for transient transport/API failures.
    """

    def __init__(
        self,
        api_key: str,
        api_secret: str,
        *,
        timeout_seconds: int = 30,
        max_retries: int = 3,
        backoff_seconds: float = 0.75,
    ) -> None:
        if not api_key.strip() or not api_secret.strip():
            raise BinanceClientError("API credentials must be non-empty strings.")

        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds

        self._client = Client(
            api_key.strip(),
            api_secret.strip(),
            requests_params={"timeout": timeout_seconds},
        )

        # Futures Testnet REST base URL per Binance documentation.
        self._client.FUTURES_URL = TESTNET_FUTURES_BASE_URL

    def ping(self) -> Mapping[str, Any]:
        """
        Verify connectivity with lightweight Futures ping endpoint.

        Returns:
            Parsed JSON mapping returned by Binance.

        Raises:
            BinanceClientError: When ping fails after retries or signals fatal errors.
        """

        def _call() -> Mapping[str, Any]:
            logger.info("Request futures_ping params=%s", redact_mapping({}))
            response = self._client.futures_ping()
            logger.info("Response futures_ping body=%s", self._safe_body(response))
            if isinstance(response, dict):
                return response
            return {"payload": response}

        return self._with_retries("futures_ping", _call)

    def get_exchange_info(self) -> Mapping[str, Any]:
        """
        Fetch USDT-M futures exchange metadata, using an in-memory cache when available.

        The public ``futures_exchange_info`` endpoint powers LOT_SIZE / PRICE_FILTER validation.
        Results are cached for the process lifetime to avoid repeated REST calls per CLI run.

        Returns:
            Full exchange info mapping from Binance Futures Testnet.

        Raises:
            BinanceClientError: When the exchange info request fails after retries.
        """

        global _exchange_info_cache
        if _exchange_info_cache is not None:
            logger.info("futures_exchange_info cache_hit=true")
            return _exchange_info_cache

        def _call() -> Mapping[str, Any]:
            logger.info("Request futures_exchange_info params=%s", redact_mapping({}))
            response = self._client.futures_exchange_info()
            if not isinstance(response, dict):
                raise BinanceClientError("Unexpected futures_exchange_info response shape.")
            logger.info(
                "Response futures_exchange_info symbols_count=%s",
                len(response.get("symbols", [])),
            )
            return response

        payload = self._with_retries("futures_exchange_info", _call)
        _exchange_info_cache = payload
        return payload

    def place_market_order(self, symbol: str, side: str, quantity: str) -> Mapping[str, Any]:
        """
        Submit a MARKET order on USDT-M futures.

        Args:
            symbol: Uppercase futures symbol such as BTCUSDT.
            side: BUY or SELL.
            quantity: Quantity string satisfying exchange filters.

        Returns:
            Raw futures_create_order mapping.

        Raises:
            BinanceClientError: When submission fails irrecoverably.
        """

        params: dict[str, str] = {
            "symbol": symbol,
            "side": side,
            "type": "MARKET",
            "quantity": quantity,
        }

        def _call() -> Mapping[str, Any]:
            logger.info("Request futures_create_order params=%s", redact_mapping(params))
            response = self._client.futures_create_order(**params)
            logger.info("Response futures_create_order body=%s", self._safe_body(response))
            return response

        return self._with_retries("futures_create_order", _call)

    def place_limit_order(self, symbol: str, side: str, quantity: str, price: str) -> Mapping[str, Any]:
        """
        Submit a LIMIT GTC order.

        Args:
            symbol: Futures trading pair symbol.
            side: BUY or SELL.
            quantity: Quantity string satisfying LOT_SIZE filters.
            price: Limit price string satisfying PRICE_FILTER constraints.

        Returns:
            Raw futures_create_order mapping.
        """

        params: dict[str, str] = {
            "symbol": symbol,
            "side": side,
            "type": "LIMIT",
            "timeInForce": "GTC",
            "quantity": quantity,
            "price": price,
        }

        def _call() -> Mapping[str, Any]:
            logger.info("Request futures_create_order params=%s", redact_mapping(params))
            response = self._client.futures_create_order(**params)
            logger.info("Response futures_create_order body=%s", self._safe_body(response))
            return response

        return self._with_retries("futures_create_order", _call)

    def place_stop_limit_order(
        self,
        symbol: str,
        side: str,
        quantity: str,
        price: str,
        stop_price: str,
    ) -> Mapping[str, Any]:
        """
        Submit a STOP (stop-limit) order compatible with Binance Futures nomenclature.

        Args:
            symbol: Futures trading pair symbol.
            side: BUY or SELL.
            quantity: Quantity string satisfying LOT_SIZE filters.
            price: Limit price executed once triggered.
            stop_price: Trigger price evaluated by matching engine.

        Returns:
            Raw futures_create_order mapping.
        """

        params: dict[str, str] = {
            "symbol": symbol,
            "side": side,
            "type": "STOP",
            "timeInForce": "GTC",
            "quantity": quantity,
            "price": price,
            "stopPrice": stop_price,
        }

        def _call() -> Mapping[str, Any]:
            logger.info("Request futures_create_order params=%s", redact_mapping(params))
            response = self._client.futures_create_order(**params)
            logger.info("Response futures_create_order body=%s", self._safe_body(response))
            return response

        return self._with_retries("futures_create_order", _call)

    def _with_retries(self, operation: str, func: Callable[[], _T]) -> _T:
        """
        Execute ``func`` while retrying transient failures with exponential backoff.

        Args:
            operation: Friendly operation label for structured logs.
            func: Parameterless callable wrapping the concrete SDK invocation.

        Returns:
            Successful callable result.

        Raises:
            BinanceClientError: When retries exhaust or fatal exchange errors occur.
        """

        attempt = 0
        last_error: Exception | None = None

        while attempt < self.max_retries:
            attempt += 1
            started = time.perf_counter()
            try:
                result = func()
            except (BinanceAPIException, BinanceRequestException) as exc:
                last_error = exc
                if self._should_retry_exchange_exception(exc) and attempt < self.max_retries:
                    sleep_for = self.backoff_seconds * (2 ** (attempt - 1))
                    logger.warning(
                        "Transient Binance failure during %s (attempt %s/%s, duration_ms=%.2f): %s | "
                        "sleeping %.2fs",
                        operation,
                        attempt,
                        self.max_retries,
                        (time.perf_counter() - started) * 1000,
                        exc,
                        sleep_for,
                    )
                    time.sleep(sleep_for)
                    continue
                logger.exception(
                    "Fatal Binance failure during %s (attempt %s/%s, duration_ms=%.2f): %s",
                    operation,
                    attempt,
                    self.max_retries,
                    (time.perf_counter() - started) * 1000,
                    exc,
                )
                raise BinanceClientError(str(exc)) from exc
            except OSError as exc:
                last_error = exc
                if attempt < self.max_retries:
                    sleep_for = self.backoff_seconds * (2 ** (attempt - 1))
                    logger.warning(
                        "Network failure during %s (attempt %s/%s, duration_ms=%.2f): %s | sleeping %.2fs",
                        operation,
                        attempt,
                        self.max_retries,
                        (time.perf_counter() - started) * 1000,
                        exc,
                        sleep_for,
                    )
                    time.sleep(sleep_for)
                    continue
                logger.exception(
                    "Network failure exhausted retries during %s (attempt %s/%s, duration_ms=%.2f): %s",
                    operation,
                    attempt,
                    self.max_retries,
                    (time.perf_counter() - started) * 1000,
                    exc,
                )
                raise BinanceClientError(str(exc)) from exc
            else:
                duration_ms = (time.perf_counter() - started) * 1000
                logger.info("Completed %s successfully attempt=%s duration_ms=%.2f", operation, attempt, duration_ms)
                return result

        raise BinanceClientError(f"Operation {operation} failed after retries: {last_error}")

    @staticmethod
    def _should_retry_exchange_exception(exc: BinanceAPIException | BinanceRequestException) -> bool:
        """Return True when exchange exceptions appear transient."""

        status_code = getattr(exc, "status_code", None)
        if status_code in {418, 429, 503}:
            return True

        message = str(exc).lower()
        if "too many requests" in message or "service unavailable" in message:
            return True

        code = getattr(exc, "code", None)
        try:
            numeric_code = int(code) if code is not None else None
        except (TypeError, ValueError):
            numeric_code = None

        # Semi-standard throttle indicators surfaced by Binance-compatible gateways.
        if numeric_code in {-1003, -1007}:
            return True

        return False

    @staticmethod
    def _safe_body(payload: Any) -> str:
        """Serialize payloads defensively for structured logs."""

        try:
            return json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
        except TypeError:
            return repr(payload)


def resolve_exchange_info(client: BinanceFuturesClient | None = None) -> Mapping[str, Any]:
    """
    Return cached exchange info, fetching via an authenticated or public client as needed.

    Args:
        client: Optional authenticated wrapper; when provided, its SDK session is reused.

    Returns:
        Cached ``futures_exchange_info`` payload.

    Raises:
        BinanceClientError: When exchange info cannot be retrieved.
    """

    global _exchange_info_cache
    if _exchange_info_cache is not None:
        logger.info("futures_exchange_info cache_hit=true")
        return _exchange_info_cache

    if client is not None:
        return client.get_exchange_info()

    return fetch_public_futures_exchange_info()


def fetch_public_futures_exchange_info() -> Mapping[str, Any]:
    """
    Fetch exchange info using the public REST endpoint (no API keys required).

    Returns:
        Cached exchange info mapping.

    Raises:
        BinanceClientError: When the HTTP request fails.
    """

    global _exchange_info_cache
    if _exchange_info_cache is not None:
        logger.info("futures_exchange_info cache_hit=true")
        return _exchange_info_cache

    logger.info("Request futures_exchange_info mode=public params=%s", {})
    try:
        bare_client = Client("", "", requests_params={"timeout": 30})
        bare_client.FUTURES_URL = TESTNET_FUTURES_BASE_URL
        response = bare_client.futures_exchange_info()
    except (BinanceAPIException, BinanceRequestException, OSError) as exc:
        logger.error("Public futures_exchange_info failed: %s", exc)
        raise BinanceClientError(str(exc)) from exc

    if not isinstance(response, dict):
        raise BinanceClientError("Unexpected public futures_exchange_info response shape.")

    logger.info(
        "Response futures_exchange_info mode=public symbols_count=%s",
        len(response.get("symbols", [])),
    )
    _exchange_info_cache = response
    return response


def clear_exchange_info_cache() -> None:
    """Reset the in-memory exchange info cache (primarily for tests)."""

    global _exchange_info_cache
    _exchange_info_cache = None
