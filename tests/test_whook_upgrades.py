"""Unit tests for Whook Pro upgrades (RiskGuard, TradeJournal, and Dashboard API)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from flask import Flask

from dashboard import create_dashboard_blueprint
from journal import TradeJournal
from risk_guard import RiskGuard, parse_alert_summary


class TestAlertSummaryParser(unittest.TestCase):
    def test_parses_symbol_command_leverage_and_notional(self) -> None:
        summary = parse_alert_summary("// comment\nmyBybit ETHUSDT.P buy 300$ x5")
        self.assertEqual(summary["symbol"], "ETHUSDT")
        self.assertEqual(summary["command"], "buy")
        self.assertEqual(summary["leverage"], 5.0)
        self.assertEqual(summary["notional_usd"], 300.0)
        self.assertEqual(summary["line_count"], 1)


class TestRiskGuardAndJournal(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.config_path = Path(self.tmpdir.name) / "risk_config.json"
        self.db_path = Path(self.tmpdir.name) / "journal.db"
        self.guard = RiskGuard(self.config_path)
        self.journal = TradeJournal(self.db_path)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_dry_run_approves_safe_alert(self) -> None:
        decision = self.guard.evaluate("myAcc BTCUSDT buy 250$ x5", now=100.0)
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.status, "DRY_RUN")
        self.assertTrue(decision.dry_run)

    def test_blocks_excess_leverage_and_notional(self) -> None:
        high_lev = self.guard.evaluate("myAcc BTCUSDT buy 100$ x25", now=100.0)
        self.assertFalse(high_lev.allowed)
        self.assertEqual(high_lev.status, "BLOCKED")

        high_usd = self.guard.evaluate("myAcc BTCUSDT buy 5000$ x2", now=105.0)
        self.assertFalse(high_usd.allowed)
        self.assertEqual(high_usd.status, "BLOCKED")

    def test_cooldown_suppresses_duplicate_alerts(self) -> None:
        first = self.guard.evaluate("myAcc ETHUSDT sell 100$ x3", now=100.0)
        second = self.guard.evaluate("myAcc ETHUSDT sell 100$ x3", now=103.0)
        third = self.guard.evaluate("myAcc ETHUSDT sell 100$ x3", now=115.0)
        self.assertTrue(first.allowed)
        self.assertFalse(second.allowed)
        self.assertIn("cooldown", second.reason.lower())
        self.assertTrue(third.allowed)

    def test_kill_switch_halts_all_orders(self) -> None:
        self.guard.set_kill_switch(True)
        decision = self.guard.evaluate("myAcc SOLUSDT buy 50$ x2", now=200.0)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.status, "KILL_SWITCH")

    def test_symbol_whitelist_and_blocklist(self) -> None:
        self.guard.config.allowed_symbols = ["BTCUSDT"]
        blocked = self.guard.evaluate("myAcc DOGEUSDT buy 50$ x2", now=200.0)
        self.assertFalse(blocked.allowed)
        allowed = self.guard.evaluate("myAcc BTCUSDT buy 50$ x2", now=215.0)
        self.assertTrue(allowed.allowed)

    def test_journal_records_and_aggregates(self) -> None:
        self.journal.record(
            source_ip="127.0.0.1",
            symbol="BTCUSDT",
            command="buy",
            leverage=5.0,
            notional_usd=250.0,
            decision="DRY_RUN",
            reason="ok",
            dry_run=True,
            raw_alert="myAcc BTCUSDT buy 250$ x5",
        )
        stats = self.journal.stats()
        self.assertEqual(stats["total_alerts"], 1)
        self.assertEqual(stats["dry_run_count"], 1)
        recent = self.journal.recent(10)
        self.assertEqual(recent[0]["symbol"], "BTCUSDT")


class TestDashboardBlueprint(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.guard = RiskGuard(Path(self.tmpdir.name) / "risk_config.json")
        self.journal = TradeJournal(Path(self.tmpdir.name) / "journal.db")
        app = Flask(__name__)
        app.register_blueprint(create_dashboard_blueprint(self.guard, self.journal))
        self.client = app.test_client()

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_health_stats_and_simulation_flow(self) -> None:
        health = self.client.get("/health")
        self.assertEqual(health.status_code, 200)
        self.assertTrue(health.get_json()["dry_run"])

        sim = self.client.post("/api/simulate", json={"alert": "demo BTCUSDT buy 200$ x4"})
        self.assertEqual(sim.status_code, 200)
        self.assertEqual(sim.get_json()["status"], "DRY_RUN")

        kill = self.client.post("/api/kill-switch", json={"enabled": True})
        self.assertEqual(kill.status_code, 200)
        self.assertTrue(kill.get_json()["config"]["kill_switch"])

        stats = self.client.get("/api/stats").get_json()
        self.assertEqual(stats["stats"]["total_alerts"], 1)


if __name__ == "__main__":
    unittest.main()
