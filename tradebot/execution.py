"""Spot market execution. Never resubmit an uncertain order."""

import logging
import os
import sys
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

import ccxt

from .config import Config


class SafetyError(Exception):
    """Only fixed, credential-free messages may reach the CLI."""


def authorize(cfg: Config, live: bool) -> None:
    if live != (cfg.mode == "live"):
        raise SafetyError("Live mode requires both mode: live and --live")
    if live and (
        os.getenv("ALLOW_LIVE") != "yes"
        or not sys.stdin.isatty()
        or input(f"Real orders on {cfg.exchange}. Type LIVE: ") != "LIVE"
    ):
        raise SafetyError(
            "Live requires ALLOW_LIVE=yes and interactive LIVE confirmation"
        )


def client(cfg: Config, private: bool = False) -> ccxt.Exchange:
    """Use separate unauthenticated clients for public data."""
    api = getattr(ccxt, cfg.exchange)(
        {
            "options": {
                "defaultType": "spot",
                "fetchMarkets": {"types": ["spot"]},
                "maxRetriesOnFailure": 0,
            }
        }
    )
    if cfg.mode == "testnet":
        if not api.has.get("sandbox") or not api.urls.get("test"):
            raise SafetyError("Exchange has no sandbox")
        api.set_sandbox_mode(True)
        if not api.isSandboxModeEnabled or api.urls["api"] != api.urls["test"]:
            raise SafetyError("Sandbox activation failed")
    api.has["fetchCurrencies"] = False
    if private:
        prefix = cfg.exchange.upper()
        api.apiKey = os.getenv(prefix + "_API_KEY")
        api.secret = os.getenv(prefix + "_SECRET")
        if not api.apiKey or not api.secret:
            raise SafetyError("Missing exchange credentials in .env")
    api.load_markets()
    return api


@dataclass
class Fill:
    units: float
    cost: float
    fees: dict[str, float]


@dataclass
class Order:
    symbol: str
    side: str
    units: float
    price: float
    cost: float


class Broker(Protocol):
    def submit(self, order: Order, cid: str) -> Fill: ...


def prepare(
    api: ccxt.Exchange | None, symbol: str, side: str, units: float, price: float
) -> Order | None:
    """Round down base and quote amounts. Demo prices have no market filters."""
    if api is None:
        return Order(symbol, side, units, price, units * price)
    market = api.market(symbol)
    try:
        if not market["spot"] or market.get("active") is False:
            raise ValueError
        tick = float(api.price_to_precision(symbol, price))
        units = float(api.amount_to_precision(symbol, units))
        for item in market["info"].get("filters", []):
            if item["filterType"] == "MARKET_LOT_SIZE":
                step = Decimal(item["stepSize"])
                if step:
                    units = float(Decimal(str(units)) // step * step)
                if units < float(item["minQty"]) or 0 < float(item["maxQty"]) < units:
                    raise ValueError
        cost = float(
            api.cost_to_precision(symbol, Decimal(str(units)) * Decimal(str(price)))
        )
        for key, value in (("price", tick), ("amount", units), ("cost", cost)):
            limits = market["limits"].get(key) or {}
            if not 0 < value <= (limits.get("max") or float("inf")) or value < (
                limits.get("min") or 0
            ):
                raise ValueError
        return Order(symbol, side, units, price, cost)
    except (ccxt.InvalidOrder, ValueError):
        logging.warning(
            "Skipping %s %s: check lot, tick or notional limits", symbol, side
        )
        return None


class Paper:
    def __init__(self, cfg: Config):
        self.cfg = cfg

    def submit(self, order: Order, cid: str) -> Fill:
        """Caller supplies next open adjusted for slippage."""
        cost = order.units * order.price
        return Fill(order.units, cost, {"USDT": cost * self.cfg.fee})


def parse_fill(order: dict) -> Fill:
    """Only settle final orders, including canceled partial executions."""
    if order.get("status") not in ("closed", "canceled", "expired", "rejected"):
        raise SafetyError("Unresolved order. Check exchange before continuing.")
    units = float(order["filled"])
    fees = {}
    for fee in order.get("fees") or [order.get("fee")]:
        if fee and fee.get("currency"):
            currency = fee["currency"]
            fees[currency] = fees.get(currency, 0.0) + float(fee["cost"])
    return Fill(units, float(order["cost"]) if units else 0.0, fees)


class Real:
    def __init__(self, api: ccxt.Exchange):
        self.api = api

    def lookup(self, symbol: str, cid: str) -> Fill:
        params = {"origClientOrderId": cid} if self.api.id == "binance" else {}
        order = self.api.fetch_order(cid, symbol, params)
        if self.api.id == "binance" and order.get("filled") and not order.get("fees"):
            trades = self.api.fetch_my_trades(symbol, params={"orderId": order["id"]})
            if not trades:
                raise SafetyError("Waiting for trade details")
            order["fees"] = [t["fee"] for t in trades]
        return parse_fill(order)

    def submit(self, order: Order, cid: str) -> Fill:
        params = {"clientOrderId": cid}
        if self.api.id == "gate":
            params["timeInForce"] = "IOC"
        try:
            if order.side == "buy":
                result = self.api.create_market_buy_order_with_cost(
                    order.symbol, order.cost, params
                )
            else:
                result = self.api.create_market_sell_order(
                    order.symbol, order.units, params
                )
        except ccxt.NetworkError:
            return self.lookup(order.symbol, cid)
        if result.get("status") in ("closed", "canceled") and (
            result.get("fees") or result.get("fee")
        ):
            return parse_fill(result)
        return self.lookup(order.symbol, cid)
