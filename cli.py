#!/usr/bin/env python3
"""CLI entrypoint for the Binance Futures Testnet trading bot."""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from bot.client import BinanceFuturesClient
from bot.context import get_request_id, set_request_id
from bot.exceptions import (
    BinanceClientError,
    ConfigurationError,
    OrderExecutionError,
    TradingBotError,
    ValidationError,
)
from bot.logging_config import get_logger, setup_logging
from bot.orders import OrderService, summarize_request
from bot.terminal import dim, format_kv_table, horizontal_rule, supports_color
from colorama import Fore, Style
from colorama import init as colorama_init
from dotenv import load_dotenv

EXIT_SUCCESS = 0
EXIT_VALIDATION = 1
EXIT_CONFIGURATION = 2
EXIT_API_FAILURE = 3
EXIT_UNEXPECTED = 4

PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_LOG_PATH = PROJECT_ROOT / "logs" / "trading_bot.log"

logger = get_logger(__name__)

_HINT_ENV = (
    "Hint: copy `.env.example` to `.env` in this folder and set BINANCE_API_KEY / BINANCE_API_SECRET."
)
_HINT_VALIDATE = "Hint: run `python cli.py -h` for argument examples and supported order types."


def render_banner() -> None:
    """Print a concise ASCII banner for recruiter-facing polish."""

    banner = r"""
+==============================================================+
|       Binance Futures Testnet Trading Bot | USDT-M          |
|              Futures Testnet Order CLI                       |
+==============================================================+
"""
    print(color_text(banner.strip("\n"), Fore.CYAN))
    subtitle = "USDT-M perpetual futures • Testnet only • File logs keep stdout clean"
    print(dim(f"  {subtitle}"))
    if supports_color():
        print(dim("  Color: on (set NO_COLOR=1 to disable)"))
    else:
        print(dim("  Color: off (non-tty or NO_COLOR)"))


def color_text(text: str, color: str) -> str:
    """Apply ``color`` using Colorama while respecting NO_COLOR conventions."""

    if os.environ.get("NO_COLOR"):
        return text
    return f"{color}{text}{Style.RESET_ALL}"


def format_section(title: str) -> str:
    """Return a monospace section heading."""

    underline = "-" * max(len(title), 3)
    return f"{title}\n{underline}"


def render_key_values(rows: Iterable[tuple[str, str | None]]) -> None:
    """Pretty-print labelled rows with aligned separators."""

    materialized = [(label, value if value is not None else "-") for label, value in rows]
    print(format_kv_table(materialized))


def render_json_payload(payload: dict[str, Any]) -> None:
    """Serialize API payloads deterministically for terminal review."""

    print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """
    Configure argparse with recruiter-friendly help text.

    Args:
        argv: Optional arguments override for testing harnesses.

    Returns:
        Parsed CLI arguments namespace.
    """

    parser = argparse.ArgumentParser(
        description=(
            "Submit USDT-M futures orders against Binance Futures Testnet using clean architecture "
            "building blocks."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--version",
        action="version",
        version="trading-bot-cli 1.0.0",
    )

    parser.add_argument("--symbol", help="Uppercase futures symbol such as BTCUSDT.")
    parser.add_argument("--side", choices=["BUY", "buy", "SELL", "sell"], help="Order side.")
    parser.add_argument(
        "--type",
        dest="order_type",
        choices=["MARKET", "LIMIT", "STOP_LIMIT", "market", "limit", "stop_limit"],
        help="MARKET, LIMIT, or STOP_LIMIT (maps to Binance STOP).",
    )
    parser.add_argument("--quantity", help="Positive decimal quantity respecting LOT_SIZE filters.")
    parser.add_argument("--price", default=None, help="Limit price for LIMIT / STOP_LIMIT orders.")
    parser.add_argument("--stop-price", dest="stop_price", default=None, help="Trigger price for STOP_LIMIT.")

    parser.add_argument(
        "--timeout",
        type=int,
        default=30,
        help="HTTP timeout (seconds) forwarded to python-binance requests.",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=3,
        help="Maximum retry attempts for transient exchange/network failures.",
    )
    parser.add_argument(
        "--no-ping",
        action="store_true",
        help="Skip the lightweight futures ping performed before orders.",
    )
    parser.add_argument(
        "--ping-only",
        action="store_true",
        help="Verify REST connectivity and exit without submitting orders.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and preview the order payload without submitting to Binance.",
    )
    parser.add_argument(
        "--log-file",
        default=str(DEFAULT_LOG_PATH),
        help="Absolute or relative path for rotating application logs.",
    )

    return parser.parse_args(argv)


def validate_ping_only_conflict(args: argparse.Namespace) -> None:
    """Ensure auxiliary flags remain coherent when ping-only mode is enabled."""

    trade_signals = [
        args.symbol is not None,
        args.side is not None,
        args.order_type is not None,
        args.quantity is not None,
        args.price is not None,
        args.stop_price is not None,
    ]
    if args.ping_only and any(trade_signals):
        raise ValidationError("--ping-only cannot be combined with order arguments.")


def validate_dry_run_conflict(args: argparse.Namespace) -> None:
    """Ensure dry-run is not combined with connectivity-only mode."""

    if args.dry_run and args.ping_only:
        raise ValidationError("--dry-run cannot be combined with --ping-only.")


def validate_trade_arguments(args: argparse.Namespace) -> None:
    """Verify mandatory trading arguments exist prior to orchestration."""

    missing = [
        name
        for name, value in (
            ("--symbol", args.symbol),
            ("--side", args.side),
            ("--type", args.order_type),
            ("--quantity", args.quantity),
        )
        if not value
    ]
    if missing:
        joined = ", ".join(missing)
        raise ValidationError(f"Missing required arguments for trading mode: {joined}")


def load_credentials() -> tuple[str, str]:
    """Pull Binance Futures Testnet credentials from the active environment."""

    api_key = os.getenv("BINANCE_API_KEY", "").strip()
    api_secret = os.getenv("BINANCE_API_SECRET", "").strip()
    if not api_key or not api_secret:
        raise ConfigurationError(
            "BINANCE_API_KEY and BINANCE_API_SECRET must be defined (.env or environment variables)."
        )
    return api_key, api_secret


def orchestrate_ping(client: BinanceFuturesClient) -> dict[str, Any]:
    """Execute ping flow with structured terminal messaging."""

    print(color_text("[*] Calling futures_ping...", Fore.CYAN))
    payload = dict(client.ping())
    print(color_text(format_section("Connectivity Check"), Fore.YELLOW))
    render_json_payload(payload if payload else {"status": "ok"})
    print(color_text("\n[OK] Futures ping acknowledged.", Fore.GREEN))
    return payload


def orchestrate_trade(
    order_service: OrderService,
    client: BinanceFuturesClient | None,
    args: argparse.Namespace,
) -> None:
    """Validate inputs, optionally ping, place orders (or dry-run preview), and render summaries."""

    request = order_service.build_request(
        symbol=args.symbol or "",
        side=args.side or "",
        order_type=args.order_type or "",
        quantity=args.quantity or "",
        price=args.price,
        stop_price=args.stop_price,
    )

    summary_rows = [(key, value) for key, value in summarize_request(request).items()]
    print()
    print(dim(horizontal_rule()))
    print(color_text(format_section("Order Summary"), Fore.YELLOW))
    render_key_values(summary_rows)

    if args.dry_run:
        response = order_service.execute(request, dry_run=True)
        print()
        print(dim(horizontal_rule()))
        print(color_text("[DRY-RUN] Validated order payload", Fore.MAGENTA))
        render_json_payload(dict(response.raw))
        print(color_text("\n[DRY-RUN] No order was submitted.", Fore.MAGENTA))
        print(dim(f"\nLog file: {args.log_file} (request id: {get_request_id()})"))
        return

    if client is None:
        raise ConfigurationError("Live trading requires API credentials and a configured client.")

    if not args.no_ping:
        print(color_text("\n[*] Performing futures ping (lightweight REST check)...", Fore.CYAN))
        orchestrate_ping(client)

    print(color_text("\n[*] Submitting order to Binance Futures Testnet...", Fore.CYAN))
    response = order_service.execute(request)

    print()
    print(dim(horizontal_rule()))
    print(color_text(format_section("Exchange Response"), Fore.YELLOW))
    render_json_payload(dict(response.raw))

    headline = (
        f"Order acknowledged | id={response.order_id or 'n/a'} | status={response.status or 'n/a'}"
    )
    print(color_text(f"\n[OK] SUCCESS - {headline}", Fore.GREEN))
    print(dim(f"\nLog file: {args.log_file} (request id: {get_request_id()})"))


def main(argv: list[str] | None = None) -> int:
    """CLI bootstrapper configuring logging, credentials, and orchestration."""

    colorama_init(autoreset=False)
    args = parse_args(argv)
    set_request_id(uuid.uuid4().hex[:12])

    log_path = Path(args.log_file)
    setup_logging(log_path)
    logger.info("CLI started log_file=%s dry_run=%s", log_path, args.dry_run)

    dotenv_path = PROJECT_ROOT / ".env"
    load_dotenv(dotenv_path)

    render_banner()

    try:
        validate_ping_only_conflict(args)
        validate_dry_run_conflict(args)

        if args.dry_run:
            validate_trade_arguments(args)
            order_service = OrderService()
            orchestrate_trade(order_service, None, args)
            return EXIT_SUCCESS

        api_key, api_secret = load_credentials()

        client = BinanceFuturesClient(
            api_key,
            api_secret,
            timeout_seconds=args.timeout,
            max_retries=args.max_retries,
        )
        order_service = OrderService(client)

        if args.ping_only:
            orchestrate_ping(client)
            print(dim(f"\nLog file: {args.log_file} (request id: {get_request_id()})"))
            return EXIT_SUCCESS

        validate_trade_arguments(args)
        orchestrate_trade(order_service, client, args)
        return EXIT_SUCCESS

    except ConfigurationError as exc:
        logger.error("Configuration failure: %s", exc)
        print(color_text(f"\n[X] Configuration Error: {exc}", Fore.RED), file=sys.stderr)
        print(color_text(f"    {_HINT_ENV}", Fore.RED), file=sys.stderr)
        return EXIT_CONFIGURATION
    except ValidationError as exc:
        logger.warning("Validation failure: %s", exc)
        print(color_text(f"\n[X] Validation Error: {exc}", Fore.RED), file=sys.stderr)
        print(color_text(f"    {_HINT_VALIDATE}", Fore.RED), file=sys.stderr)
        return EXIT_VALIDATION
    except BinanceClientError as exc:
        logger.error("Binance client failure: %s", exc)
        print(color_text(f"\n[X] Binance Client Error: {exc}", Fore.RED), file=sys.stderr)
        return EXIT_API_FAILURE
    except OrderExecutionError as exc:
        logger.error("Order execution failure: %s", exc)
        print(color_text(f"\n[X] Order Execution Error: {exc}", Fore.RED), file=sys.stderr)
        return EXIT_API_FAILURE
    except TradingBotError as exc:
        logger.error("Trading bot failure: %s", exc)
        print(color_text(f"\n[X] Trading Bot Error: {exc}", Fore.RED), file=sys.stderr)
        return EXIT_UNEXPECTED
    except KeyboardInterrupt:
        print(color_text("\nInterrupted by operator.", Fore.YELLOW), file=sys.stderr)
        return EXIT_UNEXPECTED
    except Exception as exc:  # pragma: no cover - defensive guardrail
        logger.exception("Unexpected crash: %s", exc)
        print(color_text(f"\n[X] Unexpected failure: {exc}", Fore.RED), file=sys.stderr)
        return EXIT_UNEXPECTED


if __name__ == "__main__":
    raise SystemExit(main())
