"""
Binance Futures Testnet trading bot package.

This package exposes domain models, validation, logging setup, API client
wrappers, and order orchestration logic used by the CLI entrypoint.
"""

from bot.exceptions import (
    BinanceClientError,
    ConfigurationError,
    OrderExecutionError,
    TradingBotError,
    ValidationError,
)

__all__ = [
    "BinanceClientError",
    "ConfigurationError",
    "OrderExecutionError",
    "TradingBotError",
    "ValidationError",
]
