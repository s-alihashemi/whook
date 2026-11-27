"""Optional non-blocking Telegram & Discord notifications for Whook."""

from __future__ import annotations

import json
import os
import threading
import urllib.error
import urllib.request


class AlertNotifier:
    """Dispatches formatted alert notifications without blocking the webhook loop."""

    def __init__(self) -> None:
        self.telegram_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        self.telegram_chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
        self.discord_webhook = os.getenv("DISCORD_WEBHOOK_URL", "").strip()

    @property
    def enabled(self) -> bool:
        return bool((self.telegram_token and self.telegram_chat_id) or self.discord_webhook)

    def notify(self, title: str, message: str) -> None:
        if not self.enabled:
            return
        thread = threading.Thread(
            target=self._send_all,
            args=(f"[{title}] {message}",),
            daemon=True,
        )
        thread.start()

    def _post_json(self, url: str, payload: dict) -> None:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "whook-pro"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5):
                pass
        except (urllib.error.URLError, TimeoutError, OSError):
            pass

    def _send_all(self, text: str) -> None:
        if self.telegram_token and self.telegram_chat_id:
            url = f"https://api.telegram.org/bot{self.telegram_token}/sendMessage"
            self._post_json(url, {"chat_id": self.telegram_chat_id, "text": text})
        if self.discord_webhook:
            self._post_json(self.discord_webhook, {"content": text})
