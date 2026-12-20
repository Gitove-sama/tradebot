"""Optional private Telegram messages. Never log HTTP exceptions or URLs."""

import logging
import os
import time

import requests

from .state import State

TAGS = {"paper": "محاكاة", "testnet": "تجريبي", "live": "حقيقي"}


def positions(state: State) -> str:
    lines = [
        f"{coin}  {qty:.10g} | التكلفة {cost:.2f} USDT"
        for coin, (qty, cost, _) in state.positions().items()
    ]
    return "\n".join(lines) or "لا توجد مراكز مفتوحة"


def summary(state: State) -> str:
    """Read only the last committed local account data."""
    cash, peak, halted, _ = state.account()
    row = state.db.execute(
        "SELECT value FROM equity ORDER BY candle DESC LIMIT 1"
    ).fetchone()
    value = row[0] if row else cash
    flag = "متوقف" if halted else "مسموح"
    return (
        f"{state.cfg.exchange} | المتاح {cash:.2f} USDT\n"
        f"آخر تقييم {value:.2f} | القمة {peak:.2f} USDT\n"
        f"المراكز {len(state.positions())} | فتح مراكز جديدة {flag}"
    )


class Telegram:
    def __init__(self, mode: str, demo: bool = False):
        self.tag = TAGS[mode]
        self.chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()
        self._token = os.getenv("TELEGRAM_TOKEN", "").strip()
        self.enabled = bool(
            not demo and self._token and self.chat.isdecimal() and int(self.chat) > 0
        )
        if not demo and not self.enabled and (self.chat or self._token):
            logging.warning("Check TELEGRAM_TOKEN and private TELEGRAM_CHAT_ID")
        self.next_send = 0.0
        self.offset = 0

    def _request(self, method: str, payload: dict) -> dict:
        try:
            response = requests.post(
                f"https://api.telegram.org/bot{self._token}/{method}",
                json=payload,
                timeout=5,
                allow_redirects=False,
            )
            body = response.json()
            if body.get("ok"):
                return body
            delay = body.get("parameters", {}).get("retry_after", 10)
            self.next_send = time.monotonic() + max(1, int(delay))
        except (requests.RequestException, ValueError, TypeError, AttributeError):
            pass
        logging.warning("Telegram unavailable")
        return {}

    def send(self, message: str) -> bool:
        if not self.enabled:
            return False
        delay = self.next_send - time.monotonic()
        if delay > 1.1:
            return False
        if delay > 0:
            time.sleep(delay)
        self.next_send = time.monotonic() + 1.05
        return bool(
            self._request(
                "sendMessage", {"chat_id": self.chat, "text": f"[{self.tag}] {message}"}
            )
        )

    def flush(self, state: State) -> None:
        """Deliver committed notifications outside order transactions."""
        if not self.enabled:
            return
        for key, message in state.db.execute(
            "SELECT rowid,message FROM outbox ORDER BY rowid LIMIT 15"
        ).fetchall():
            if not self.send(message):
                break
            with state.db:
                state.db.execute("DELETE FROM outbox WHERE rowid=?", (key,))

    def poll(self, state: State) -> None:
        if not self.enabled:
            return
        body = self._request(
            "getUpdates",
            {"offset": self.offset, "timeout": 0, "allowed_updates": ["message"]},
        )
        replies = {}
        for update in body.get("result", []):
            self.offset = update["update_id"] + 1
            msg = update.get("message", {})
            chat = msg.get("chat", {})
            if (
                chat.get("type") != "private"
                or str(chat.get("id")) != self.chat
                or str(msg.get("from", {}).get("id")) != self.chat
            ):
                continue
            command = msg.get("text", "").strip()
            if command in ("/status", "/positions"):
                replies[command] = summary if command == "/status" else positions
        for render in replies.values():
            self.send(render(state))


def chat_ids() -> None:
    """Show private chat IDs for setup without displaying tokens or messages."""
    from .config import load

    load()
    telegram = Telegram("paper")
    if not telegram._token:
        raise SystemExit("Set TELEGRAM_TOKEN in .env")
    response = telegram._request("getUpdates", {"timeout": 0})
    ids = set()
    for update in response.get("result", []):
        chat = update.get("message", {}).get("chat", {})
        if chat.get("type") == "private":
            ids.add(chat["id"])
    print(sorted(ids) if ids else "No private messages found")


if __name__ == "__main__":
    chat_ids()
