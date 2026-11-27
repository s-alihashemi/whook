"""Risk Guard and Pre-Trade Safety Engine for Whook."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_LEVERAGE_RE = re.compile(r"(?:^|\s)(?:x(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)x)(?:\s|$)", re.IGNORECASE)
_USD_RE = re.compile(r"(?:^|\s)(\d+(?:\.\d+)?)\s*\$(?:\s|$)")
_SYMBOL_RE = re.compile(r"\b([A-Z0-9]{2,12}(?:/USDT(?::USDT)?|USDT(?:\.P)?|/USD|USD))\b", re.IGNORECASE)
_COMMANDS = ("buy", "sell", "position", "pos", "close", "changeleverage")


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def normalize_symbol(symbol: str) -> str:
    """Normalize TradingView or CCXT symbol strings into a compact uppercase ticker."""
    cleaned = symbol.strip().upper().replace(".P", "").replace(":USDT", "")
    if "/" in cleaned:
        return cleaned.replace("/", "")
    return cleaned


def parse_alert_summary(raw_alert: str) -> dict[str, Any]:
    """Extract symbol, command, leverage, and USD notional hints from a Whook alert string."""
    lines = [
        ln.strip()
        for ln in raw_alert.splitlines()
        if ln.strip() and not ln.strip().startswith("//")
    ]
    if not lines:
        return {"symbol": "", "command": "", "leverage": None, "notional_usd": None, "line_count": 0}

    first = lines[0]
    lower_tokens = first.lower().split()

    symbol_match = _SYMBOL_RE.search(first)
    symbol = normalize_symbol(symbol_match.group(1)) if symbol_match else ""

    command = ""
    for tok in lower_tokens:
        if tok in _COMMANDS:
            command = "position" if tok == "pos" else tok
            break
        if tok.startswith("cancel:"):
            command = "cancel"
            break
        if tok.startswith("limit:"):
            command = "limit"
            break

    lev_match = _LEVERAGE_RE.search(first)
    leverage = float(lev_match.group(1) or lev_match.group(2)) if lev_match else None

    usd_match = _USD_RE.search(first)
    notional_usd = float(usd_match.group(1)) if usd_match else None

    return {
        "symbol": symbol,
        "command": command or "unknown",
        "leverage": leverage,
        "notional_usd": notional_usd,
        "line_count": len(lines),
    }


@dataclass
class RiskConfig:
    """Persistent and environment-overridable pre-trade risk limits."""

    dry_run: bool = True
    kill_switch: bool = False
    max_notional_usd: float = 1000.0
    max_leverage: float = 10.0
    max_daily_orders: int = 50
    cooldown_seconds: int = 10
    allowed_symbols: list[str] = field(default_factory=list)
    blocked_symbols: list[str] = field(default_factory=list)
    webhook_secret: str = ""

    @classmethod
    def load(cls, path: str | Path = "risk_config.json") -> "RiskConfig":
        cfg = cls()
        config_path = Path(path)
        if config_path.exists():
            try:
                data = json.loads(config_path.read_text(encoding="utf-8"))
                for key in asdict(cfg):
                    if key in data and data[key] is not None:
                        setattr(cfg, key, data[key])
            except (OSError, json.JSONDecodeError):
                pass

        cfg.dry_run = _env_bool("WHOOK_DRY_RUN", cfg.dry_run)
        cfg.kill_switch = _env_bool("WHOOK_KILL_SWITCH", cfg.kill_switch)
        cfg.max_notional_usd = _env_float("WHOOK_MAX_NOTIONAL_USD", cfg.max_notional_usd)
        cfg.max_leverage = _env_float("WHOOK_MAX_LEVERAGE", cfg.max_leverage)
        cfg.max_daily_orders = _env_int("WHOOK_MAX_DAILY_ORDERS", cfg.max_daily_orders)
        cfg.cooldown_seconds = _env_int("WHOOK_COOLDOWN_SECONDS", cfg.cooldown_seconds)
        if os.getenv("WHOOK_WEBHOOK_SECRET") is not None:
            cfg.webhook_secret = os.getenv("WHOOK_WEBHOOK_SECRET", "")
        return cfg

    def save(self, path: str | Path = "risk_config.json") -> None:
        data = asdict(self)
        # Never persist secrets sourced exclusively from environment variables back to disk.
        if os.getenv("WHOOK_WEBHOOK_SECRET"):
            data["webhook_secret"] = ""
        Path(path).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


@dataclass
class RiskDecision:
    """Result of evaluating an incoming alert against active RiskConfig rules."""

    allowed: bool
    status: str  # APPROVED | DRY_RUN | BLOCKED | KILL_SWITCH
    reason: str
    dry_run: bool
    summary: dict[str, Any]


class RiskGuard:
    """Thread-safe pre-trade risk gatekeeper for incoming webhook alerts."""

    def __init__(self, config_path: str | Path = "risk_config.json") -> None:
        self.config_path = Path(config_path)
        self.config = RiskConfig.load(self.config_path)
        self._lock = threading.RLock()
        self._recent_hashes: dict[str, float] = {}
        self._daily_date: str = self._today_utc()
        self._daily_orders: int = 0

    @staticmethod
    def _today_utc() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def _roll_daily_counter(self) -> None:
        today = self._today_utc()
        if today != self._daily_date:
            self._daily_date = today
            self._daily_orders = 0

    def verify_secret(self, provided_secret: str | None) -> bool:
        """Verify optional shared webhook secret using constant-time comparison."""
        with self._lock:
            expected = self.config.webhook_secret.strip()
            if not expected:
                return True
            if not provided_secret:
                return False
            return hmac.compare_digest(expected, provided_secret.strip())

    def set_kill_switch(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            self.config.kill_switch = bool(enabled)
            self.config.save(self.config_path)
            return self.to_dict()

    def set_dry_run(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            self.config.dry_run = bool(enabled)
            self.config.save(self.config_path)
            return self.to_dict()

    def to_dict(self) -> dict[str, Any]:
        with self._lock:
            self._roll_daily_counter()
            data = asdict(self.config)
            data["webhook_secret_configured"] = bool(data.pop("webhook_secret", ""))
            data["daily_orders_used"] = self._daily_orders
            return data

    def evaluate(self, raw_alert: str, *, now: float | None = None) -> RiskDecision:
        """Validate an incoming alert against kill-switch, symbol, leverage, notional, daily, and cooldown rules."""
        ts = time.time() if now is None else now
        summary = parse_alert_summary(raw_alert)

        with self._lock:
            self._roll_daily_counter()

            if summary["line_count"] == 0:
                return RiskDecision(
                    allowed=False,
                    status="BLOCKED",
                    reason="Alert contains no executable lines.",
                    dry_run=self.config.dry_run,
                    summary=summary,
                )

            if self.config.kill_switch:
                return RiskDecision(
                    allowed=False,
                    status="KILL_SWITCH",
                    reason="Emergency kill switch is active; all incoming orders are halted.",
                    dry_run=self.config.dry_run,
                    summary=summary,
                )

            symbol = summary["symbol"]
            if symbol:
                blocked = {normalize_symbol(s) for s in self.config.blocked_symbols}
                if symbol in blocked:
                    return RiskDecision(
                        allowed=False,
                        status="BLOCKED",
                        reason=f"Symbol {symbol} is on the blocked list.",
                        dry_run=self.config.dry_run,
                        summary=summary,
                    )

                if self.config.allowed_symbols:
                    allowed_set = {normalize_symbol(s) for s in self.config.allowed_symbols}
                    if symbol not in allowed_set:
                        return RiskDecision(
                            allowed=False,
                            status="BLOCKED",
                            reason=f"Symbol {symbol} is not in the allowed whitelist.",
                            dry_run=self.config.dry_run,
                            summary=summary,
                        )

            leverage = summary["leverage"]
            if leverage is not None and self.config.max_leverage > 0 and leverage > self.config.max_leverage:
                return RiskDecision(
                    allowed=False,
                    status="BLOCKED",
                    reason=f"Leverage {leverage:g}x exceeds max allowed {self.config.max_leverage:g}x.",
                    dry_run=self.config.dry_run,
                    summary=summary,
                )

            notional = summary["notional_usd"]
            if notional is not None and self.config.max_notional_usd > 0 and notional > self.config.max_notional_usd:
                return RiskDecision(
                    allowed=False,
                    status="BLOCKED",
                    reason=f"Order notional ${notional:g} exceeds max allowed ${self.config.max_notional_usd:g}.",
                    dry_run=self.config.dry_run,
                    summary=summary,
                )

            if self.config.max_daily_orders > 0 and self._daily_orders >= self.config.max_daily_orders:
                return RiskDecision(
                    allowed=False,
                    status="BLOCKED",
                    reason=f"Daily order limit reached ({self.config.max_daily_orders}).",
                    dry_run=self.config.dry_run,
                    summary=summary,
                )

            if self.config.cooldown_seconds > 0:
                normalized_text = " ".join(raw_alert.split()).lower()
                digest = hashlib.sha256(normalized_text.encode("utf-8")).hexdigest()
                prev_ts = self._recent_hashes.get(digest)
                if prev_ts is not None and (ts - prev_ts) < self.config.cooldown_seconds:
                    remaining = round(self.config.cooldown_seconds - (ts - prev_ts), 1)
                    return RiskDecision(
                        allowed=False,
                        status="BLOCKED",
                        reason=f"Duplicate alert suppressed by cooldown ({remaining}s remaining).",
                        dry_run=self.config.dry_run,
                        summary=summary,
                    )
                self._recent_hashes[digest] = ts
                # Prune expired hashes to keep memory bounded.
                cutoff = ts - self.config.cooldown_seconds
                self._recent_hashes = {k: v for k, v in self._recent_hashes.items() if v >= cutoff}

            self._daily_orders += 1
            if self.config.dry_run:
                return RiskDecision(
                    allowed=True,
                    status="DRY_RUN",
                    reason="Passed all risk checks; simulated in dry-run mode (no exchange order sent).",
                    dry_run=True,
                    summary=summary,
                )

            return RiskDecision(
                allowed=True,
                status="APPROVED",
                reason="Passed all risk checks and routed to exchange execution.",
                dry_run=False,
                summary=summary,
            )
