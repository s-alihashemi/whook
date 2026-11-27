# Whook Pro — Risk-Guarded TradingView Crypto Execution Engine

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![License: MIT](https://img.shields.io/badge/License-MIT-green)
![Mode](https://img.shields.io/badge/Default%20Mode-Dry--Run%20Safe-amber)

A hardened, production-oriented TradingView-to-Exchange crypto futures webhook engine featuring a **Pre-Trade Risk Guard**, **Dry-Run Simulation Mode**, **SQLite Signal Audit Journal**, **Real-Time Web Control Center**, **Telegram/Discord Notifications**, and **Docker deployment**.

> **Attribution:** Built on top of the open-source [`germangar/whook`](https://github.com/germangar/whook) CCXT execution core (MIT License), extended with pre-trade risk management, persistence, observability, and containerized deployment.

---

## Key Upgrades & Features

- **Pre-Trade Risk Guard (`risk_guard.py`)**
  - **Dry-Run by Default:** Simulates incoming alerts safely without placing live exchange orders until explicitly switched to Live mode.
  - **Emergency Kill Switch:** Instantly halts all incoming order execution from the web dashboard or REST API (`POST /api/kill-switch`).
  - **Leverage & Notional Caps:** Blocks alerts exceeding configured `max_leverage` or `max_notional_usd`.
  - **Symbol Allowlist / Blocklist:** Restricts trading strictly to approved pairs.
  - **Duplicate Cooldown & Daily Cap:** Prevents TradingView double-fires within `cooldown_seconds` and enforces `max_daily_orders`.
  - **Constant-Time Webhook Secret Auth:** Optional `X-Webhook-Secret` header, query param, or JSON `secret` verification.
- **SQLite Signal Audit Journal (`journal.py`)**
  - Records every alert, source IP, parsed symbol/command/leverage/USD size, risk decision (`DRY_RUN`, `APPROVED`, `BLOCKED`, `KILL_SWITCH`), and timestamp in `whook_journal.db`.
- **Live Web Control Center (`dashboard.py`)**
  - Accessible at `GET /` — dark-mode monitoring dashboard with live stats, Dry-Run/Live & Kill-Switch toggles, built-in **Safe Alert Simulator**, and auto-refreshing Signal Audit Journal.
  - `GET /health` & `GET /api/stats` JSON endpoints for uptime monitoring.
- **Non-Blocking Notifications (`notifier.py`)**
  - Optional Telegram & Discord dispatch via standard-library HTTP without blocking order execution.
- **Multi-Exchange Perpetual Futures Core (`main.py`)**
  - Powered by CCXT for Bybit, KuCoin Futures, Bitget, BingX, CoinEx, OKX, Binance Futures, Phemex, and Kraken Futures.

---

## Architecture

```text
TradingView Alert (Text or JSON + X-Webhook-Secret)
        │
        ▼
  POST /whook (main.py)
        │
        ├──▶ RiskGuard.evaluate() ──▶ [Kill Switch / Cap / Cooldown / Symbol]
        │           │
        │           ▼
        ├──▶ TradeJournal.record() ──▶ SQLite (whook_journal.db)
        │           │
        │           ▼
        ├──▶ AlertNotifier.notify() ─▶ Telegram / Discord (async)
        │           │
        ▼           ▼
   [DRY-RUN?] ──No──▶ CCXT Exchange Execution (main.py)
```

---

## Quick Start

### 1. Local Setup

```bash
pip install -r requirements.txt
cp .env.example .env
```

Create `accounts.json` (never commit real API keys; use exchange Testnet keys first):

```json
[
  {
    "ACCOUNT_ID": "myBybit",
    "EXCHANGE": "bybitdemo",
    "API_KEY": "your_testnet_api_key",
    "SECRET_KEY": "your_testnet_secret_key",
    "PASSWORD": "",
    "MARGIN_MODE": "isolated"
  }
]
```

Run the server:

```bash
python main.py
```

Open the Control Center at `http://localhost:80` (or `http://localhost:8080` with Docker).

### 2. Docker Deployment

```bash
cp .env.example .env
docker compose up -d --build
```

---

## TradingView Alert Syntax

Send plain text or JSON (`{"alert": "...", "secret": "..."}`) to `POST /whook`:

```text
myBybit ETHUSDT buy 250$ x5
myBybit BTCUSDT pos -0.1 x3
myBybit ETHUSDT close 50%
```

---

## Running Tests

```bash
python -m unittest discover -s tests -v
```

---

## Risk Disclaimer

This software is provided for educational, research, and automation engineering purposes only. Cryptocurrency derivatives carry substantial risk of financial loss. Always start in **Dry-Run mode** and test thoroughly on exchange **Testnet** environments before using live API keys, and never enable withdrawal permissions on trading API keys.

## License

MIT License — see [LICENSE](LICENSE) for full details.
