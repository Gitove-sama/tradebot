"""Independent flat starts for TRAIN and TEST. Open trades marked at close."""

import logging
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .config import Config
from .risk import breached, budget
from .strategies import Strategy, strategy


@dataclass
class Holding:
    units: float
    cost: float
    peak: float = 0


def simulate(
    frames: dict[str, pd.DataFrame], model: Strategy, cfg: Config
) -> tuple[pd.Series, list[float], float]:
    """Use yesterday's signal and today's open. First candle only supplies a signal."""
    index = next(iter(frames.values())).index
    if any(not f.index.equals(index) for f in frames.values()):
        raise ValueError("Candle dates must match")
    cash = peak = cfg.balance
    halted = False
    held: dict[str, Holding] = {}
    pnl, curve = [], []
    invested = 0
    bars = {k: list(f.itertuples()) for k, f in frames.items()}
    for i in range(1, len(index)):
        for k, pos in list(held.items()):
            signal = bars[k][i - 1]
            if model.exit(signal, pos.peak):
                net = pos.units * bars[k][i].open * (1 - cfg.slippage) * (1 - cfg.fee)
                cash += net
                pnl.append(net - pos.cost)
                del held[k]

        exposure = sum(p.units * bars[k][i].open for k, p in held.items())
        equity = cash + exposure
        halted |= breached(cfg, equity, peak)
        for k, rows in bars.items():
            if halted or len(held) >= cfg.max_positions:
                break
            signal = rows[i - 1]
            if k in held or not signal.entry or not signal.distance > 0:
                continue
            price = rows[i].open * (1 + cfg.slippage)
            value = budget(
                cfg,
                equity,
                cash,
                exposure,
                len(held),
                price,
                signal.distance,
                signal.entry,
            )
            if value <= 0:
                continue
            cost = value * (1 + cfg.fee)
            held[k] = Holding(value / price, cost)
            exposure += value
            cash -= cost
        invested += bool(held)
        for k, pos in held.items():
            pos.peak = max(pos.peak, bars[k][i].close)
        mark = cash + sum(p.units * bars[k][i].close for k, p in held.items())
        curve.append(mark)
        peak = max(peak, mark)
        halted |= breached(cfg, mark, peak)
    return pd.Series(curve, index=index[1:]), pnl, invested / len(curve)


def metrics(
    curve: pd.Series,
    pnl: list[float],
    invested: float,
    initial: float,
    benchmark: float,
) -> dict:
    """Returns and drawdowns as fractions. Closed trade amounts in USDT."""
    wealth = pd.Series([initial, *curve])
    ret = wealth.pct_change().dropna()
    annual = pd.Timedelta(days=365) / (curve.index[1] - curve.index[0])
    wins = [x for x in pnl if x > 0]
    losses = [x for x in pnl if x < 0]
    ratio = curve.iloc[-1] / initial
    return {
        "total_return": ratio - 1,
        "CAGR": ratio ** (annual / len(curve)) - 1,
        "max_drawdown": (wealth / wealth.cummax() - 1).min(),
        "Sharpe": ret.mean() / ret.std() * np.sqrt(annual) if ret.std() > 0 else np.nan,
        "trades": len(pnl),
        "win_rate": len(wins) / len(pnl) if pnl else np.nan,
        "profit_factor": sum(wins) / -sum(losses)
        if losses
        else (np.inf if wins else np.nan),
        "avg_win": np.mean(wins) if wins else np.nan,
        "avg_loss": np.mean(losses) if losses else np.nan,
        "time_in_market": invested,
        "buy_hold": benchmark,
        "warning": "<30 trades" if len(pnl) < 30 else "",
    }


def report(
    data: dict[str, pd.DataFrame], names: list[str], cfg: Config, out: Path
) -> pd.DataFrame:
    """Benchmark uses equal initial allocations held from first open to last close."""
    out.mkdir(parents=True, exist_ok=True)
    index = next(iter(data.values())).index
    step = index[1] - index[0]
    split = index.searchsorted(index[-1] + step - pd.Timedelta(days=365))
    if split < 202:
        raise ValueError("Insufficient training history")
    results, curves = [], []
    fig, axes = plt.subplots(2, figsize=(11, 7), constrained_layout=True)
    for name in names:
        model = strategy(name)
        prepared = {k: model.prepare(df) for k, df in data.items()}
        for ax, (period, start, end) in zip(
            axes, [("TRAIN", 200, split), ("TEST", split, len(index))]
        ):
            for asset in [*data, "portfolio"]:
                group = {
                    k: f.iloc[start - 1 : end]
                    for k, f in prepared.items()
                    if asset == "portfolio" or asset == k
                }
                curve, pnl, invested = simulate(group, model, cfg)
                bench = np.mean(
                    [f.close.iloc[-1] / f.open.iloc[1] - 1 for f in group.values()]
                )
                labels = {"strategy": name, "period": period, "asset": asset}
                results.append(
                    {**labels, **metrics(curve, pnl, invested, cfg.balance, bench)}
                )
                curves.append(curve.rename("equity").to_frame().assign(**labels))
                if asset == "portfolio":
                    ax.plot(curve, label=name)
                    ax.set_title(f"{out.name} / {period} / USDT")
    for ax in axes:
        ax.legend()
    fig.savefig(out / "equity.png")
    plt.close(fig)
    table = pd.DataFrame(results)
    table.to_csv(out / "metrics.csv", index=False)
    pd.concat(curves).to_csv(out / "equity.csv", index_label="utc")
    if (table.trades < 30).any():
        logging.warning("Fewer than 30 completed trades in rows marked <30 trades")
    return table
