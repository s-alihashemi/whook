"""Web Control Center, Health Endpoint, and Alert Simulator Blueprint for Whook."""

from __future__ import annotations

import time
from typing import Any, Callable

from flask import Blueprint, jsonify, render_template_string, request

from journal import TradeJournal
from risk_guard import RiskGuard

_DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Whook Pro — Execution & Risk Control Center</title>
  <style>
    :root {
      --bg: #0b1020;
      --panel: #131b31;
      --border: #253256;
      --text: #e6ecff;
      --muted: #93a3c7;
      --green: #22c55e;
      --amber: #f59e0b;
      --red: #ef4444;
      --blue: #3b82f6;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0; padding: 24px;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg); color: var(--text);
    }
    .container { max-width: 1180px; margin: 0 auto; }
    header {
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
      gap: 16px; margin-bottom: 24px; padding-bottom: 16px; border-bottom: 1px solid var(--border);
    }
    h1 { margin: 0; font-size: 1.5rem; letter-spacing: -0.02em; }
    .sub { color: var(--muted); font-size: 0.9rem; margin-top: 4px; }
    .controls { display: flex; gap: 10px; flex-wrap: wrap; }
    button {
      border: 1px solid var(--border); border-radius: 8px; padding: 9px 14px;
      font-weight: 600; cursor: pointer; color: var(--text); background: var(--panel);
      transition: transform 0.1s ease, opacity 0.15s ease;
    }
    button:hover { opacity: 0.9; }
    button:active { transform: scale(0.98); }
    .btn-danger { background: rgba(239, 68, 68, 0.18); border-color: var(--red); color: #fecaca; }
    .btn-amber { background: rgba(245, 158, 11, 0.18); border-color: var(--amber); color: #fde68a; }
    .btn-blue { background: rgba(59, 130, 246, 0.22); border-color: var(--blue); color: #dbeafe; }
    .grid {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
      gap: 14px; margin-bottom: 20px;
    }
    .card {
      background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 16px;
    }
    .label { color: var(--muted); font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.04em; }
    .value { font-size: 1.6rem; font-weight: 700; margin-top: 6px; }
    .badge {
      display: inline-block; padding: 4px 10px; border-radius: 999px; font-size: 0.78rem; font-weight: 700;
    }
    .b-dry { background: rgba(245,158,11,0.2); color: #fcd34d; }
    .b-live { background: rgba(34,197,94,0.2); color: #86efac; }
    .b-kill { background: rgba(239,68,68,0.25); color: #fca5a5; }
    .b-ok { background: rgba(59,130,246,0.2); color: #93c5fd; }
    .two-col { display: grid; grid-template-columns: 1.1fr 1fr; gap: 16px; margin-bottom: 20px; }
    @media (max-width: 860px) { .two-col { grid-template-columns: 1fr; } }
    textarea {
      width: 100%; min-height: 76px; background: #0a0f1d; color: var(--text);
      border: 1px solid var(--border); border-radius: 8px; padding: 10px;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.88rem;
      margin: 10px 0;
    }
    table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
    th, td { text-align: left; padding: 10px 8px; border-bottom: 1px solid var(--border); }
    th { color: var(--muted); font-weight: 600; font-size: 0.78rem; text-transform: uppercase; }
    code { background: #0a0f1d; padding: 2px 6px; border-radius: 5px; font-size: 0.83rem; }
    .sim-out { margin-top: 8px; font-size: 0.85rem; color: var(--muted); }
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1>Whook Pro — Control Center</h1>
        <div class="sub">Risk-guarded TradingView-to-Exchange execution monitor</div>
      </div>
      <div class="controls">
        <span id="modeBadge" class="badge b-dry">LOADING...</span>
        <span id="killBadge" class="badge b-ok">ARMED</span>
        <button class="btn-amber" onclick="toggleDryRun()">Toggle Dry-Run / Live</button>
        <button class="btn-danger" onclick="toggleKillSwitch()">Toggle Kill Switch</button>
      </div>
    </header>

    <div class="grid">
      <div class="card"><div class="label">Total Alerts</div><div id="statTotal" class="value">0</div></div>
      <div class="card"><div class="label">Dry-Run Simulated</div><div id="statDry" class="value">0</div></div>
      <div class="card"><div class="label">Live Approved</div><div id="statApproved" class="value">0</div></div>
      <div class="card"><div class="label">Blocked / Halted</div><div id="statBlocked" class="value">0</div></div>
    </div>

    <div class="two-col">
      <div class="card">
        <div class="label">Active Risk Guard Policy</div>
        <div id="policyBox" style="margin-top:10px; line-height:1.7; font-size:0.92rem;"></div>
      </div>
      <div class="card">
        <div class="label">Safe Alert Simulator (Dry-Run Test)</div>
        <textarea id="simInput">myBybit BTCUSDT buy 250$ x5</textarea>
        <button class="btn-blue" onclick="runSimulation()">Simulate Alert</button>
        <div id="simOut" class="sim-out">Runs through RiskGuard &amp; TradeJournal without touching any exchange.</div>
      </div>
    </div>

    <div class="card">
      <div class="label" style="margin-bottom:10px;">Recent Signal Audit Journal</div>
      <div style="overflow-x:auto;">
        <table>
          <thead>
            <tr>
              <th>Time (UTC)</th>
              <th>Symbol</th>
              <th>Command</th>
              <th>Lev / USD</th>
              <th>Decision</th>
              <th>Reason</th>
            </tr>
          </thead>
          <tbody id="journalRows"></tbody>
        </table>
      </div>
    </div>
  </div>

  <script>
    let currentState = null;

    async function refreshStats() {
      const res = await fetch('/api/stats');
      const data = await res.json();
      currentState = data;
      const cfg = data.config;
      const st = data.stats;

      const modeBadge = document.getElementById('modeBadge');
      modeBadge.textContent = cfg.dry_run ? 'DRY-RUN MODE' : 'LIVE MODE';
      modeBadge.className = 'badge ' + (cfg.dry_run ? 'b-dry' : 'b-live');

      const killBadge = document.getElementById('killBadge');
      killBadge.textContent = cfg.kill_switch ? 'KILL SWITCH ON' : 'TRADING ARMED';
      killBadge.className = 'badge ' + (cfg.kill_switch ? 'b-kill' : 'b-ok');

      document.getElementById('statTotal').textContent = st.total_alerts;
      document.getElementById('statDry').textContent = st.dry_run_count;
      document.getElementById('statApproved').textContent = st.approved_count;
      document.getElementById('statBlocked').textContent = st.blocked_count + st.kill_switch_count;

      document.getElementById('policyBox').innerHTML = `
        <div>Max Leverage: <code>${cfg.max_leverage}x</code> &nbsp;|&nbsp; Max Notional: <code>$${cfg.max_notional_usd}</code></div>
        <div>Daily Orders: <code>${cfg.daily_orders_used} / ${cfg.max_daily_orders}</code> &nbsp;|&nbsp; Cooldown: <code>${cfg.cooldown_seconds}s</code></div>
        <div>Secret Auth: <code>${cfg.webhook_secret_configured ? 'Enabled' : 'Disabled'}</code> &nbsp;|&nbsp; Accounts Loaded: <code>${data.accounts_loaded}</code></div>
      `;

      const tbody = document.getElementById('journalRows');
      tbody.innerHTML = data.recent.map(ev => `
        <tr>
          <td>${ev.timestamp_utc}</td>
          <td><code>${ev.symbol}</code></td>
          <td>${ev.command}</td>
          <td>${ev.leverage ? ev.leverage + 'x' : '-'} / ${ev.notional_usd ? '$' + ev.notional_usd : '-'}</td>
          <td><code>${ev.decision}</code></td>
          <td>${ev.reason}</td>
        </tr>
      `).join('') || '<tr><td colspan="6" style="color:#93a3c7;">No signals recorded yet.</td></tr>';
    }

    async function toggleKillSwitch() {
      const next = !(currentState && currentState.config.kill_switch);
      await fetch('/api/kill-switch', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({enabled: next})
      });
      await refreshStats();
    }

    async function toggleDryRun() {
      const next = !(currentState && currentState.config.dry_run);
      await fetch('/api/dry-run', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({enabled: next})
      });
      await refreshStats();
    }

    async function runSimulation() {
      const alertText = document.getElementById('simInput').value;
      const res = await fetch('/api/simulate', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({alert: alertText})
      });
      const data = await res.json();
      document.getElementById('simOut').textContent = `${data.status}: ${data.reason}`;
      await refreshStats();
    }

    refreshStats();
    setInterval(refreshStats, 5000);
  </script>
</body>
</html>
"""


def create_dashboard_blueprint(
    risk_guard: RiskGuard,
    journal: TradeJournal,
    accounts_provider: Callable[[], list[Any]] | None = None,
    uptime_start: float | None = None,
) -> Blueprint:
    """Create a Flask Blueprint exposing the control UI, healthcheck, and risk controls."""
    bp = Blueprint("whook_dashboard", __name__)
    started_at = time.time() if uptime_start is None else uptime_start

    def _account_count() -> int:
        if accounts_provider is None:
            return 0
        try:
            return len(accounts_provider())
        except Exception:
            return 0

    @bp.route("/", methods=["GET"])
    def index():
        return render_template_string(_DASHBOARD_HTML)

    @bp.route("/health", methods=["GET"])
    def health():
        cfg = risk_guard.to_dict()
        return jsonify(
            {
                "status": "ok",
                "uptime_seconds": round(time.time() - started_at, 2),
                "dry_run": cfg["dry_run"],
                "kill_switch": cfg["kill_switch"],
                "accounts_loaded": _account_count(),
            }
        )

    @bp.route("/api/stats", methods=["GET"])
    def api_stats():
        return jsonify(
            {
                "config": risk_guard.to_dict(),
                "stats": journal.stats(),
                "recent": journal.recent(30),
                "accounts_loaded": _account_count(),
            }
        )

    @bp.route("/api/kill-switch", methods=["POST"])
    def api_kill_switch():
        payload = request.get_json(silent=True) or {}
        enabled = bool(payload.get("enabled", True))
        return jsonify({"config": risk_guard.set_kill_switch(enabled)})

    @bp.route("/api/dry-run", methods=["POST"])
    def api_dry_run():
        payload = request.get_json(silent=True) or {}
        enabled = bool(payload.get("enabled", True))
        return jsonify({"config": risk_guard.set_dry_run(enabled)})

    @bp.route("/api/simulate", methods=["POST"])
    def api_simulate():
        payload = request.get_json(silent=True) or {}
        raw_alert = str(payload.get("alert", "")).strip()
        decision = risk_guard.evaluate(raw_alert)
        status = "DRY_RUN" if decision.allowed else decision.status
        journal.record(
            source_ip=request.remote_addr or "simulator",
            symbol=decision.summary.get("symbol", ""),
            command=decision.summary.get("command", ""),
            leverage=decision.summary.get("leverage"),
            notional_usd=decision.summary.get("notional_usd"),
            decision=status,
            reason=decision.reason,
            dry_run=True,
            raw_alert=raw_alert,
        )
        return jsonify(
            {
                "allowed": decision.allowed,
                "status": status,
                "reason": decision.reason,
                "summary": decision.summary,
            }
        )

    return bp
