"""SQLite ledger for one exchange and mode."""

import json
import logging
import sqlite3
from pathlib import Path

from .config import Config
from .execution import Fill, SafetyError
from .risk import breached


class State:
    def __init__(self, path: Path, cfg: Config):
        self.cfg = cfg
        self.notifications = False
        self.db = sqlite3.connect(path)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS account(id INTEGER PRIMARY KEY, cash REAL, peak REAL,
            halted INTEGER DEFAULT 0, last INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS positions(coin TEXT PRIMARY KEY, units REAL, cost REAL, peak REAL);
        CREATE TABLE IF NOT EXISTS trades(cid TEXT PRIMARY KEY, candle INTEGER, coin TEXT,
            side TEXT, units REAL, cost REAL, fees TEXT, pnl REAL);
        CREATE TABLE IF NOT EXISTS equity(candle INTEGER PRIMARY KEY, value REAL);
        CREATE TABLE IF NOT EXISTS outbox(message TEXT);
        CREATE TABLE IF NOT EXISTS events(at TEXT DEFAULT CURRENT_TIMESTAMP, message TEXT);
        CREATE TABLE IF NOT EXISTS pending(cid TEXT PRIMARY KEY, coin TEXT, side TEXT, candle INTEGER);
        """)
        self.db.execute(
            "INSERT OR IGNORE INTO account(id,cash,peak) VALUES(1,?,?)",
            (cfg.balance, cfg.balance if cfg.mode == "paper" else 0),
        )
        self.db.commit()

    def account(self) -> tuple:
        return self.db.execute("SELECT cash,peak,halted,last FROM account").fetchone()

    def positions(self) -> dict:
        return {
            k: (q, c, p) for k, q, c, p in self.db.execute("SELECT * FROM positions")
        }

    def queue(self, message: str) -> None:
        if self.notifications:
            self.db.execute("INSERT INTO outbox VALUES(?)", (message,))

    def event(self, message: str) -> None:
        self.queue(message)
        logging.warning(message)
        self.db.execute("INSERT INTO events(message) VALUES(?)", (message,))

    def reconcile(self, balances: dict) -> None:
        """Keep locked assets, cap holdings at actual total, ignore unrelated deposits."""
        total = balances["total"]
        if not isinstance(total, dict) or not isinstance(balances["free"], dict):
            raise SafetyError("Missing spot balance")
        self.db.execute("UPDATE account SET cash=?", (balances["free"].get("USDT", 0),))
        for coin, (qty, cost, _) in self.positions().items():
            actual = total.get(coin, 0)
            if actual == 0:
                self.db.execute("DELETE FROM positions WHERE coin=?", (coin,))
                self.event(f"{coin}: أُغلق المركز محليًا لغياب الرصيد في البورصة")
            elif actual < qty:
                self.db.execute(
                    "UPDATE positions SET units=?, cost=? WHERE coin=?",
                    (actual, cost * actual / qty, coin),
                )

    def settle(self, cid: str, coin: str, side: str, candle: int, fill: Fill) -> None:
        """Apply net base and quote changes together with the order journal."""
        qty = fill.units
        quote_fee = fill.fees.get("USDT", 0)
        base_fee = fill.fees.get(coin, 0)
        pnl = None
        delta = 0.0
        if qty and side == "buy":
            delta = -fill.cost - quote_fee
            self.db.execute(
                "INSERT INTO positions VALUES(?,?,?,0)", (coin, qty - base_fee, -delta)
            )
        elif qty:
            delta = fill.cost - quote_fee
            old, cost, _ = self.positions()[coin]
            left = max(0, old - qty - base_fee)
            pnl = delta - cost * (1 - left / old)
            if left > old * 1e-12:
                self.db.execute(
                    "UPDATE positions SET units=?, cost=? WHERE coin=?",
                    (left, cost * left / old, coin),
                )
            else:
                self.db.execute("DELETE FROM positions WHERE coin=?", (coin,))
        self.db.execute("UPDATE account SET cash=cash+?", (delta,))
        self.db.execute(
            "INSERT INTO trades VALUES(?,?,?,?,?,?,?,?)",
            (cid, candle, coin, side, qty, fill.cost, json.dumps(fill.fees), pnl),
        )
        if qty:
            action = "شراء" if side == "buy" else "بيع"
            detail = "" if pnl is None else f" | الربح والخسارة {pnl:+.2f} USDT"
            self.queue(f"{action} {qty:.10g} {coin} بقيمة {fill.cost:.2f} USDT{detail}")
        else:
            self.queue(f"لم تُنفذ أي كمية من أمر {coin}")
        self.db.execute("DELETE FROM pending WHERE cid=?", (cid,))

    def mark(self, prices: dict, candle: int | None = None) -> tuple:
        cash, peak, halted, _ = self.account()
        exposure = sum(pos[0] * prices[k] for k, pos in self.positions().items())
        equity = cash + exposure
        if not halted and breached(self.cfg, equity, peak):
            halted = True
            self.event("توقف فتح المراكز بسبب تجاوز حد التراجع")
        self.db.execute(
            "UPDATE account SET peak=?,halted=?", (max(peak, equity), int(halted))
        )
        if candle is not None:
            self.db.execute(
                "INSERT OR REPLACE INTO equity VALUES(?,?)", (candle, equity)
            )
        return equity, exposure, halted
