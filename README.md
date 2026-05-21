# Binance Futures Testnet Trading Bot (USDT-M)

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![CI](https://github.com/YOUR_USERNAME/binance-futures-testnet-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/YOUR_USERNAME/binance-futures-testnet-bot/actions/workflows/ci.yml)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

**Production-minded Python CLI** for Binance Futures Testnet USDT-M order execution — validation, exchange filters, retries, structured logs, dry-run, and CI.

**REST base:** `https://testnet.binancefuture.com/fapi`

---

## Overview

A focused CLI for placing Testnet futures orders with clear module boundaries (not a full trading platform).

| Layer | Module | Role |
|-------|--------|------|
| CLI | `cli.py`, `bot/terminal.py` | UX, exit codes |
| Validation | `bot/validators.py` | Input + LOT_SIZE / PRICE_FILTER |
| Orchestration | `bot/orders.py` | Build request, dry-run, route orders |
| Infrastructure | `bot/client.py` | SDK, retries, cached `exchange_info` |
| Observability | `bot/logging_config.py`, `bot/context.py` | Rotating logs, `req=` correlation |

**Flow:** CLI args → shape validation → exchange filters → (optional) ping → submit or dry-run.

---

## Architecture

```mermaid
flowchart LR
  CLI[cli.py] --> ORD[orders.py]
  ORD --> VAL[validators.py]
  ORD --> CLT[client.py]
  CLT --> SDK[python-binance]
```

- Exchange access lives in one wrapper (`client.py`).
- Validators stay pure and unit-testable.
- File logs for debugging; stdout stays operator-friendly.

---

## Exchange filters

Loads `futures_exchange_info()` once per process (cached), then checks:

- **Symbol** exists on Testnet
- **LOT_SIZE** — quantity within min/max and aligned to `stepSize`
- **PRICE_FILTER** — prices aligned to `tickSize` (limit + stop)

Uses `Decimal` for step/tick math. Rules in `validators.py`; fetch in `client.py`; invoked from `OrderService.build_request()`.

---

## Dry-run

```powershell
python cli.py --symbol BTCUSDT --side BUY --type MARKET --quantity 0.001 --dry-run
```

Same validation and filters as live mode; prints the payload; **no order submitted**. API keys optional (public exchange info).

---

## Quick start (Windows)

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

| Variable | Purpose |
|----------|---------|
| `BINANCE_API_KEY` | Testnet REST key |
| `BINANCE_API_SECRET` | Testnet REST secret |

```powershell
python cli.py --ping-only
python cli.py --symbol BTCUSDT --side BUY --type MARKET --quantity 0.001 --dry-run
python cli.py --symbol BTCUSDT --side BUY --type MARKET --quantity 0.001
python cli.py --symbol BTCUSDT --side SELL --type LIMIT --quantity 0.001 --price 95000.0
```

---

## Testing & CI

```powershell
pip install -r requirements.txt
ruff check .
pytest -q
# CI-equivalent:
ruff check . ; if ($?) { pytest -q }
```

**22 tests** — validators, order routing, terminal helpers (mocked; no live Testnet in CI).

**GitHub Actions** ([`ci.yml`](.github/workflows/ci.yml)): Ubuntu, Python 3.11, `ruff check .`, `pytest -q` on push/PR to `main`/`master`.

**CI badge** — after publish, replace `YOUR_USERNAME/binance-futures-testnet-bot` in the badge URL at the top of this file.

**Repo layout:** Publish with `cli.py`, `requirements.txt`, and `.github/workflows/ci.yml` at the **repository root**. No `working-directory` override is required.

---

## Logs (examples)

Format: `timestamp | LEVEL | module | req=<id> | message` → `logs/trading_bot.log`

**MARKET (success)**

```text
INFO | __main__ | req=a1b2c3d4e5f6 | CLI started dry_run=False
INFO | bot.orders | req=a1b2c3d4e5f6 | Exchange filter validation passed symbol=BTCUSDT
INFO | bot.client | req=a1b2c3d4e5f6 | Completed futures_ping successfully attempt=1 duration_ms=142.18
INFO | bot.client | req=a1b2c3d4e5f6 | Request futures_create_order params={... type: MARKET ...}
INFO | bot.client | req=a1b2c3d4e5f6 | Completed futures_create_order successfully attempt=1 duration_ms=318.44
```

**LIMIT (success after retry)**

```text
INFO | bot.client | req=f6e5d4c3b2a1 | futures_exchange_info cache_hit=true
INFO | bot.orders | req=f6e5d4c3b2a1 | Exchange filter validation passed symbol=BTCUSDT
WARNING | bot.client | req=f6e5d4c3b2a1 | Transient Binance failure (attempt 1/3, duration_ms=210.55): Too many requests | sleeping 0.75s
INFO | bot.client | req=f6e5d4c3b2a1 | Completed futures_create_order successfully attempt=2 duration_ms=287.91
```

---

## Exit codes

| Code | Meaning |
|-----:|---------|
| `0` | Success |
| `1` | Validation / exchange filters |
| `2` | Missing credentials |
| `3` | Binance / execution error |
| `4` | Unexpected error |

---

## Tradeoffs

- LOT_SIZE + PRICE_FILTER only (not `MIN_NOTIONAL`, etc.).
- Exchange info cached until process exit.
- Testnet only; not mainnet-ready as-is.

---

## Disclaimer

For Binance Futures Testnet learning and API practice. Not financial advice or production trading software.
