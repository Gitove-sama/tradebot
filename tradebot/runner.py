"""One closed-candle decision per invocation."""

import logging
import time
from pathlib import Path
from uuid import uuid4

import ccxt
import pandas as pd

from .config import COINS, Config
from .data import COLUMNS, synthetic
from .execution import Broker, Paper, Real, SafetyError, authorize, client, prepare
from .risk import budget
from .state import State
from .notify import Telegram, summary, positions
from .strategies import strategy


def latest(cfg: Config, api: ccxt.Exchange | None) -> tuple:
    """Only the current open is used for paper settlement, never for signals."""
    step = ccxt.Exchange.parse_timeframe(cfg.timeframe) * 1000
    now = ccxt.Exchange.milliseconds() // step * step
    index = pd.to_datetime(
        range(now - 300 * step, now + step, step), unit="ms", utc=True
    )
    signals, prices = {}, {}
    model = strategy(cfg.strategy)
    for i, coin in enumerate(COINS):
        symbol = coin + "/USDT"
        if api is None:
            df = synthetic(index, i)
        else:
            market = api.markets.get(symbol)
            if not market or not market["spot"] or market.get("active") is False:
                logging.warning("Skipping unavailable spot pair %s", symbol)
                continue
            rows = api.fetch_ohlcv(symbol, cfg.timeframe, limit=301)
            df = pd.DataFrame(rows, columns=["time", *COLUMNS])
            df.index = pd.to_datetime(df.pop("time"), unit="ms", utc=True)
            if not df.index.equals(index):
                raise SafetyError(
                    "Incomplete candles. Try again after exchange updates."
                )
        signals[coin] = model.prepare(df.iloc[:-1]).iloc[-1]
        prices[coin] = float(df.open.iloc[-1])
    if not prices:
        raise SafetyError("No available spot markets")
    return now - step, signals, prices


def process(
    state: State,
    broker: Broker,
    api: ccxt.Exchange | None,
    candle: int,
    signals: dict,
    prices: dict,
) -> None:
    """Atomically claim a candle. Real submissions persist intent before network I/O."""
    cfg = state.cfg
    db = state.db
    if not db.execute(
        "UPDATE account SET last=? WHERE last<?", (candle, candle)
    ).rowcount:
        logging.info("Candle already processed")
        return
    model = strategy(cfg.strategy)
    if isinstance(broker, Real):
        prices = {k: float(api.fetch_ticker(k + "/USDT")["last"]) for k in prices}
    state.mark(prices)
    exits = []
    initial = state.positions()
    for coin, (_, _, peak) in initial.items():
        row = signals[coin]
        peak = max(peak, float(row.close))
        db.execute("UPDATE positions SET peak=? WHERE coin=?", (peak, coin))
        if model.exit(row, peak):
            exits.append(coin)
    entries = [k for k, row in signals.items() if k not in initial and row.entry]
    for coin in exits + entries:
        symbol = coin + "/USDT"
        side = "sell" if coin in exits else "buy"
        price = prices[coin]
        if isinstance(broker, Paper):
            price *= 1 + cfg.slippage if side == "buy" else 1 - cfg.slippage
        held = state.positions()
        if side == "sell":
            units = held[coin][0]
            if isinstance(broker, Real):
                free = broker.api.fetch_balance()["free"].get(coin, 0)
                units = min(units, free)
        else:
            equity, exposure, halted = state.mark(prices)
            if halted:
                break
            row = signals[coin]
            units = (
                budget(
                    cfg,
                    equity,
                    state.account()[0],
                    exposure,
                    len(held),
                    price,
                    row.distance,
                    row.entry,
                )
                / price
            )
        if units <= 0:
            logging.info("Skipping %s: balance or risk limit", symbol)
            continue
        order = prepare(api, symbol, side, units, price)
        if order is None:
            continue
        cid = "t-" + uuid4().hex[:24]
        if isinstance(broker, Real):
            db.execute("INSERT INTO pending VALUES(?,?,?,?)", (cid, coin, side, candle))
            db.commit()
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM pending WHERE cid=?", (cid,)).fetchone():
                raise SafetyError("Order already reconciled")
        fill = broker.submit(order, cid)
        state.settle(cid, coin, side, candle, fill)
    state.mark(prices, candle)


def cycle(state: State, status: bool, demo: bool, label: str) -> None:
    """Reconcile and handle only the latest closed candle."""
    cfg = state.cfg
    with state.db:
        state.db.execute("BEGIN IMMEDIATE")
        previous = state.account()[3]
        broker: Broker = Paper(cfg)
        if cfg.mode != "paper":
            broker = Real(client(cfg, private=True))
            for cid, coin, side, stamp in state.db.execute(
                "SELECT * FROM pending"
            ).fetchall():
                fill = broker.lookup(coin + "/USDT", cid)
                state.settle(cid, coin, side, stamp, fill)
            state.reconcile(broker.api.fetch_balance())
            state.db.commit()
            state.db.execute("BEGIN IMMEDIATE")
        if not status:
            api = None if demo else client(cfg)
            process(state, broker, api, *latest(cfg, api))
        cash, peak, halted, last = state.account()
        if last // 86400000 > previous // 86400000:
            state.queue("الملخص اليومي\n" + summary(state))
        snapshot = state.db.execute(
            "SELECT value FROM equity ORDER BY candle DESC LIMIT 1"
        ).fetchone()
        current = snapshot[0] if snapshot else cash
        if status and isinstance(broker, Real):
            public = client(cfg)
            marks = {
                k: float(public.fetch_ticker(k + "/USDT")["last"])
                for k in state.positions()
            }
            current, _, halted = state.mark(marks)
            peak = state.account()[1]
        print(
            label,
            "USDT",
            cash,
            "positions (units, cost, highest close)",
            state.positions(),
        )
        print(
            "Equity",
            current,
            "peak",
            peak,
            "halted",
            bool(halted),
            "last candle ms",
            last,
        )


def label_for(cfg: Config, demo: bool) -> str:
    if demo and cfg.mode != "paper":
        raise SafetyError("Demo requires paper mode")
    return f"{cfg.mode}_{cfg.exchange}" + ("_demo" if demo else "")


def ledger_report(cfg: Config, demo: bool, live: bool) -> None:
    """Summarize local history without accessing the exchange."""
    authorize(cfg, live)
    label = label_for(cfg, demo)
    path = Path(label + ".sqlite")
    if not path.exists():
        print(label, "No local history")
        return
    state = State(path, cfg)
    try:
        print(label, summary(state), positions(state), sep="\n")
        count, realized = state.db.execute(
            "SELECT count(*), coalesce(sum(pnl),0) FROM trades WHERE units>0"
        ).fetchone()
        print(f"Fills {count} | Realized PnL {realized:.2f} USDT")
        print(
            "Pending orders",
            state.db.execute("SELECT count(*) FROM pending").fetchone()[0],
        )
        for at, message in state.db.execute(
            "SELECT * FROM events ORDER BY rowid DESC LIMIT 10"
        ):
            print(at, message)
    finally:
        state.db.close()


def wait_until(deadline: float, bot: Telegram, state: State) -> None:
    """Service read-only commands while waiting for the next UTC boundary."""
    while time.time() < deadline:
        if bot.enabled:
            bot.flush(state)
            bot.poll(state)
        time.sleep(max(0, min(5 if bot.enabled else 30, deadline - time.time())))


def run(cfg: Config, status: bool, demo: bool, live: bool, loop: bool = False) -> None:
    authorize(cfg, live)
    label = label_for(cfg, demo)
    bot = Telegram(cfg.mode, demo)
    state = State(Path(label + ".sqlite"), cfg)
    state.notifications = bot.enabled
    step = ccxt.Exchange.parse_timeframe(cfg.timeframe)
    try:
        if not status:
            bot.send(f"بدأ التشغيل على {cfg.exchange} | {cfg.timeframe}")
        while True:
            try:
                cycle(state, status, demo, label)
            except Exception as exc:
                logging.error("Cycle failed (%s)", type(exc).__name__)
                bot.send("تعذر إكمال الفحص. راجع الاتصال والأوامر المعلقة.")
                if not loop or not isinstance(exc, ccxt.NetworkError):
                    raise
                deadline = time.time() + 60
            else:
                if not loop:
                    break
                deadline = state.account()[3] / 1000 + 2 * step + 30
            finally:
                bot.flush(state)
            wait_until(deadline, bot, state)
    finally:
        state.db.close()
