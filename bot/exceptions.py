"""Application-specific exception hierarchy for predictable error handling."""


class TradingBotError(Exception):
    """Base exception for all trading bot failures."""

    pass


class ConfigurationError(TradingBotError):
    """Raised when mandatory runtime configuration is absent or malformed."""

    pass


class ValidationError(TradingBotError):
    """Raised when user input or domain constraints fail validation."""

    pass


class BinanceClientError(TradingBotError):
    """Raised when the Binance API client cannot complete a request."""

    pass


class OrderExecutionError(TradingBotError):
    """Raised when validated orders fail during submission or execution."""

    pass
