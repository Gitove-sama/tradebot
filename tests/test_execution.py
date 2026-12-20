"""Exercise spot execution without credentials or HTTP requests."""

from types import SimpleNamespace
from unittest.mock import Mock

import ccxt
import pytest

from tradebot.config import Config
from tradebot.execution import (
    Fill,
    Paper,
    Real,
    SafetyError,
    authorize,
    client,
    parse_fill,
    prepare,
)
from tradebot.risk import breached, budget
from tradebot.runner import process
from tradebot.state import State


def market():
    api = ccxt.gate()
    api.markets = {
        "BTC/USDT": {
            "symbol": "BTC/USDT",
            "spot": True,
            "info": {},
            "precision": {"price": 0.01, "amount": 0.001},
            "limits": {"cost": {"min": 5}},
        }
    }
    api.fetch_ticker = Mock(return_value={"last": 100})
    return api


def signal(entry=True, leave=False):
    return {"BTC": SimpleNamespace(entry=entry, leave=leave, close=100, distance=10)}


def test_size():
    cfg = Config()
    assert budget(cfg, 10000, 10000, 0, 0, 100, 10) == 1000
    assert budget(cfg, 10000, 10000, 0, 0, 100, 1) == 2500
    assert budget(cfg, 10000, 10000, 7900, 1, 100, 1) == 100
    assert budget(cfg, 10000, 10000, 0, 4, 100, 10) == 0
    assert not breached(cfg, 8500, 10000)
    assert breached(cfg, 8499, 10000)


def test_filters_and_cost_buy():
    api = market()
    assert prepare(api, "BTC/USDT", "buy", 0.01, 100) is None
    order = prepare(api, "BTC/USDT", "buy", 1.23489, 100)
    assert order.units == 1.234
    assert order.cost == 123.4
    api.create_market_buy_order_with_cost = Mock(
        return_value={
            "status": "closed",
            "filled": 1.234,
            "cost": 123.4,
            "fee": {"currency": "BTC", "cost": 0.001},
        }
    )
    fill = Real(api).submit(order, "t-abc")
    api.create_market_buy_order_with_cost.assert_called_once_with(
        "BTC/USDT", 123.4, {"clientOrderId": "t-abc", "timeInForce": "IOC"}
    )
    assert fill.fees == {"BTC": 0.001}


def test_partial_free_sell(tmp_path):
    cfg = Config(mode="testnet", strategy="ma_cross")
    state = State(tmp_path / "test.sqlite", cfg)
    api = market()
    state.settle("first", "BTC", "buy", 1, Fill(1, 100, {"BTC": 0.001}))
    assert state.positions()["BTC"][0] == 0.999
    api.fetch_balance = Mock(return_value={"free": {"BTC": 0.9989}})
    api.create_market_sell_order = Mock(
        return_value={
            "status": "canceled",
            "filled": 0.5,
            "cost": 50,
            "fees": [{"currency": "USDT", "cost": 0.05}],
        }
    )
    with state.db:
        process(state, Real(api), api, 2, signal(False, True), {"BTC": 100})
    assert api.create_market_sell_order.call_args.args[1] == 0.998
    assert state.positions()["BTC"][0] == pytest.approx(0.499)
    assert state.account()[0] == pytest.approx(9949.95)
    state.db.close()


def test_paper_restart_and_latest_only(tmp_path):
    cfg = Config(strategy="ma_cross")
    path = tmp_path / "test.sqlite"
    state = State(path, cfg)
    with state.db:
        process(state, Paper(cfg), None, 10, signal(), {"BTC": 100})
    assert state.account()[0] == pytest.approx(10000 - 10 * 100.05 * 1.001)
    state.db.close()
    state = State(path, cfg)
    with state.db:
        for candle in [10, 9, 50]:
            process(state, Paper(cfg), None, candle, signal(False, True), {"BTC": 110})
    assert state.account()[0] == pytest.approx(
        10000 - 10 * 100.05 * 1.001 + 1100 * 0.9995 * 0.999
    )
    assert state.db.execute("SELECT candle FROM equity ORDER BY candle").fetchall() == [
        (10,),
        (50,),
    ]
    assert not state.positions()
    state.db.close()


def test_reconcile_and_latched_stop(tmp_path):
    state = State(tmp_path / "test.sqlite", Config())
    state.settle("first", "BTC", "buy", 1, Fill(1, 100, {}))
    state.reconcile({"total": {"USDT": 8000}, "free": {"USDT": 8000}})
    assert not state.positions()
    assert state.mark({})[2]
    state.reconcile({"total": {"USDT": 12000}, "free": {"USDT": 12000}})
    assert state.mark({})[2]
    assert state.db.execute("SELECT count(*) FROM events").fetchone() == (2,)
    state.db.close()


def test_timeout_lookup_never_retries():
    api = market()
    api.create_market_buy_order_with_cost = Mock(side_effect=ccxt.RequestTimeout())
    api.fetch_order = Mock(return_value={"status": "closed", "filled": 1, "cost": 100})
    Real(api).submit(prepare(api, "BTC/USDT", "buy", 1, 100), "t-id")
    api.create_market_buy_order_with_cost.assert_called_once()
    api.fetch_order.assert_called_once_with("t-id", "BTC/USDT", {})
    with pytest.raises(SafetyError):
        parse_fill({"status": "open"})


@pytest.mark.parametrize(
    "mode,flag,env,tty,answer",
    [
        ("paper", True, "yes", True, "LIVE"),
        ("live", False, "yes", True, "LIVE"),
        ("live", True, "no", True, "LIVE"),
        ("live", True, "yes", False, "LIVE"),
        ("live", True, "yes", True, "no"),
    ],
)
def test_live_refused(monkeypatch, mode, flag, env, tty, answer):
    monkeypatch.setenv("ALLOW_LIVE", env)
    monkeypatch.setattr("sys.stdin.isatty", lambda: tty)
    monkeypatch.setattr("builtins.input", lambda prompt: answer)
    with pytest.raises(SafetyError):
        authorize(Config(mode=mode), flag)


@pytest.mark.parametrize("name", ["gate", "binance"])
def test_sandbox(monkeypatch, name):
    monkeypatch.setattr(getattr(ccxt, name), "load_markets", lambda self: {})
    assert client(Config(exchange=name, mode="testnet")).isSandboxModeEnabled
    api = getattr(ccxt, name)()
    api.has["sandbox"] = False
    monkeypatch.setattr(ccxt, name, lambda options: api)
    with pytest.raises(SafetyError):
        client(Config(exchange=name, mode="testnet"))


def test_recovery_after_restart(tmp_path, monkeypatch):
    from tradebot import runner

    monkeypatch.chdir(tmp_path)
    cfg = Config(mode="testnet", strategy="ma_cross")
    api = market()
    api.fetch_balance = Mock(
        side_effect=[
            {"total": {"USDT": 10000}, "free": {"USDT": 10000}},
            {"total": {"USDT": 9000, "BTC": 9.99}, "free": {"USDT": 9000, "BTC": 9.99}},
        ]
    )
    api.create_market_buy_order_with_cost = Mock(side_effect=ccxt.RequestTimeout())
    api.fetch_order = Mock(
        side_effect=[
            ccxt.RequestTimeout(),
            {
                "status": "closed",
                "filled": 10,
                "cost": 1000,
                "fee": {"currency": "BTC", "cost": 0.01},
            },
        ]
    )
    monkeypatch.setattr(runner, "client", lambda *args, **kwargs: api)
    monkeypatch.setattr(runner, "latest", lambda *args: (100, signal(), {"BTC": 100}))
    with pytest.raises(ccxt.RequestTimeout):
        runner.run(cfg, False, False, False)
    runner.run(cfg, False, False, False)
    api.create_market_buy_order_with_cost.assert_called_once()
    cid = api.create_market_buy_order_with_cost.call_args.args[2]["clientOrderId"]
    api.fetch_order.assert_called_with(cid, "BTC/USDT", {})
    state = State(tmp_path / "testnet_gate.sqlite", cfg)
    assert state.positions()["BTC"][0] == 9.99
    assert not state.db.execute("SELECT * FROM pending").fetchall()
    state.db.close()


def test_all_live_gates(monkeypatch):
    monkeypatch.setenv("ALLOW_LIVE", "yes")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "LIVE")
    authorize(Config(mode="live"), True)
